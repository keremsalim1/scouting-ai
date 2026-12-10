"""Load `evals/reports/players.yaml` and let it check itself.

The subjects of this benchmark are 20 player-seasons, and every one of them
carries a claim about the database: this player plays in this league, sits in
this position group, and is above or below the minutes threshold. Those
claims decide what the report is *supposed* to contain - a sub-threshold
subject must produce null percentiles and a warning, a `GK` subject must
produce an inapplicable xG section - so a stale claim would make a correct
report look wrong.

Day 6 learned that the hard way (a renamed column rotted a reference and the
model was blamed for it) and day 16 turned it into a rule: every expected
fact is a query. So this module re-reads minutes, matches, position group and
league for all 20 ids and refuses to run when a declaration no longer holds.

Nothing here calls a model, so `make eval-reports-gold` is free and runs in CI
next to the other three gold-set validators.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import psycopg
import yaml
from psycopg.rows import dict_row

from football_ai.data.db import REPO_ROOT
from football_ai.metrics import load as load_metrics
from football_ai.naming import normalize_comp, normalize_season

SUBJECTS_PATH = REPO_ROOT / "evals" / "reports" / "players.yaml"

# The sample size the plan names. A benchmark that silently shrinks reports a
# different measurement under the same name (day 16).
EXPECTED_SUBJECTS = 20

# Selection rules a subject may declare. `cell_mean_minutes` is the
# structural sample; `edge_case` is a named section of the report that the
# cell sample does not reach. Anything else is a typo.
RULES = frozenset({"cell_mean_minutes", "edge_case"})


class GoldSetError(Exception):
    """The subject file is not usable. Raised before any report is built."""


@dataclass(frozen=True)
class Subject:
    id: str
    player_id: int
    comp: str
    position_group: str
    qualified: bool
    rule: str
    note: str | None = None

    @property
    def cell(self) -> tuple[str, bool]:
        return (self.position_group, self.qualified)


@dataclass(frozen=True)
class Thresholds:
    numeric_accuracy: float
    mandatory_fields: float
    faithfulness: float


@dataclass(frozen=True)
class GoldSet:
    season: str
    subjects: tuple[Subject, ...]
    thresholds: Thresholds

    def by_id(self) -> dict[str, Subject]:
        return {subject.id: subject for subject in self.subjects}


@dataclass(frozen=True)
class Finding:
    subject_id: str
    problem: str


@dataclass
class Validation:
    findings: list[Finding] = field(default_factory=list)
    min_minutes: int = 0
    observed: dict[str, dict[str, Any]] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.findings


def load(path: Path = SUBJECTS_PATH) -> GoldSet:
    """Read the subject file, or raise `GoldSetError` describing why not."""
    if not path.exists():
        msg = f"subject file not found: {path}"
        raise GoldSetError(msg)
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        msg = "the subject file must be a mapping"
        raise GoldSetError(msg)

    season = normalize_season(str(raw.get("season", "2025/26")))

    thresholds_raw = raw.get("thresholds") or {}
    try:
        thresholds = Thresholds(
            numeric_accuracy=float(thresholds_raw["numeric_accuracy"]),
            mandatory_fields=float(thresholds_raw["mandatory_fields"]),
            faithfulness=float(thresholds_raw["faithfulness"]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        msg = f"thresholds must declare numeric_accuracy, mandatory_fields, faithfulness: {exc}"
        raise GoldSetError(msg) from exc
    for name, value in (
        ("numeric_accuracy", thresholds.numeric_accuracy),
        ("mandatory_fields", thresholds.mandatory_fields),
        ("faithfulness", thresholds.faithfulness),
    ):
        if not 0.0 < value <= 1.0:
            msg = f"threshold {name} must be in (0, 1], got {value}"
            raise GoldSetError(msg)

    entries = raw.get("subjects")
    if not isinstance(entries, list) or not entries:
        msg = "the subject file must list subjects"
        raise GoldSetError(msg)

    subjects: list[Subject] = []
    seen_ids: set[str] = set()
    seen_players: set[tuple[int, str]] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            msg = f"each subject must be a mapping, got {type(entry).__name__}"
            raise GoldSetError(msg)
        try:
            subject = Subject(
                id=str(entry["id"]),
                player_id=int(entry["player_id"]),
                comp=normalize_comp(str(entry["comp"])),
                position_group=str(entry["position_group"]),
                qualified=bool(entry["qualified"]),
                rule=str(entry["rule"]),
                note=str(entry["note"]) if entry.get("note") else None,
            )
        except (KeyError, TypeError, ValueError) as exc:
            msg = f"subject {entry.get('id', '?')!r} is incomplete: {exc}"
            raise GoldSetError(msg) from exc
        if subject.id in seen_ids:
            msg = f"duplicate subject id {subject.id!r}"
            raise GoldSetError(msg)
        if (subject.player_id, subject.comp) in seen_players:
            msg = f"subject {subject.id!r} repeats player {subject.player_id} in {subject.comp}"
            raise GoldSetError(msg)
        if subject.rule not in RULES:
            msg = f"subject {subject.id!r} declares unknown rule {subject.rule!r}"
            raise GoldSetError(msg)
        seen_ids.add(subject.id)
        seen_players.add((subject.player_id, subject.comp))
        subjects.append(subject)

    if len(subjects) != EXPECTED_SUBJECTS:
        msg = f"expected {EXPECTED_SUBJECTS} subjects, found {len(subjects)}"
        raise GoldSetError(msg)

    cells = {subject.cell for subject in subjects if subject.rule == "cell_mean_minutes"}
    duplicated = [
        subject.id
        for subject in subjects
        if subject.rule == "cell_mean_minutes"
        and sum(
            1
            for other in subjects
            if other.rule == "cell_mean_minutes" and other.cell == subject.cell
        )
        > 1
    ]
    if duplicated:
        msg = f"two cell subjects share one cell: {duplicated}"
        raise GoldSetError(msg)
    if not cells:
        msg = "no structural cell subject left; the sample would be hand-picked"
        raise GoldSetError(msg)

    return GoldSet(season=season, subjects=tuple(subjects), thresholds=thresholds)


def validate(gold: GoldSet, conn: psycopg.Connection) -> Validation:
    """Re-read every declaration from the database.

    What this catches is a benchmark that has rotted rather than a system that
    has broken: a subject who was sub-threshold when the sample was drawn and
    is no longer (or a position group reassigned by a day-3 change) would
    otherwise be scored against the wrong expectations.

    The cell coverage check runs the other way round: every
    (position group x qualified) cell that exists in the database must have a
    subject. A cell that appears later - a new position group, say - makes the
    sample incomplete, and a sample that quietly stops covering the
    population is day 14's hand-picked player with extra steps.
    """
    result = Validation()
    metrics = load_metrics()
    result.min_minutes = metrics.min_minutes

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "select player_id, comp, player, position_group, position_source, "
            "minutes_played, matches, clubs "
            "from football.player_season where season = %s",
            (gold.season,),
        )
        rows = {(row["player_id"], row["comp"]): row for row in cur.fetchall()}

    if not rows:
        result.findings.append(
            Finding("*", f"no player_season rows for season {gold.season!r}; is the ETL loaded?")
        )
        return result

    for subject in gold.subjects:
        row = rows.get((subject.player_id, subject.comp))
        if row is None:
            result.findings.append(
                Finding(
                    subject.id,
                    f"player {subject.player_id} has no {subject.comp} row in {gold.season}",
                )
            )
            continue
        result.observed[subject.id] = dict(row)
        if row["position_group"] != subject.position_group:
            result.findings.append(
                Finding(
                    subject.id,
                    f"position group is {row['position_group']!r}, "
                    f"the file says {subject.position_group!r}",
                )
            )
        observed_qualified = row["minutes_played"] >= metrics.min_minutes
        if observed_qualified != subject.qualified:
            result.findings.append(
                Finding(
                    subject.id,
                    f"{row['minutes_played']} minutes against a threshold of "
                    f"{metrics.min_minutes} makes qualified={observed_qualified}, "
                    f"the file says {subject.qualified}",
                )
            )

    declared = {subject.cell for subject in gold.subjects if subject.rule == "cell_mean_minutes"}
    present = {
        (row["position_group"], row["minutes_played"] >= metrics.min_minutes)
        for row in rows.values()
    }
    for cell in sorted(present - declared):
        result.findings.append(
            Finding(
                "*",
                f"cell {cell[0]} / qualified={cell[1]} exists in the data but no subject covers it",
            )
        )
    for cell in sorted(declared - present):
        result.findings.append(
            Finding("*", f"cell {cell[0]} / qualified={cell[1]} is declared but no player is in it")
        )
    return result
