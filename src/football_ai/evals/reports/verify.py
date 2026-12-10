"""Re-derive every number in a report, by a different route than the report took.

The report reads `player_metrics`, which reads `player_per90`, which reads
`player_season`, which reads `player_season_club`. Checking a report against
that same chain would prove the chain agrees with itself. So this module
starts from `player_match_stats` - raw match rows, no view - sums them in
Python, and applies the formula string each metric *declares* in
`config/metrics.yaml`. The declared formula is the contract the report prints
next to the number, and until now nothing checked that the number obeyed it.

Four shapes cover all 38 formulas, which is why parsing them is a dozen lines
rather than an expression engine:

    Σ A / Σ minutes_played × 90        per 90
    (Σ A + Σ B) / Σ minutes_played × 90
    Σ A / Σ B × 100                    percentage of attempts
    Σ A / Σ (B − C)                    ratio with a corrected denominator
    Σ A − Σ B                          difference

Percentiles are re-derived too, and that is the expensive half: the
comparison population is rebuilt from raw rows for every player in the cell,
each one's value recomputed, and the tie-aware midrank taken from
`(below + 0.5 × ties) / n`. Scope selection (league cell, pooled cell, or no
percentile at all) follows `config/metrics.yaml`, so a threshold change moves
the reference the same way it moves the report.

**Two things are deliberately not re-derived, and both are declared rather
than quietly skipped:**

* **Similarity scores.** D-041's rule: counting the population is allowed,
  ranking it is not. A second cosine implementation would disagree with the
  first over weighting and the benchmark would charge the difference to the
  report. What is checked instead is each similar player's minutes and the
  pool size - facts, not rankings.
* **Comparison group sizes for sub-threshold players.** `player_metrics`
  excludes them, so day 7 fills the field with the largest group size seen
  for that metric. Re-deriving that would re-implement the fallback rather
  than check it, so the cell is reported as unverified and dropped from the
  denominator (day 6's rule: what cannot be judged is counted separately, not
  scored as a pass).
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

import psycopg
from psycopg.rows import dict_row

from football_ai.metrics import Metric, MetricsConfig
from football_ai.naming import UnknownCompetitionError, normalize_comp
from football_ai.scouting.broad_groups import FINE_TO_BROAD
from football_ai.scouting.report import ScoutingReport

# Relative tolerance for float comparisons, and it is set by the data rather
# than by taste. `xg`, `npxg` and `xa` are stored as `real` (float32), so the
# pipeline's own precision floor is around 1e-7 relative: `sum(real)` in
# Postgres returns `real` (measured: 19.191023 against 19.19102267920971 for
# the same shots), and a float32 rendered as text carries ~7 significant
# digits. A tolerance tighter than that measures float formatting, not report
# correctness - the first run flagged 79 metric values whose largest
# disagreement was 4e-8 relative. A wrong metric is wrong by percent.
REL_TOL = 1e-6

_SUM = r"Σ\s*([a-z_]+)"
_PER90 = re.compile(rf"^{_SUM}\s*/\s*Σ\s*minutes_played\s*×\s*90$")
_PER90_PAIR = re.compile(rf"^\(\s*{_SUM}\s*\+\s*{_SUM}\s*\)\s*/\s*Σ\s*minutes_played\s*×\s*90$")
_PERCENT = re.compile(rf"^{_SUM}\s*/\s*{_SUM}\s*×\s*100$")
_RATIO_MINUS = re.compile(rf"^{_SUM}\s*/\s*Σ\s*\(\s*([a-z_]+)\s*−\s*([a-z_]+)\s*\)$")
_DIFFERENCE = re.compile(rf"^{_SUM}\s*−\s*{_SUM}$")


class FormulaError(Exception):
    """A formula in metrics.yaml is not one of the four declared shapes."""


Totals = dict[str, float]
Evaluator = Callable[[Totals], float | None]


@dataclass(frozen=True)
class Formula:
    """A parsed formula: the columns it needs, and how to combine them."""

    columns: tuple[str, ...]
    evaluate: Evaluator


def _divide(numerator: float, denominator: float, scale: float) -> float | None:
    """A zero denominator is NULL, not zero (D-004)."""
    if denominator == 0:
        return None
    return numerator / denominator * scale


def parse_formula(formula: str) -> Formula:
    """Turn a declared formula string into something executable."""
    text = formula.strip()

    match = _PER90.match(text)
    if match:
        (column,) = match.groups()
        return Formula(
            (column, "minutes_played"),
            lambda totals, c=column: _divide(totals[c], totals["minutes_played"], 90.0),
        )

    match = _PER90_PAIR.match(text)
    if match:
        left, right = match.groups()
        return Formula(
            (left, right, "minutes_played"),
            lambda totals, a=left, b=right: _divide(
                totals[a] + totals[b], totals["minutes_played"], 90.0
            ),
        )

    match = _PERCENT.match(text)
    if match:
        numerator, denominator = match.groups()
        return Formula(
            (numerator, denominator),
            lambda totals, n=numerator, d=denominator: _divide(totals[n], totals[d], 100.0),
        )

    match = _RATIO_MINUS.match(text)
    if match:
        numerator, left, right = match.groups()
        return Formula(
            (numerator, left, right),
            lambda totals, n=numerator, a=left, b=right: _divide(
                totals[n], totals[a] - totals[b], 1.0
            ),
        )

    match = _DIFFERENCE.match(text)
    if match:
        left, right = match.groups()
        return Formula(
            (left, right),
            lambda totals, a=left, b=right: totals[a] - totals[b],
        )

    msg = f"unrecognised formula shape: {formula!r}"
    raise FormulaError(msg)


def formulas_for(config: MetricsConfig) -> dict[str, Formula]:
    """Every metric's formula, parsed. Raises on the first shape it cannot read."""
    return {metric.key: parse_formula(metric.formula) for metric in config.metrics}


def required_columns(config: MetricsConfig) -> tuple[str, ...]:
    """Every raw column any formula reads, plus what identifies the row."""
    columns = {"player_id", "comp", "team_id", "match_id", "minutes_played", "touches"}
    for formula in formulas_for(config).values():
        columns.update(formula.columns)
    return tuple(sorted(columns))


# --------------------------------------------------------------------------
# Raw aggregation: the independent route
# --------------------------------------------------------------------------


@dataclass
class PlayerTotals:
    """One player's season, summed from match rows in Python."""

    player_id: int
    comp: str
    matches: int
    totals: Totals

    @property
    def key(self) -> tuple[int, str]:
        return (self.player_id, self.comp)

    def value(self, formula: Formula) -> float | None:
        return formula.evaluate(self.totals)


_IDENTITY_COLUMNS = frozenset({"player_id", "comp", "team_id", "match_id"})


def _accumulate(
    rows: Iterable[dict[str, object]], columns: Iterable[str]
) -> dict[tuple[int, str], PlayerTotals]:
    """Sum match rows into one entry per player **per league**.

    Keyed on `(player_id, comp)`, which is `player_season`'s grain (D-014).
    The first version keyed on `player_id` alone and silently merged the
    league-switchers' two seasons into one - the comparison group for FW/eng
    came out 51 instead of 48 and every percentile in it shifted. The
    population is where that kind of mistake hides: the subject's own value
    was right, so nothing about the report looked wrong.
    """
    numeric = [column for column in columns if column not in _IDENTITY_COLUMNS]
    grouped: dict[tuple[int, str], PlayerTotals] = {}
    for row in rows:
        player_id = int(row["player_id"])  # type: ignore[arg-type]
        key = (player_id, str(row["comp"]))
        entry = grouped.get(key)
        if entry is None:
            entry = PlayerTotals(
                player_id=player_id,
                comp=str(row["comp"]),
                matches=0,
                totals=dict.fromkeys(numeric, 0.0),
            )
            grouped[key] = entry
        entry.matches += 1
        for column in numeric:
            raw = row.get(column)
            if raw is not None:
                entry.totals[column] += float(raw)  # type: ignore[arg-type]
    return grouped


@dataclass
class RawSource:
    """Raw match rows, fetched once per position group and reused.

    One fetch per position group rather than per player: a percentile needs
    the whole cell anyway, and 20 reports span at most nine groups.
    """

    conn: psycopg.Connection
    season: str
    config: MetricsConfig
    _groups: dict[str, dict[tuple[int, str], PlayerTotals]] = field(default_factory=dict)
    queries: int = 0

    @property
    def columns(self) -> tuple[str, ...]:
        return required_columns(self.config)

    def group(self, position_group: str) -> dict[tuple[int, str], PlayerTotals]:
        """Every player-league in this position group, summed from raw rows."""
        cached = self._groups.get(position_group)
        if cached is not None:
            return cached
        # Every numeric column is widened on the server. `real` columns are
        # rendered with ~7 significant digits otherwise, which put the first
        # run's metric values 4e-8 off and made 79 correct cells look wrong -
        # the same float32 trap D-017 found inside the view, met again at the
        # wire.
        selected = ", ".join(
            f"pms.{column}" if column in _IDENTITY_COLUMNS else f"pms.{column}::double precision"
            for column in self.columns
        )
        with self.conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                f"select {selected} from football.player_match_stats pms "
                "join football.player_season s "
                "  on s.player_id = pms.player_id and s.comp = pms.comp "
                " and s.season = pms.season "
                "where pms.season = %s and s.position_group = %s",
                (self.season, position_group),
            )
            rows = cur.fetchall()
        self.queries += 1
        totals = _accumulate(rows, self.columns)
        self._groups[position_group] = totals
        return totals

    def player(self, player_id: int, comp: str, position_group: str) -> PlayerTotals | None:
        return self.group(position_group).get((player_id, comp))


# --------------------------------------------------------------------------
# Percentiles, re-derived
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Ranking:
    percentile: float | None
    scope: str
    comp: str | None
    group_size: int


def midrank(value: float, population: list[float]) -> float:
    """`(below + 0.5 × ties) / n × 100`, the formula CLAUDE.md states.

    The view expresses the same thing through `percent_rank` and `cume_dist`
    so that Postgres handles the ties; written out directly here, which is
    the point of an independent reference.
    """
    below = sum(1 for other in population if other < value)
    ties = sum(1 for other in population if other == value)
    return 100.0 * (below + 0.5 * ties) / len(population)


def rank(
    *,
    value: float,
    metric: Metric,
    league_values: list[float],
    pooled_values: list[float],
    min_group_size: int,
) -> Ranking:
    """Re-derive percentile, scope and group size for one metric."""
    n_league = len(league_values)
    n_pooled = len(pooled_values)
    if max(n_league, n_pooled) < min_group_size:
        return Ranking(None, "insufficient", None, max(n_league, n_pooled))
    use_league = n_league >= min_group_size
    population = league_values if use_league else pooled_values
    raw = midrank(value, population)
    oriented = raw if metric.higher_is_better else 100.0 - raw
    return Ranking(
        percentile=oriented,
        scope="league_position" if use_league else "position_pooled",
        comp=None,
        group_size=len(population),
    )


# --------------------------------------------------------------------------
# Possession, re-derived from touches
# --------------------------------------------------------------------------


def avg_opponent_possession(
    conn: psycopg.Connection, player_id: int, comp: str, season: str
) -> float | None:
    """Minutes-weighted opponent touches share across the player's matches.

    Migration 004's proxy, written out in one pass instead of through the
    three stacked views, so the chain is checked rather than consulted.
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "select match_id, team_id, minutes_played from football.player_match_stats "
            "where player_id = %s and comp = %s and season = %s",
            (player_id, comp, season),
        )
        appearances = cur.fetchall()
        if not appearances:
            return None
        match_ids = sorted({int(row["match_id"]) for row in appearances})
        cur.execute(
            "select match_id, team_id, sum(touches)::double precision as team_touches "
            "from football.player_match_stats where match_id = any(%s) "
            "group by match_id, team_id",
            (match_ids,),
        )
        touches: dict[int, dict[int, float]] = {}
        for row in cur.fetchall():
            touches.setdefault(int(row["match_id"]), {})[int(row["team_id"])] = float(
                row["team_touches"]
            )

    weighted = 0.0
    minutes_total = 0.0
    for row in appearances:
        match_id = int(row["match_id"])
        team_id = int(row["team_id"])
        minutes = float(row["minutes_played"])
        sides = touches.get(match_id, {})
        own = sides.get(team_id)
        opponent = sum(value for key, value in sides.items() if key != team_id)
        if own is None or own + opponent == 0:
            continue
        weighted += opponent / (own + opponent) * 100.0 * minutes
        minutes_total += minutes
    if minutes_total == 0:
        return None
    return weighted / minutes_total


# --------------------------------------------------------------------------
# Cells
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Cell:
    """One number in a report, and the independently derived value beside it."""

    name: str
    reported: object
    expected: object
    ok: bool
    verified: bool = True
    note: str | None = None

    def __str__(self) -> str:
        if not self.verified:
            return f"{self.name}: {self.reported!r} (doğrulanmadı: {self.note})"
        return f"{self.name}: reported {self.reported!r}, expected {self.expected!r}"


def _close(reported: object, expected: object) -> bool:
    if reported is None or expected is None:
        return reported is None and expected is None
    if isinstance(reported, bool) or isinstance(expected, bool):
        return reported == expected
    if isinstance(reported, (int, float)) and isinstance(expected, (int, float)):
        return math.isclose(float(reported), float(expected), rel_tol=REL_TOL, abs_tol=1e-12)
    return reported == expected


def _cell(name: str, reported: object, expected: object, note: str | None = None) -> Cell:
    return Cell(
        name=name, reported=reported, expected=expected, ok=_close(reported, expected), note=note
    )


def _unverified(name: str, reported: object, note: str) -> Cell:
    return Cell(name=name, reported=reported, expected=None, ok=True, verified=False, note=note)


@dataclass
class ReportVerification:
    subject_id: str
    player_id: int
    cells: list[Cell] = field(default_factory=list)

    @property
    def verified_cells(self) -> list[Cell]:
        return [cell for cell in self.cells if cell.verified]

    @property
    def failures(self) -> list[Cell]:
        return [cell for cell in self.verified_cells if not cell.ok]

    @property
    def unverified(self) -> list[Cell]:
        return [cell for cell in self.cells if not cell.verified]

    @property
    def total(self) -> int:
        return len(self.verified_cells)

    @property
    def correct(self) -> int:
        return self.total - len(self.failures)


def verify_report(
    report: ScoutingReport,
    *,
    source: RawSource,
    conn: psycopg.Connection,
    subject_id: str,
) -> ReportVerification:
    """Check every number the report prints against a raw re-derivation."""
    config = source.config
    parsed = formulas_for(config)
    definitions = {metric.key: metric for metric in config.metrics}
    result = ReportVerification(subject_id=subject_id, player_id=report.player_id)

    group = source.group(report.position_group)
    totals = group.get((report.player_id, report.comp))
    if totals is None:
        result.cells.append(
            Cell(
                name="sample.rows",
                reported=report.minutes_played,
                expected=None,
                ok=False,
                note="no raw match rows for this player in the declared position group",
            )
        )
        return result

    result.cells.append(
        _cell("sample.minutes_played", report.minutes_played, totals.totals["minutes_played"])
    )
    result.cells.append(_cell("sample.matches", report.matches, totals.matches))

    # Percentile populations, per metric, per scope. Computed lazily: a
    # report touches ~20 of the 38 metrics.
    league_members = [entry for entry in group.values() if entry.comp == report.comp]
    qualified_league = [
        e for e in league_members if e.totals["minutes_played"] >= config.min_minutes
    ]
    qualified_pooled = [
        e for e in group.values() if e.totals["minutes_played"] >= config.min_minutes
    ]

    def population(formula: Formula, members: list[PlayerTotals]) -> list[float]:
        values = [member.value(formula) for member in members]
        return [value for value in values if value is not None]

    possession = avg_opponent_possession(conn, report.player_id, report.comp, report.season)
    result.cells.append(
        _cell("sample.avg_opponent_possession_pct", report.avg_opponent_possession_pct, possession)
    )

    for metric in [*report.metrics, *report.xg.metrics]:
        formula = parsed.get(metric.key)
        definition = definitions.get(metric.key)
        if formula is None or definition is None:
            result.cells.append(
                Cell(
                    name=f"metric.{metric.key}",
                    reported=metric.value,
                    expected=None,
                    ok=False,
                    note="the report printed a metric that metrics.yaml does not define",
                )
            )
            continue
        expected_value = totals.value(formula)
        result.cells.append(_cell(f"metric.{metric.key}.value", metric.value, expected_value))

        if report.qualified and expected_value is not None:
            ranking = rank(
                value=expected_value,
                metric=definition,
                league_values=population(formula, qualified_league),
                pooled_values=population(formula, qualified_pooled),
                min_group_size=config.min_group_size,
            )
            result.cells.append(
                _cell(f"metric.{metric.key}.percentile", metric.percentile, ranking.percentile)
            )
            result.cells.append(
                _cell(
                    f"metric.{metric.key}.group_size",
                    metric.comparison_group_size,
                    ranking.group_size,
                )
            )
            result.cells.append(
                _cell(f"metric.{metric.key}.scope", metric.comparison_scope, ranking.scope)
            )
        else:
            # Day 7's degrade-and-report: below the threshold there is no
            # population, so the only checkable claim is that no percentile
            # was handed out.
            result.cells.append(_cell(f"metric.{metric.key}.percentile", metric.percentile, None))
            result.cells.append(
                _unverified(
                    f"metric.{metric.key}.group_size",
                    metric.comparison_group_size,
                    "eşik altı oyuncuda grup büyüklüğü metriğin en geniş grubundan gelir, "
                    "bağımsız bir nicelik değil",
                )
            )

        if metric.possession_adjusted_value is not None:
            expected_padj = (
                None
                if possession in (None, 0) or expected_value is None
                else expected_value * 50.0 / possession
            )
            result.cells.append(
                _cell(
                    f"metric.{metric.key}.padj",
                    metric.possession_adjusted_value,
                    expected_padj,
                )
            )

    # Category scores: the mean of the percentiles the report itself printed,
    # recomputed from the percentiles derived above rather than from the
    # report's, so a wrong percentile cannot cancel out in the average.
    by_name = {cell.name: cell for cell in result.cells}
    for category in report.categories:
        derived: list[float] = []
        for metric in category.metrics:
            cell = by_name.get(f"metric.{metric.key}.percentile")
            if cell is not None and isinstance(cell.expected, float):
                derived.append(cell.expected)
        expected_score = sum(derived) / len(derived) if derived else None
        result.cells.append(
            _cell(f"category.{category.category}.score", category.score, expected_score)
        )

    result.cells.extend(_xg_cells(report, conn))
    result.cells.extend(_similarity_cells(report, conn))
    return result


def _xg_cells(report: ScoutingReport, conn: psycopg.Connection) -> list[Cell]:
    """Shot-level totals, re-derived from `shots`.

    The report's xG section comes from `xg_analysis`, which reads the same
    table - so what is checked here is the filter, not the arithmetic: own
    goals are not shots (86 of them carry a NULL xG while
    `player_season_stats.shots` counts them, D-040), shoot-outs are not part
    of a season, and penalties are outside every npxG figure.
    """
    simulation = report.xg.simulation
    if simulation is None:
        return []
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "select count(*) filter (where not coalesce(is_penalty, false) "
            "                          and xg is not null)            as sim_shots, "
            "       coalesce(sum(xg::double precision) "
            "                 filter (where not coalesce(is_penalty, false)), 0) "
            "                                                         as npxg, "
            "       count(*) filter (where coalesce(is_goal, false) "
            "                          and not coalesce(is_penalty, false)) as np_goals "
            "from football.shots "
            "where player_id = %s and comp = %s and season = %s "
            "  and coalesce(is_own_goal, false) = false "
            "  and coalesce(is_shootout, false) = false "
            "  and x is not null and y is not null",
            (report.player_id, report.comp, report.season),
        )
        row = cur.fetchone() or {}
    return [
        _cell(
            "xg.simulation.shots_simulated",
            simulation.shots_simulated,
            int(row.get("sim_shots", 0)),
        ),
        _cell("xg.simulation.xg_total", simulation.xg_total, float(row.get("npxg", 0.0))),
        _cell("xg.simulation.actual_goals", simulation.actual_goals, int(row.get("np_goals", 0))),
    ]


def _comp_code(value: str) -> str:
    """The stored code for a league however the report wrote it."""
    try:
        return normalize_comp(value)
    except UnknownCompetitionError:
        return value


def _similarity_cells(report: ScoutingReport, conn: psycopg.Connection) -> list[Cell]:
    """Facts about the similar players; never their ranking (D-041).

    Minutes come from raw match rows, so the figure the report prints beside
    each neighbour is checked the same way the subject's own is. The broad
    group is checked against `FINE_TO_BROAD` because day 8 searches inside one
    broad pool: a neighbour from another pool would mean the vector space was
    queried wrong, which is a fact about the search and not a score.
    """
    cells: list[Cell] = [
        _unverified(
            "similarity.scores",
            [profile.similarity for profile in report.similarity.profiles],
            "benzerlik skoru yeniden sıralanmaz: ikinci bir kosinüs uygulaması "
            "farkı rapora yazar (D-041)",
        )
    ]
    if not report.similarity.profiles:
        return cells
    expected_broad = FINE_TO_BROAD.get(report.position_group, report.position_group_broad)
    player_ids = [profile.player_id for profile in report.similarity.profiles]
    # The report prints the league's display name (`comp_name`), the data
    # stores the code. Looking a neighbour up by the printed name found
    # nothing and reported every minute figure as unverifiable - day 12's
    # `comp = 'Premier League'` silent-empty trap, inside a benchmark.
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "select player_id, comp, sum(minutes_played)::double precision as minutes "
            "from football.player_match_stats "
            "where player_id = any(%s) and season = %s group by player_id, comp",
            (player_ids, report.season),
        )
        minutes = {(int(row["player_id"]), str(row["comp"])): float(row["minutes"]) for row in cur}
    for profile in report.similarity.profiles:
        observed = minutes.get((profile.player_id, _comp_code(profile.comp)))
        cells.append(
            _cell(f"similarity.{profile.rank}.minutes_played", profile.minutes_played, observed)
        )
        broad = FINE_TO_BROAD.get(profile.position_group, profile.position_group)
        cells.append(
            Cell(
                name=f"similarity.{profile.rank}.broad_pool",
                reported=broad,
                expected=expected_broad,
                ok=broad == expected_broad,
            )
        )
    return cells
