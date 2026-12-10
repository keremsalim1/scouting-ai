"""`ScoutingReport`: the report standard as a schema, not as a prompt.

CLAUDE.md lists what every scouting report must carry, and until now that
list lived in prose - which means a report could omit a comparison group size
and nothing would notice. This module turns the list into a Pydantic model
whose validators refuse an incomplete report, so "mandatory fields present"
is a type error rather than a review comment.

Two layers, deliberately separated:

**The evidence layer is built here, from the database.** Identity, sample,
metrics with their percentile *and* their comparison group size *and* their
definition and formula, similar profiles, data coverage, the xG reading,
limitations, attribution. Every number in a report comes from this layer.

**The narrative layer (narrative.py) is written by the model and holds only
prose.** Its schema has no numeric field at all. That is day 13's lesson
applied to structured output: an argument the schema does not ask for is an
argument the model cannot get wrong. The model can still *type* a number into
a sentence, so `unsupported_numbers` checks every number in the prose against
the evidence set and the report declares its own violations in
`narrative_unsupported_numbers` rather than hiding them. Day 17 turns that
field into a rate; here it only has to be visible.

Three things this module does *not* do, each for a reason:

* It does not refuse a player below the minutes threshold. Day 7's profile
  already degrades and reports (null percentiles, a sample warning), and a
  report that cannot be produced for 651 of 1 723 players is not a report
  standard. The validator instead *requires* the warning in that case.
* It does not leave a section silently empty. A missing similarity list
  carries the reason it is missing; an inapplicable xG reading says why. An
  empty section and an unavailable one look identical on screen otherwise.
* It does not call an LLM. The evidence report is free and deterministic, so
  the API can serve it without a provider and the tests can assert on it.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

import psycopg
from psycopg.rows import dict_row
from pydantic import BaseModel, Field, model_validator

from football_ai.metrics import Metric
from football_ai.metrics import load as load_metrics
from football_ai.naming import comp_name, season_label
from football_ai.scouting.profile import PlayerProfile, player_profile
from football_ai.scouting.similarity import (
    SIMILARITY_NOTE,
    PlayerNotQualifiedError,
    StaleVectorsError,
    similar_players,
)
from football_ai.scouting.xg import XgSimulation, xg_analysis

DATA_ATTRIBUTION = "openplay (Noah Bair)"

# The metrics an xG reading is built from, in the order a report reads them:
# volume, conversion, the residual, and the per-shot quality that explains it.
XG_METRIC_KEYS = (
    "npxg_per90",
    "non_penalty_goals_per90",
    "goals_minus_npxg",
    "npxg_per_shot",
)

# Attached to every xG reading. Not generated: "over-performance regresses"
# is the single most abused sentence in scouting writing, and letting the
# model phrase it per report is how it becomes a prediction. kb/xg-regression.md
# is the long form; this is the one line a report may not omit.
XG_REGRESSION_NOTE = (
    "G − xG tek sezonda büyük ölçüde şans ve örneklem büyüklüğüdür; "
    "yüksek fark geleceğe dair bir tahmin değildir ve ortalamaya dönme "
    "eğilimi gösterir."
)

_SIMILARITY_UNAVAILABLE_BELOW_THRESHOLD = (
    "benzerlik listesi yok: oyuncu {min_minutes} dakika eşiğinin altında, "
    "bu örneklemde profil benzerliği gürültüdür"
)


class ReportMetric(BaseModel):
    """One metric line, with everything needed to check it.

    `definition` and `formula` come from `config/metrics.yaml` (the runtime
    authority, D-018), not from the model: a report that explains a metric in
    the model's words has two definitions of it.
    """

    key: str
    label: str
    category: str
    value: float
    unit: str
    higher_is_better: bool
    percentile: float | None
    comparison_scope: str
    comparison_comp: str | None
    comparison_group_size: int
    possession_adjusted_value: float | None = None
    definition: str
    formula: str

    @model_validator(mode="after")
    def _percentile_needs_its_population(self) -> ReportMetric:
        if self.percentile is None:
            return self
        if self.comparison_group_size <= 0:
            msg = f"{self.key}: percentile {self.percentile} without a comparison group size"
            raise ValueError(msg)
        if not self.comparison_comp:
            msg = f"{self.key}: percentile {self.percentile} without a comparison scope"
            raise ValueError(msg)
        return self


class ReportCategory(BaseModel):
    category: str
    label: str
    score: float | None
    metrics: list[ReportMetric]


class SimilarProfile(BaseModel):
    rank: int
    player_id: int
    player: str
    teams: str
    comp: str
    position_group: str
    minutes_played: int
    similarity: float
    imputed_dimensions: int


class SimilaritySection(BaseModel):
    """Neighbours, or the reason there are none. Never silently empty."""

    profiles: list[SimilarProfile] = Field(default_factory=list)
    weighting: str | None = None
    comparison_pool_size: int | None = None
    metric_count: int | None = None
    unavailable_reason: str | None = None
    note: str = SIMILARITY_NOTE

    @model_validator(mode="after")
    def _empty_needs_a_reason(self) -> SimilaritySection:
        if self.profiles and self.unavailable_reason:
            msg = "similarity section has both profiles and an unavailable reason"
            raise ValueError(msg)
        if not self.profiles and not self.unavailable_reason:
            msg = "similarity section is empty without saying why"
            raise ValueError(msg)
        if self.profiles and self.note != SIMILARITY_NOTE:
            # D-032 requires this sentence verbatim on every similarity
            # result. Verbatim, because a paraphrase is what turns "style"
            # back into "quality" in the reader's head.
            msg = "the mandatory similarity note was altered"
            raise ValueError(msg)
        if self.profiles and (not self.comparison_pool_size or not self.weighting):
            msg = "similar profiles without their comparison pool size or weighting"
            raise ValueError(msg)
        return self


class XgAssessment(BaseModel):
    applicable: bool
    reason: str | None = None
    metrics: list[ReportMetric] = Field(default_factory=list)
    # Day 15's shot-level simulation. Optional on the model because an
    # `XgAssessment` is asserted in places that have no database connection,
    # but `scouting_report` always fills one of the two fields.
    simulation: XgSimulation | None = None
    simulation_unavailable_reason: str | None = None
    regression_note: str = XG_REGRESSION_NOTE

    @model_validator(mode="after")
    def _inapplicable_needs_a_reason(self) -> XgAssessment:
        if self.applicable and not self.metrics:
            msg = "xG assessment claims to apply but carries no metrics"
            raise ValueError(msg)
        if not self.applicable and not self.reason:
            msg = "xG assessment is absent without saying why"
            raise ValueError(msg)
        if self.simulation is not None and self.simulation_unavailable_reason:
            msg = "xG simulation is present and also claims to be unavailable"
            raise ValueError(msg)
        return self


class CoverageCheck(BaseModel):
    metric: str
    value: float | None
    target: float | None
    critical_floor: float | None
    status: str


class DataCoverage(BaseModel):
    """The day 1 validation run behind this report's competition.

    Reported rather than assumed: the data quality policy says a check may be
    `degraded` and the analysis continues, which is only honest if the report
    says which checks were degraded.
    """

    run_at: datetime | None = None
    data_tag: str | None = None
    checks: list[CoverageCheck] = Field(default_factory=list)
    disabled_features: list[str] = Field(default_factory=list)
    note: str | None = None

    @model_validator(mode="after")
    def _missing_coverage_is_stated(self) -> DataCoverage:
        if not self.checks and not self.note:
            msg = "data coverage is empty without saying why"
            raise ValueError(msg)
        return self


class ReportNarrative(BaseModel):
    """The only part a model writes. No numeric field, by construction.

    Every field is prose. `strengths` and `weaknesses` are lists of sentences
    rather than one block because the renderer needs bullets and splitting a
    paragraph on punctuation is how a sentence loses its qualifier.
    """

    summary: str
    role: str
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    sample_comment: str | None = None
    model: str | None = None

    @model_validator(mode="after")
    def _prose_is_present(self) -> ReportNarrative:
        if not self.summary.strip() or not self.role.strip():
            msg = "narrative summary and role are required"
            raise ValueError(msg)
        if not self.strengths:
            msg = "narrative must list at least one strength or say none stands out"
            raise ValueError(msg)
        return self


class ScoutingReport(BaseModel):
    # identity
    player_id: int
    player: str
    teams: str
    comp: str
    comp_name: str
    season: str
    season_label: str
    position_group: str
    position_group_broad: str
    position_source: str
    position_share: float | None
    # sample
    minutes_played: int
    matches: int
    min_minutes_threshold: int
    qualified: bool
    sample_warning: str | None
    avg_opponent_possession_pct: float | None
    possession_adjustment_note: str | None
    # body
    categories: list[ReportCategory]
    similarity: SimilaritySection
    xg: XgAssessment
    coverage: DataCoverage
    limitations: list[str]
    # narrative and its audit
    narrative: ReportNarrative | None = None
    narrative_unsupported_numbers: list[str] = Field(default_factory=list)
    data_attribution: str = DATA_ATTRIBUTION
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @model_validator(mode="after")
    def _mandatory_fields(self) -> ScoutingReport:
        if not self.categories or not any(c.metrics for c in self.categories):
            msg = "a report must carry at least one metric"
            raise ValueError(msg)
        if not self.limitations:
            msg = "a report must state its limitations"
            raise ValueError(msg)
        if not self.data_attribution:
            msg = "a report must credit the data source"
            raise ValueError(msg)
        if self.minutes_played < self.min_minutes_threshold:
            # The two halves of day 7's degrade-and-report, enforced
            # together: a warning without null percentiles would mean a
            # percentile was computed against a population the player is not
            # in, and null percentiles without a warning would read as
            # missing data rather than an excluded sample.
            if not self.sample_warning:
                msg = "below the minutes threshold without a sample warning"
                raise ValueError(msg)
            graded = [m.key for c in self.categories for m in c.metrics if m.percentile is not None]
            if graded:
                msg = f"below the minutes threshold but percentiles were given for {graded}"
                raise ValueError(msg)
        if self.qualified != (self.minutes_played >= self.min_minutes_threshold):
            msg = "qualified does not agree with minutes_played and the threshold"
            raise ValueError(msg)
        return self

    @property
    def metrics(self) -> list[ReportMetric]:
        return [metric for category in self.categories for metric in category.metrics]


# --------------------------------------------------------------------------
# Numeric audit: "the LLM produces no numbers", made checkable
# --------------------------------------------------------------------------

# Matches an unsigned number with optional group/decimal separators, so both
# "0,55" (Turkish) and "1,234.5" are one token rather than three.
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


def _interpretations(token: str) -> list[float]:
    """Every plausible reading of a numeric token.

    Turkish writes 0,55 and English writes 0.55, and a model answering a
    Turkish question about English-keyed metrics mixes both in one paragraph.
    Guessing the convention per token would make the audit depend on the
    locale of the prose; instead each token is read every way that parses and
    a match on any reading counts as supported. The failure mode this accepts
    (a number that happens to match under the wrong convention) is far rarer
    than the one it avoids (flagging every correctly quoted decimal).
    """
    candidates: set[float] = set()
    plain = token.replace(",", "").replace(".", "")
    if plain.isdigit():
        candidates.add(float(plain))
    for separator in (",", "."):
        if separator in token:
            head, _, tail = token.rpartition(separator)
            head = head.replace(",", "").replace(".", "")
            if head.isdigit() and tail.isdigit():
                candidates.add(float(f"{head}.{tail}"))
    return sorted(candidates)


def _decimals(token: str) -> int:
    for separator in (",", "."):
        if separator in token:
            tail = token.rpartition(separator)[2]
            if tail.isdigit():
                return len(tail)
    return 0


def evidence_numbers(report: ScoutingReport) -> set[float]:
    """Every number a sentence in this report is allowed to contain."""
    numbers: set[float] = {
        float(report.minutes_played),
        float(report.matches),
        float(report.min_minutes_threshold),
    }
    if report.position_share is not None:
        numbers |= {report.position_share, report.position_share * 100}
    if report.avg_opponent_possession_pct is not None:
        numbers.add(report.avg_opponent_possession_pct)
    for category in report.categories:
        if category.score is not None:
            numbers.add(category.score)
        for metric in category.metrics:
            numbers.add(metric.value)
            numbers.add(float(metric.comparison_group_size))
            if metric.percentile is not None:
                numbers.add(metric.percentile)
            if metric.possession_adjusted_value is not None:
                numbers.add(metric.possession_adjusted_value)
    for metric in report.xg.metrics:
        numbers.add(metric.value)
    if report.xg.simulation is not None:
        simulation = report.xg.simulation
        numbers |= {
            simulation.xg_total,
            simulation.mean_goals,
            simulation.sd_goals,
            simulation.p05,
            simulation.p50,
            simulation.p95,
            float(simulation.actual_goals),
            float(simulation.shots_simulated),
            float(simulation.n_simulations),
            simulation.prob_at_least_actual,
            # The probability is quoted as a percentage far more often than as
            # a fraction, and a narrative that writes "%12,2" is quoting the
            # evidence, not inventing a number.
            simulation.prob_at_least_actual * 100,
            simulation.prob_at_most_actual,
            simulation.prob_at_most_actual * 100,
        }
    if report.similarity.comparison_pool_size:
        numbers.add(float(report.similarity.comparison_pool_size))
    if report.similarity.metric_count:
        numbers.add(float(report.similarity.metric_count))
    for profile in report.similarity.profiles:
        # The rank is in the evidence because it is a position in a list the
        # report itself printed: "ikinci en benzer oyuncu" is a reference, not
        # a claim about football.
        numbers |= {profile.similarity, float(profile.minutes_played), float(profile.rank)}
    for check in report.coverage.checks:
        if check.value is not None:
            numbers.add(check.value)
    # The season is written as 2025/26 in prose; both halves are evidence.
    numbers |= {2025.0, 2026.0, 26.0}
    return numbers


def unsupported_numbers(report: ScoutingReport) -> list[str]:
    """Numeric tokens in the narrative that no evidence field supports.

    Rounding is allowed in the direction the prose chose: 0.55 supports
    "0,55" and "0,6" and "1", because a report that rounds a number it was
    given has still not invented one. Nothing else is: there is no allowance
    for small integers, so "5 gol" is flagged even though five is a plausible
    ordinal. A false flag costs a line in the report; a missed fabrication
    costs the one rule this project is built on.
    """
    if report.narrative is None:
        return []
    allowed = evidence_numbers(report)
    prose = " ".join(
        [
            report.narrative.summary,
            report.narrative.role,
            *report.narrative.strengths,
            *report.narrative.weaknesses,
            report.narrative.sample_comment or "",
        ]
    )
    unsupported: list[str] = []
    for token in _NUMBER.findall(prose):
        places = _decimals(token)
        readings = _interpretations(token)
        if any(round(evidence, places) == reading for reading in readings for evidence in allowed):
            continue
        if token not in unsupported:
            unsupported.append(token)
    return unsupported


def attach_narrative(report: ScoutingReport, narrative: ReportNarrative) -> ScoutingReport:
    """Return the report with prose attached and audited in one step.

    One function rather than an assignment, so a caller cannot store prose
    without running the audit: an unaudited narrative is indistinguishable
    from a clean one on screen.
    """
    audited = report.model_copy(update={"narrative": narrative})
    return audited.model_copy(
        update={"narrative_unsupported_numbers": unsupported_numbers(audited)}
    )


# --------------------------------------------------------------------------
# Assembly
# --------------------------------------------------------------------------


def _coverage(conn: psycopg.Connection, comp: str, season: str) -> DataCoverage:
    """The most recent validation run for this competition.

    `data_quality` is append-only and keyed by the report's `generated_at`
    (day 2), so "the latest run" is a max over that column rather than the
    last row inserted.
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            select run_at, data_tag, metric, value, target, critical_floor, status
            from data_quality
            where comp = %s and season = %s
              and run_at = (
                  select max(run_at) from data_quality where comp = %s and season = %s
              )
            order by metric
            """,
            (comp, season, comp, season),
        )
        rows = cur.fetchall()
    if not rows:
        return DataCoverage(
            note=(
                "veri kalitesi koşusu bulunamadı (make validate çalıştırılmamış); "
                "kapsam doğrulanmadı"
            )
        )

    run_at = rows[0]["run_at"]
    with conn.cursor() as cur:
        cur.execute(
            "select feature from data_quality_features "
            "where run_at = %s and status = 'disabled' order by feature",
            (run_at,),
        )
        disabled = [row[0] for row in cur.fetchall()]
    return DataCoverage(
        run_at=run_at,
        data_tag=rows[0]["data_tag"],
        checks=[
            CoverageCheck(
                metric=row["metric"],
                value=row["value"],
                target=row["target"],
                critical_floor=row["critical_floor"],
                status=row["status"],
            )
            for row in rows
        ],
        disabled_features=disabled,
    )


def _limitations(profile: PlayerProfile, similarity: SimilaritySection) -> list[str]:
    """What this report cannot tell you. Fixed text, from measured facts.

    Written here and not by the model because each line is a measurement or a
    documented absence (CLAUDE.md, kb/scope-and-limitations.md), and a model
    paraphrasing a limitation tends to soften it.
    """
    lines = [
        "Per-90 değerleri gerçek (uzatma dahil) dakikalara bölünür; 90 dakika "
        "varsayan kaynaklardan %8–11 düşük okunur ve yalnızca OpenPlay içinde "
        "karşılaştırılabilir.",
        "Yüzdelikler aynı lig + aynı pozisyon grubu + "
        f"{profile.min_minutes_threshold}+ dakika havuzunda hesaplanır; "
        "havuz 20 oyuncunun altına düşerse rol korunup ligler havuzlanır.",
        "Pres (pressure) olayı ve ilerletici taşıma verisi veri setinde yok; "
        "bu raporda savunma yoğunluğu ve topla ilerletme eksik ölçülür.",
        "Possession doğrudan ölçülmedi, maçtaki touches payından türetildi; "
        "possession düzeltmesi yalnızca savunma metriklerine uygulanır.",
        "2025/26 sezonu dışında veri yok: form eğrisi, sezonlar arası "
        "gelişim ve gelecek performans bu raporda değerlendirilemez.",
        "Sakatlık, sözleşme, piyasa değeri, yaş eğrisi ve video/tracking verisi sistemde hiç yok.",
    ]
    if profile.sample_warning:
        lines.insert(0, profile.sample_warning)
    if similarity.unavailable_reason:
        lines.append(similarity.unavailable_reason)
    if profile.possession_adjustment_note:
        lines.append(profile.possession_adjustment_note)
    return lines


def _similarity_section(
    conn: psycopg.Connection,
    profile: PlayerProfile,
    *,
    n: int,
    weighting: str,
) -> SimilaritySection:
    try:
        result = similar_players(
            conn,
            profile.player_id,
            profile.comp,
            profile.season,
            n=n,
            weighting=weighting,
        )
    except PlayerNotQualifiedError:
        return SimilaritySection(
            unavailable_reason=_SIMILARITY_UNAVAILABLE_BELOW_THRESHOLD.format(
                min_minutes=profile.min_minutes_threshold
            )
        )
    except StaleVectorsError as exc:
        # Surfaced as a section-level reason rather than raised: the rest of
        # the report is still correct, and a report that refuses to render
        # because an operator has not run `make build-vectors` hides the
        # metrics it could have shown.
        return SimilaritySection(unavailable_reason=f"benzerlik vektörleri güncel değil: {exc}")

    return SimilaritySection(
        profiles=[
            SimilarProfile(
                rank=rank,
                player_id=hit.player_id,
                player=hit.player,
                teams=hit.teams,
                comp=comp_name(hit.comp),
                position_group=hit.position_group,
                minutes_played=hit.minutes_played,
                similarity=hit.similarity,
                imputed_dimensions=hit.imputed_dimensions,
            )
            for rank, hit in enumerate(result.results, start=1)
        ],
        weighting=result.weighting,
        comparison_pool_size=result.comparison_pool_size,
        metric_count=len(result.metric_keys),
        note=result.similarity_note,
    )


def _xg_assessment(
    conn: psycopg.Connection,
    profile: PlayerProfile,
    by_key: dict[str, ReportMetric],
    definitions: dict[str, Metric],
) -> XgAssessment:
    """The xG reading, queried independently of the radar's categories.

    This was the first thing a real report got wrong. `shooting` is only in
    the radar for AM, W and FW (day 7's POSITION_CATEGORIES), so a defensive
    midfielder's profile carries no shot metrics at all - and the section
    reported "no shot records", which is a different and false statement: a
    deep midfielder with eight goals has shot metrics, his *radar* does not
    show them. A wrong reason is worse than a missing section, because the
    reader acts on it.

    So the four xG metrics are read from `player_metrics` directly when the
    profile did not already carry them. `player_metrics` excludes players
    below the threshold by construction (day 4), which is why the fallback to
    the profile's own values comes first for them.

    Day 15 attached the simulation. Until then the regression note - "a
    one-season G - xG difference is largely variance" - stood in the report
    with nothing behind it, which is the shape of claim this project does not
    make anywhere else.
    """
    if profile.position_group == "GK":
        return XgAssessment(
            applicable=False,
            reason="kaleciler için şut bazlı xG değerlendirmesi anlamlı değil",
        )

    present = [by_key[key] for key in XG_METRIC_KEYS if key in by_key]
    missing = [key for key in XG_METRIC_KEYS if key not in by_key]
    if missing and profile.minutes_played >= profile.min_minutes_threshold:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "select metric, label, unit, category, higher_is_better, value, "
                "percentile, comparison_scope, comparison_comp, comparison_group_size "
                "from player_metrics "
                "where player_id = %s and comp = %s and season = %s and metric = any(%s)",
                (profile.player_id, profile.comp, profile.season, missing),
            )
            rows = {row["metric"]: row for row in cur.fetchall()}
        for key in missing:
            row = rows.get(key)
            definition = definitions.get(key)
            if row is None or definition is None:
                continue
            present.append(
                ReportMetric(
                    key=key,
                    label=row["label"],
                    category=row["category"],
                    value=row["value"],
                    unit=row["unit"],
                    higher_is_better=row["higher_is_better"],
                    percentile=row["percentile"],
                    comparison_scope=row["comparison_scope"],
                    comparison_comp=row["comparison_comp"],
                    comparison_group_size=row["comparison_group_size"],
                    definition=definition.definition,
                    formula=definition.formula,
                )
            )
        present.sort(key=lambda metric: XG_METRIC_KEYS.index(metric.key))

    if not present:
        # A player with no shots at all: `npxg_per_shot` divides by zero and
        # day 4 returns NULL rather than 0, so the metric is absent instead of
        # claiming a zero conversion rate.
        return XgAssessment(
            applicable=False,
            reason=(
                "şut bazlı metrik bulunamadı: bu oyuncu-sezonda kayıtlı şut yok "
                "(payda 0 olduğu için oranlar NULL döner)"
            ),
        )
    analysis = xg_analysis(conn, profile.player_id, profile.comp, profile.season)
    return XgAssessment(
        applicable=True,
        metrics=present,
        simulation=analysis.simulation,
        simulation_unavailable_reason=analysis.simulation_unavailable_reason,
    )


def scouting_report(
    conn: psycopg.Connection,
    player_id: int,
    comp: str,
    season: str,
    *,
    n_similar: int = 5,
    weighting: str = "role",
) -> ScoutingReport:
    """Assemble the evidence half of a report. No LLM, no network.

    Raises `PlayerNotFoundError` (from day 7) when the player-season does not
    exist. Everything else degrades into a stated reason, because a report is
    the artefact a scout reads and a missing section it cannot explain is
    worse than a section that explains itself.
    """
    profile = player_profile(conn, player_id, comp, season)
    metrics_config = load_metrics()
    definitions = {metric.key: metric for metric in metrics_config.metrics}
    labels = metrics_config.categories

    categories: list[ReportCategory] = []
    by_key: dict[str, ReportMetric] = {}
    for category in profile.categories:
        lines: list[ReportMetric] = []
        for metric in category.metrics:
            definition = definitions.get(metric.key)
            if definition is None:
                # metrics.yaml is the runtime authority: a metric the profile
                # carries but the config does not define cannot be explained,
                # and an unexplained number does not belong in a report.
                continue
            line = ReportMetric(
                key=metric.key,
                label=metric.label,
                category=category.category,
                value=metric.value,
                unit=metric.unit,
                higher_is_better=metric.higher_is_better,
                percentile=metric.percentile,
                comparison_scope=metric.comparison_scope,
                comparison_comp=metric.comparison_comp,
                comparison_group_size=metric.comparison_group_size,
                possession_adjusted_value=metric.possession_adjusted_value,
                definition=definition.definition,
                formula=definition.formula,
            )
            lines.append(line)
            by_key[line.key] = line
        categories.append(
            ReportCategory(
                category=category.category,
                label=labels.get(category.category, category.category),
                score=category.score,
                metrics=lines,
            )
        )

    similarity = _similarity_section(conn, profile, n=n_similar, weighting=weighting)
    return ScoutingReport(
        player_id=profile.player_id,
        player=profile.player,
        teams=profile.teams,
        comp=profile.comp,
        comp_name=comp_name(profile.comp),
        season=profile.season,
        season_label=season_label(profile.season),
        position_group=profile.position_group,
        position_group_broad=profile.position_group_broad,
        position_source=profile.position_source,
        position_share=profile.position_share,
        minutes_played=profile.minutes_played,
        matches=profile.matches,
        min_minutes_threshold=profile.min_minutes_threshold,
        qualified=profile.minutes_played >= profile.min_minutes_threshold,
        sample_warning=profile.sample_warning,
        avg_opponent_possession_pct=profile.avg_opponent_possession_pct,
        possession_adjustment_note=profile.possession_adjustment_note,
        categories=categories,
        similarity=similarity,
        xg=_xg_assessment(conn, profile, by_key, definitions),
        coverage=_coverage(conn, profile.comp, profile.season),
        limitations=_limitations(profile, similarity),
        data_attribution=profile.data_attribution,
    )


__all__ = [
    "DATA_ATTRIBUTION",
    "XG_REGRESSION_NOTE",
    "CoverageCheck",
    "DataCoverage",
    "ReportCategory",
    "ReportMetric",
    "ReportNarrative",
    "ScoutingReport",
    "SimilarProfile",
    "SimilaritySection",
    "XgAssessment",
    "attach_narrative",
    "evidence_numbers",
    "scouting_report",
    "unsupported_numbers",
]
