"""Shot-level xG analysis: totals, a Monte Carlo season, and a shot list.

This is the first module that reads individual shots. Everything before it -
day 4's metrics, day 7's profile, day 14's report - worked from season
aggregates in `player_match_stats`, where a season is one row of sums. The
reason to come down to the event level is that `G - xG` has no error bar in
an aggregate. The report says "a one-season difference is largely luck"
(kb/xg-regression.md) and until now that sentence had no number behind it.

**The simulation treats every non-penalty shot as an independent Bernoulli
trial with p = its xG.** That is the model xG itself assumes, so the
simulated distribution answers the question the report needs: given these
chances, how often does a season like this produce the goals it produced?
`prob_at_least_actual` is that answer, and it replaces the temptation to
read `G - xG` as a finishing score.

**The acceptance criterion is a property of the sampler, not of the player.**
Day 15 asks the simulated mean to sit within 1% of the xG total. The mean of
a sum of Bernoulli draws is exactly the sum of their probabilities, so any
gap is sampling error - and the *relative* size of that error depends on the
total. A striker on 19 xG converges in a few thousand runs; a full-back on
0.4 xG does not converge in fifty thousand. So the run count is computed from
the variance instead of fixed (`required_simulations`), and when even the cap
is not enough the result says so (`converged = False`) rather than reporting
a number that quietly misses the criterion.

**Penalties are excluded, own goals are not shots.** npxG is the project's
definition (CLAUDE.md) and a penalty's 0.76 would dominate the distribution
of a player who took three of them. Own goals are dropped entirely: all 86
in the season carry `xg = NULL`, they are attempts at the wrong goal, and
`player_season_stats.shots` counts them - which is why the reconciliation
below reports the difference instead of hiding it.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import UTC, datetime

import numpy as np
import psycopg
from psycopg.rows import dict_row
from pydantic import BaseModel, model_validator

from football_ai.naming import comp_name, season_label

DATA_ATTRIBUTION = "openplay (Noah Bair)"

# Relative tolerance the simulated mean has to meet against the xG total.
TOLERANCE_PCT = 1.0

# Default run count, and the two caps that bound it.
#
# The first cap tried was a flat 200 000 runs, and it failed the acceptance
# criterion for a real player: a forward with one shot worth 0.034 xG needs
# 2.6 M runs for three standard errors to fit inside 1% of a total that
# small. Capping runs was the wrong knob - the cost of a run is the *shots*
# it draws, and a player who needs millions of runs needs them precisely
# because he has almost no shots. Measured over the 1 425 player-seasons
# with at least one non-penalty shot carrying xG, the worst case is 9.7 M
# runs of a single shot, so these caps let every one of them converge.
DEFAULT_SIMULATIONS = 10_000
MAX_SIMULATIONS = 10_000_000
# Total Bernoulli draws a single analysis may make, and the size of one
# chunk. Runs are accumulated into a histogram of goal counts rather than
# kept as an array, so memory is bounded by the shot count, not the run
# count - without that, 9.7 M runs is a 78 MB array per chunk.
MAX_DRAWS = 50_000_000
_CHUNK_DRAWS = 2_000_000

# How many standard errors of the mean the tolerance has to cover. Three gives
# the stated accuracy ~99.7% of the time rather than on average, so a
# different seed does not move a passing player to failing.
_SIGMA_MARGIN = 3.0

# Displayed, not logged, so Turkish (day 14's language rule).
INDEPENDENCE_NOTE = (
    "Simülasyon her penaltı dışı şutu, gol olma olasılığı kendi xG değerine eşit "
    "bağımsız bir deneme sayar. Gerçekte aynı pozisyondan gelen ikinci şutlar "
    "(seken top) bağımsız değildir; bu nedenle dağılımın uçları gerçekte bir miktar "
    "daha geniştir."
)

ATTACKING_DIRECTION_NOTE = (
    "Koordinatlar 0–100 ölçeğinde ve her takım x=100'e hücum eder; şut haritasında "
    "kale üst kenardadır (OpenPlay veri modeli)."
)

OWN_GOAL_NOTE = (
    "Kendi kalesine atılan goller şut sayılmadı: rakip kaleye yönelmiş bir deneme "
    "değiller ve hiçbirinde xG değeri yok. `player_season_stats.shots` bunları "
    "sayar, bu yüzden aşağıdaki mutabakatta fark olarak görünürler."
)


class Shot(BaseModel):
    """One shot, as the shot map and the simulation need it."""

    match_id: int
    minute: int | None
    x: float
    y: float
    xg: float | None
    is_goal: bool
    is_penalty: bool
    is_on_target: bool
    is_header: bool
    is_big_chance: bool
    is_set_piece: bool
    body_part: str | None
    play_pattern: str | None
    result: str | None
    distance_m: float | None
    opponent: str | None


class XgTotals(BaseModel):
    """Shot-level sums. Penalty and non-penalty sides are never mixed."""

    shots: int
    penalty_shots: int
    non_penalty_shots: int
    shots_on_target: int
    goals: int
    penalty_goals: int
    non_penalty_goals: int
    npxg: float
    npxg_per_shot: float | None
    goals_minus_npxg: float
    big_chances: int
    header_shots: int
    set_piece_shots: int
    shots_without_xg: int
    own_goals_excluded: int = 0


class XgSimulation(BaseModel):
    """The distribution of goals a season of these chances produces."""

    n_simulations: int
    required_simulations: int
    converged: bool
    seed: int
    shots_simulated: int
    xg_total: float
    mean_goals: float
    sd_goals: float
    p05: float
    p50: float
    p95: float
    pct_error: float
    tolerance_pct: float = TOLERANCE_PCT
    within_tolerance: bool
    actual_goals: int
    prob_at_least_actual: float
    prob_at_most_actual: float
    independence_note: str = INDEPENDENCE_NOTE


class XgReconciliation(BaseModel):
    """Shot-level sums against the season aggregates every other day used.

    Two sources that have to agree: `football.shots` (event rows) and
    `player_season` (sums of `player_match_stats`). Picking one silently
    would make the report's npxG and this module's npxG two different numbers
    with one name, so the comparison is a field.
    """

    season_shots: int | None
    season_non_penalty_goals: int | None
    season_npxg: float | None
    shots_diff: int | None
    goals_diff: int | None
    npxg_diff: float | None
    agrees: bool
    note: str | None


class XgAnalysis(BaseModel):
    player_id: int
    player: str
    teams: str
    comp: str
    comp_name: str
    season: str
    season_label: str
    position_group: str
    minutes_played: int
    matches: int
    totals: XgTotals
    simulation: XgSimulation | None
    simulation_unavailable_reason: str | None
    reconciliation: XgReconciliation
    shots: list[Shot]
    regression_note: str
    attacking_direction_note: str = ATTACKING_DIRECTION_NOTE
    limitations: list[str]
    data_attribution: str = DATA_ATTRIBUTION
    generated_at: datetime

    @model_validator(mode="after")
    def _absent_simulation_needs_a_reason(self) -> XgAnalysis:
        # Day 14's rule, applied here: no section goes quietly empty. A
        # missing distribution is either "no shots" or "no xG on them", and
        # the reader has to be told which.
        if self.simulation is None and not self.simulation_unavailable_reason:
            msg = "simulation is absent without saying why"
            raise ValueError(msg)
        if self.simulation is not None and self.simulation_unavailable_reason:
            msg = "simulation is present and also claims to be unavailable"
            raise ValueError(msg)
        return self


# --------------------------------------------------------------------------
# Pure layer
# --------------------------------------------------------------------------


def aggregate(shots: Sequence[Shot]) -> XgTotals:
    """Shot-level totals, with the npxG definition applied once.

    A shot whose xG is unknown counts in the shot count but contributes
    nothing to the sum: "we do not know" and "it was worth zero" are
    different claims, and only the second one would be made by filling in a
    zero. The count is reported so a reader can see how much of the sum is
    missing.
    """
    non_penalty = [s for s in shots if not s.is_penalty]
    npxg = sum(s.xg for s in non_penalty if s.xg is not None)
    np_goals = sum(1 for s in non_penalty if s.is_goal)
    return XgTotals(
        shots=len(shots),
        penalty_shots=len(shots) - len(non_penalty),
        non_penalty_shots=len(non_penalty),
        shots_on_target=sum(1 for s in shots if s.is_on_target),
        goals=sum(1 for s in shots if s.is_goal),
        penalty_goals=sum(1 for s in shots if s.is_penalty and s.is_goal),
        non_penalty_goals=np_goals,
        npxg=npxg,
        # Day 4's rule: a zero denominator is null, not 0.
        npxg_per_shot=(npxg / len(non_penalty) if non_penalty else None),
        goals_minus_npxg=np_goals - npxg,
        big_chances=sum(1 for s in shots if s.is_big_chance),
        header_shots=sum(1 for s in shots if s.is_header),
        set_piece_shots=sum(1 for s in shots if s.is_set_piece),
        shots_without_xg=sum(1 for s in non_penalty if s.xg is None),
    )


def required_simulations(
    probs: Sequence[float],
    *,
    tolerance_pct: float = TOLERANCE_PCT,
    sigma_margin: float = _SIGMA_MARGIN,
) -> int:
    """How many runs the stated relative accuracy needs for these chances.

    The simulated total has variance `Σ p(1-p)`, so the mean of `n` runs has
    standard error `sqrt(Σ p(1-p) / n)`. Asking that `sigma_margin` standard
    errors fit inside `tolerance_pct` of `Σ p` solves for `n`. Returns 0 when
    there is nothing to simulate.
    """
    total = float(sum(probs))
    if total <= 0.0:
        return 0
    variance = float(sum(p * (1.0 - p) for p in probs))
    if variance <= 0.0:
        return 1
    allowed = tolerance_pct / 100.0 * total
    return math.ceil(sigma_margin**2 * variance / allowed**2)


def _quantile(counts: np.ndarray, runs: int, q: float) -> float:
    """Smallest goal count whose cumulative share reaches `q`.

    The outcome is an integer, so this is the empirical quantile without
    interpolation: "5% of seasons produced fewer goals than this" is a
    statement about a count, and 13.4 goals is not one.
    """
    cumulative = np.cumsum(counts)
    return float(int(np.searchsorted(cumulative, q * runs, side="left")))


def simulate(
    probs: Sequence[float],
    *,
    actual_goals: int,
    seed: int = 15,
    n_simulations: int = DEFAULT_SIMULATIONS,
    max_simulations: int = MAX_SIMULATIONS,
    max_draws: int = MAX_DRAWS,
    tolerance_pct: float = TOLERANCE_PCT,
) -> XgSimulation | None:
    """Monte Carlo season over independent Bernoulli shots.

    `None` when there is nothing to simulate - no shots, or no xG on any of
    them. The caller turns that into a stated reason.

    Runs are accumulated into a histogram over goal counts rather than into
    an array of outcomes. The outcome of a run is an integer in `[0, shots]`,
    so the histogram is lossless, and it is what makes a ten-million-run
    simulation cost the same memory as a ten-run one.
    """
    values = [float(p) for p in probs]
    for p in values:
        if not 0.0 <= p <= 1.0:
            msg = f"shot probability {p} is outside [0, 1]; xG cannot be a probability"
            raise ValueError(msg)
    total = sum(values)
    if not values or total <= 0.0:
        return None

    needed = required_simulations(values, tolerance_pct=tolerance_pct)
    p = np.asarray(values)
    runs = max(1, min(max(n_simulations, needed), max_simulations, max_draws // p.size))

    rng = np.random.default_rng(seed)
    counts = np.zeros(p.size + 1, dtype=np.int64)
    chunk = max(1, _CHUNK_DRAWS // p.size)
    remaining = runs
    while remaining > 0:
        rows = min(chunk, remaining)
        outcomes = (rng.random((rows, p.size)) < p).sum(axis=1)
        counts += np.bincount(outcomes, minlength=p.size + 1)
        remaining -= rows

    goals = np.arange(p.size + 1)
    mean = float((counts * goals).sum() / runs)
    variance = float((counts * (goals - mean) ** 2).sum() / max(1, runs - 1))
    # A player can score more non-penalty goals than he had xG-carrying
    # shots (56 shots in the season have no xG), so the index is clamped
    # rather than assumed to be inside the histogram.
    at_least = int(counts[actual_goals:].sum()) if actual_goals <= p.size else 0
    at_most = int(counts[: actual_goals + 1].sum()) if actual_goals >= 0 else 0

    pct_error = abs(mean - total) / total * 100.0
    return XgSimulation(
        n_simulations=runs,
        required_simulations=needed,
        converged=runs >= needed,
        seed=seed,
        shots_simulated=int(p.size),
        xg_total=total,
        mean_goals=mean,
        sd_goals=math.sqrt(variance),
        p05=_quantile(counts, runs, 0.05),
        p50=_quantile(counts, runs, 0.50),
        p95=_quantile(counts, runs, 0.95),
        pct_error=pct_error,
        tolerance_pct=tolerance_pct,
        within_tolerance=pct_error <= tolerance_pct,
        actual_goals=actual_goals,
        prob_at_least_actual=at_least / runs,
        prob_at_most_actual=at_most / runs,
    )


# --------------------------------------------------------------------------
# Database layer
# --------------------------------------------------------------------------

_IDENTITY_SQL = """
    select player, teams, position_group, minutes_played, matches,
           shots, penalties_taken, non_penalty_goals, npxg
    from player_season
    where player_id = %s and comp = %s and season = %s
"""

# Own goals are filtered here rather than in Python so the count that the
# reconciliation reports comes from the same scan.
_SHOTS_SQL = """
    select s.match_id,
           s.minute,
           s.x,
           s.y,
           s.xg,
           coalesce(s.is_goal, false)        as is_goal,
           coalesce(s.is_penalty, false)     as is_penalty,
           coalesce(s.is_on_target, false)   as is_on_target,
           coalesce(s.is_header, false)      as is_header,
           coalesce(s.is_big_chance, false)  as is_big_chance,
           coalesce(s.is_set_piece, false)   as is_set_piece,
           s.body_part,
           s.play_pattern,
           s.result,
           s.distance_m,
           t.team                            as opponent
    from shots s
    left join teams t on t.team_id = s.opponent_id
    where s.player_id = %s
      and s.comp = %s
      and s.season = %s
      and coalesce(s.is_own_goal, false) = false
      and coalesce(s.is_shootout, false) = false
      and s.x is not null
      and s.y is not null
    order by s.match_id, s.minute, s.second
"""

_OWN_GOAL_SQL = """
    select count(*)
    from shots
    where player_id = %s and comp = %s and season = %s
      and coalesce(is_own_goal, false)
"""


class PlayerNotFoundError(Exception):
    """Raised when (player_id, comp, season) has no row in player_season."""


def _reconcile(identity: dict, totals: XgTotals, own_goals: int) -> XgReconciliation:
    """Compare the event sums with the season aggregates.

    The one expected difference is own goals, which `player_season_stats`
    counts as shots (76 player-seasons in 2025/26) and this module does not.
    When the gap is exactly that, it is explained rather than flagged; any
    other gap is a disagreement the reader has to see.
    """
    season_shots = int(identity["shots"]) if identity["shots"] is not None else None
    season_goals = (
        int(identity["non_penalty_goals"]) if identity["non_penalty_goals"] is not None else None
    )
    season_npxg = float(identity["npxg"]) if identity["npxg"] is not None else None

    shots_diff = None if season_shots is None else totals.shots + own_goals - season_shots
    goals_diff = None if season_goals is None else totals.non_penalty_goals - season_goals
    # float32 in the source columns (day 3): the per-shot sums agree to about
    # 1e-3, not bit for bit.
    npxg_diff = None if season_npxg is None else totals.npxg - season_npxg

    agrees = (
        (shots_diff in (None, 0))
        and (goals_diff in (None, 0))
        and (npxg_diff is None or abs(npxg_diff) <= 0.01)
    )
    notes: list[str] = []
    if own_goals:
        notes.append(OWN_GOAL_NOTE)
    if not agrees:
        notes.append(
            "Şut bazlı toplamlar sezon toplamlarıyla birebir örtüşmüyor; "
            "aşağıdaki farklar olduğu gibi raporlanır."
        )
    return XgReconciliation(
        season_shots=season_shots,
        season_non_penalty_goals=season_goals,
        season_npxg=season_npxg,
        shots_diff=shots_diff,
        goals_diff=goals_diff,
        npxg_diff=npxg_diff,
        agrees=agrees,
        note=" ".join(notes) or None,
    )


def _limitations(totals: XgTotals, simulation: XgSimulation | None) -> list[str]:
    items = [
        "xG değerleri OpenPlay'in kendi modelinden gelir (openplay_xg_v1); bu proje "
        "Gün 18'e kadar kendi xG modelini eğitmiyor.",
        INDEPENDENCE_NOTE,
    ]
    if totals.shots_without_xg:
        items.append(
            f"{totals.shots_without_xg} penaltı dışı şutta xG değeri yok; bu şutlar şut "
            "sayısına dahil, npxG toplamına dahil değil (bilinmeyen sıfır sayılmadı)."
        )
    if totals.penalty_shots:
        items.append(
            f"{totals.penalty_shots} penaltı npxG, G − xG ve simülasyonun tamamen dışında "
            "tutuldu (npxG tanımı)."
        )
    if simulation is not None and not simulation.converged:
        items.append(
            f"Simülasyon {simulation.n_simulations} koşuda ±%{simulation.tolerance_pct:g} "
            f"hedefine ulaşamadı (gereken: {simulation.required_simulations}); xG toplamı "
            "bu kadar küçük olduğunda bağıl hata kaçınılmaz büyük."
        )
    return items


def xg_analysis(
    conn: psycopg.Connection,
    player_id: int,
    comp: str,
    season: str,
    *,
    seed: int = 15,
    n_simulations: int = DEFAULT_SIMULATIONS,
    max_simulations: int = MAX_SIMULATIONS,
) -> XgAnalysis:
    """One player-season of shots, summed, simulated and reconciled.

    No minutes threshold. Unlike `similar_players`, which refuses below 900
    minutes because a per-90 rate over 200 minutes is noise, every number
    here is a raw sum over the shots that were actually taken - and the
    simulation reports its own uncertainty, so a five-shot season describes
    itself instead of needing to be withheld.
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_IDENTITY_SQL, (player_id, comp, season))
        identity = cur.fetchone()
    if identity is None:
        msg = f"no player {player_id} in {comp} {season}"
        raise PlayerNotFoundError(msg)

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SHOTS_SQL, (player_id, comp, season))
        shots = [Shot.model_validate(row) for row in cur.fetchall()]
        cur.execute(_OWN_GOAL_SQL, (player_id, comp, season))
        own_goals = int(cur.fetchone()["count"])

    totals = aggregate(shots)
    totals = totals.model_copy(update={"own_goals_excluded": own_goals})

    probs = [s.xg for s in shots if not s.is_penalty and s.xg is not None]
    simulation = simulate(
        probs,
        actual_goals=totals.non_penalty_goals,
        seed=seed,
        n_simulations=n_simulations,
        max_simulations=max_simulations,
    )
    reason: str | None = None
    if simulation is None:
        reason = (
            "bu oyuncu-sezonda penaltı dışı şut kaydı yok"
            if not probs
            else "penaltı dışı şutların hiçbirinde xG değeri yok"
        )

    # Imported here rather than at module scope: report.py imports this
    # module for the simulation, and the note belongs to the report standard.
    from football_ai.scouting.report import XG_REGRESSION_NOTE

    return XgAnalysis(
        player_id=player_id,
        player=identity["player"],
        teams=identity["teams"],
        comp=comp,
        comp_name=comp_name(comp),
        season=season,
        season_label=season_label(season),
        position_group=identity["position_group"],
        minutes_played=identity["minutes_played"],
        matches=identity["matches"],
        totals=totals,
        simulation=simulation,
        simulation_unavailable_reason=reason,
        reconciliation=_reconcile(identity, totals, own_goals),
        shots=shots,
        regression_note=XG_REGRESSION_NOTE,
        limitations=_limitations(totals, simulation),
        generated_at=datetime.now(UTC),
    )


__all__ = [
    "ATTACKING_DIRECTION_NOTE",
    "DEFAULT_SIMULATIONS",
    "INDEPENDENCE_NOTE",
    "MAX_DRAWS",
    "MAX_SIMULATIONS",
    "TOLERANCE_PCT",
    "PlayerNotFoundError",
    "Shot",
    "XgAnalysis",
    "XgReconciliation",
    "XgSimulation",
    "XgTotals",
    "aggregate",
    "required_simulations",
    "simulate",
    "xg_analysis",
]
