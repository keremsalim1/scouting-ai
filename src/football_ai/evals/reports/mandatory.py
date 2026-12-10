"""Does the rendered report carry everything CLAUDE.md says it must?

Day 14 put the mandatory-field list into `ScoutingReport`'s validators, so an
incomplete report cannot be *constructed*. That is the stronger half of the
guarantee and it is already tested. What it does not cover is the half the
reader actually sees: the validator knows `limitations` is non-empty, not that
`render_markdown` printed it. A section dropped from the renderer would pass
every schema test and remove the group size from every table on screen.

So these checks run against the markdown, and they are deliberately *not*
word searches over prose. Day 13's lesson: a fluent answer passed
`must_contain: ["yok"]` while getting the substance backwards. Each check here
asserts a structural fact instead - a heading exists, a row carries a number
the evidence also carries, a sentence appears verbatim because D-032 requires
it verbatim. The one place a literal string is right is where the standard
itself names a literal string.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from football_ai.scouting.report import DATA_ATTRIBUTION, ScoutingReport
from football_ai.scouting.similarity import SIMILARITY_NOTE

# Headings every report must render, whatever the player's position or sample.
REQUIRED_HEADINGS = (
    "## Metrikler",
    "## xG değerlendirmesi",
    "## Benzer profiller",
    "## Veri kapsamı",
    "## Metrik tanımları",
    "## Sınırlamalar",
)


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str | None = None


def check_report(report: ScoutingReport, markdown: str) -> list[Check]:
    """Every mandatory element of the report standard, checked on the output."""
    checks: list[Check] = []

    def record(name: str, ok: bool, detail: str | None = None) -> None:
        checks.append(Check(name=name, ok=ok, detail=None if ok else detail))

    # Identity and sample: who, where, when, how much.
    record("identity.player", report.player in markdown, "player name missing from the markdown")
    record("identity.teams", report.teams in markdown, "club(s) missing")
    record("identity.comp", report.comp_name in markdown, "competition name missing")
    record("identity.season", report.season_label in markdown, "season label missing")
    record(
        "identity.position_group",
        report.position_group in markdown and report.position_group_broad in markdown,
        "position group or broad pool missing",
    )
    record("sample.minutes", str(report.minutes_played) in markdown, "minutes missing")
    record("sample.matches", str(report.matches) in markdown, "match count missing")
    record(
        "sample.threshold",
        str(report.min_minutes_threshold) in markdown,
        "the minimum minutes used is not stated",
    )

    # The sample warning is mandatory exactly when the player is below the
    # threshold, and must reach the screen - not just the object.
    if report.qualified:
        record("sample.warning", True)
    else:
        record(
            "sample.warning",
            bool(report.sample_warning) and report.sample_warning in markdown,
            "below the threshold but the warning is not rendered",
        )

    for heading in REQUIRED_HEADINGS:
        record(f"section{heading.replace('## ', '.')}", heading in markdown, "section missing")

    # Every metric: per-90 value, percentile, comparison group size, and a
    # definition with its formula. The group size is the one CLAUDE.md
    # singles out, because a percentile without its population is not a
    # measurement.
    for metric in [*report.metrics, *report.xg.metrics]:
        record(
            f"metric.{metric.key}.label",
            metric.label in markdown,
            "metric not rendered",
        )
        record(
            f"metric.{metric.key}.group_size",
            re.search(rf"\|\s*{metric.comparison_group_size}\s*\|", markdown) is not None,
            "comparison group size not rendered",
        )
        record(
            f"metric.{metric.key}.definition",
            metric.definition in markdown and metric.formula in markdown,
            "definition or formula missing from the glossary",
        )

    # Similar profiles, or the reason there are none - never silently empty.
    if report.similarity.profiles:
        record(
            "similarity.note",
            SIMILARITY_NOTE in markdown,
            "the mandatory similarity sentence is not rendered verbatim",
        )
        record(
            "similarity.pool_size",
            str(report.similarity.comparison_pool_size) in markdown,
            "comparison pool size not rendered",
        )
        record(
            "similarity.profiles",
            all(profile.player in markdown for profile in report.similarity.profiles),
            "a similar player is missing from the table",
        )
    else:
        record(
            "similarity.reason",
            bool(report.similarity.unavailable_reason)
            and report.similarity.unavailable_reason in markdown,
            "empty similarity section without a rendered reason",
        )

    # The xG reading: either the numbers or the reason it does not apply.
    if report.xg.applicable:
        record(
            "xg.metrics",
            all(metric.label in markdown for metric in report.xg.metrics),
            "an xG metric is missing",
        )
        record(
            "xg.regression_note",
            report.xg.regression_note in markdown,
            "the regression-to-the-mean note is missing",
        )
        if report.xg.simulation is not None:
            record(
                "xg.simulation",
                report.xg.simulation.independence_note in markdown,
                "the simulation's independence caveat is missing",
            )
    else:
        record(
            "xg.reason",
            bool(report.xg.reason) and report.xg.reason in markdown,
            "xG section is inapplicable without a rendered reason",
        )

    # Data coverage, limitations, attribution.
    record(
        "coverage.rendered",
        all(check.metric in markdown for check in report.coverage.checks)
        if report.coverage.checks
        else bool(report.coverage.note and report.coverage.note in markdown),
        "data coverage is neither tabulated nor explained",
    )
    record(
        "limitations",
        all(item in markdown for item in report.limitations),
        "a limitation is not rendered",
    )
    record(
        "attribution",
        DATA_ATTRIBUTION in markdown,
        f"the report does not credit {DATA_ATTRIBUTION}",
    )

    # The numeric audit of the narrative is itself a mandatory element: when
    # it finds something, the report has to say so (day 14 prints violations
    # above the prose rather than hiding them).
    if report.narrative_unsupported_numbers:
        record(
            "narrative.audit_declared",
            all(token in markdown for token in report.narrative_unsupported_numbers),
            "unsupported numbers were found but not declared in the markdown",
        )
    return checks
