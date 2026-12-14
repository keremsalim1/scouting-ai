"""The stable-set gate: questions that always passed must keep passing.

Why this exists instead of a higher threshold - measured, not assumed. Day 20
broke the schema prompt on purpose and the gate passed the broken run (71.4%
against a 70% threshold). Day 21 ran the healthy prompt three times and got
78.6% / 85.7% / 92.9%, so the aggregate cannot separate the two: the spread of
a healthy prompt is 2 questions and the regression it has to catch is 1-2
questions. Raising the threshold to 80% would have failed one of the three
healthy runs for no reason (D-049).

What changes with a per-question rule is the resolution. Eleven of the
fourteen scored questions were correct in all three healthy runs, two flipped,
one was wrong every time. `percentiles-01` - the question the broken prompt
broke, with exactly the silent empty result D-023 predicted - is in the stable
eleven. So the gate asks a question the aggregate cannot: did something that
always worked stop working?

Three things this deliberately does not do:

* **It does not replace the threshold.** Both run; either can fail the gate.
  The ratio still catches a broad collapse, which a stable set defined from
  three runs would report as eleven separate failures without saying so.
* **It does not gate the volatile or the always-failing questions.** Gating
  `transfers-02`, wrong in all three runs, would make CI permanently red; and
  removing it from the benchmark would hide day 20's genuine defect. It stays
  in the suite and in the accuracy ratio, just not in the gate.
* **It does not treat an unscored question as a pass.** `unanswerable-01`
  returns `correct is None` by design (day 6), and a gate that read None as
  "fine" would be green on a run where every question infra-errored.

The honest limitation, stated here because the file cannot state it: the
stable set is inferred from n=3. A fourth healthy run that flips one of the
eleven makes CI red on an untouched PR. That is the trade this gate makes -
false green for false red - and the only number that bounds it is more runs.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from football_ai.data.db import REPO_ROOT
from football_ai.evals.sql.runner import QuestionResult, SuiteResult

STABLE_SET_PATH = REPO_ROOT / "evals" / "sql" / "stable_set.yaml"


class StableSetError(ValueError):
    """The stable set does not describe the suite it is being applied to."""


@dataclass(frozen=True)
class StableSet:
    model: str
    runs: int
    measured_on: str
    stable: tuple[str, ...]
    volatile: tuple[str, ...]
    failing: tuple[str, ...]
    unscored: tuple[str, ...]
    source_runs: tuple[str, ...] = ()

    @property
    def classified(self) -> tuple[str, ...]:
        return self.stable + self.volatile + self.failing + self.unscored


@dataclass(frozen=True)
class StableVerdict:
    """What the gate found, with the denominator it was computed over."""

    regressed: tuple[QuestionResult, ...]
    held: tuple[str, ...]
    unscored: tuple[str, ...]
    missing: tuple[str, ...]

    @property
    def checked(self) -> int:
        return len(self.regressed) + len(self.held) + len(self.unscored)

    @property
    def passed(self) -> bool:
        """No regression, and nothing in the stable set went unscored.

        An unscored stable question is not a pass: `correct is None` means
        the provider failed or the reference broke, and a gate that read that
        as "still fine" would be green on a run that measured nothing - day
        6's rule that three different things leave the denominator, each with
        a different fix.
        """
        return not self.regressed and not self.unscored and not self.missing


def parse(raw: dict[str, Any]) -> StableSet:
    def ids(key: str) -> tuple[str, ...]:
        value = raw.get(key) or []
        if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
            msg = f"{key} must be a list of question ids"
            raise StableSetError(msg)
        return tuple(value)

    stable_set = StableSet(
        model=str(raw.get("model", "")),
        runs=int(raw.get("runs", 0)),
        measured_on=str(raw.get("measured_on", "")),
        stable=ids("stable"),
        volatile=ids("volatile"),
        failing=ids("failing"),
        unscored=ids("unscored"),
        source_runs=ids("source_runs"),
    )
    if not stable_set.stable:
        msg = "the stable set is empty: a gate that checks nothing is not a gate"
        raise StableSetError(msg)
    if stable_set.runs < 2:
        # One run cannot tell a stable question from a lucky one, which is the
        # whole finding this file records.
        msg = f"a stable set needs at least 2 runs, got {stable_set.runs}"
        raise StableSetError(msg)
    duplicates = sorted(
        {qid for qid in stable_set.classified if stable_set.classified.count(qid) > 1}
    )
    if duplicates:
        msg = f"questions classified twice: {', '.join(duplicates)}"
        raise StableSetError(msg)
    return stable_set


def load(path: Path | None = None) -> StableSet:
    target = path or STABLE_SET_PATH
    return parse(yaml.safe_load(target.read_text(encoding="utf-8")))


def check(suite: SuiteResult, stable_set: StableSet) -> StableVerdict:
    """Apply the gate to one run.

    Questions the run did not attempt are reported as `missing` rather than
    ignored: a `--only` subset or a budget cut-off narrows the suite, and a
    gate that silently passed because it checked nothing is the failure mode
    D-042 keeps naming.
    """
    by_id = {result.id: result for result in suite.results}
    regressed: list[QuestionResult] = []
    held: list[str] = []
    unscored: list[str] = []
    missing: list[str] = []
    for qid in stable_set.stable:
        result = by_id.get(qid)
        if result is None:
            missing.append(qid)
        elif result.correct is True:
            held.append(qid)
        elif result.correct is None:
            unscored.append(qid)
        else:
            regressed.append(result)
    return StableVerdict(
        regressed=tuple(regressed),
        held=tuple(held),
        unscored=tuple(unscored),
        missing=tuple(missing),
    )


def applies_to(suite: SuiteResult, stable_set: StableSet) -> bool:
    """True when every gated question was actually run."""
    attempted = {result.id for result in suite.results}
    return set(stable_set.stable) <= attempted


def describe(verdict: StableVerdict, stable_set: StableSet) -> list[str]:
    """Lines for the report and for the CI log, in the project's output language."""
    lines = [
        f"Kararlı küme: {len(verdict.held)}/{len(stable_set.stable)} soru korundu "
        f"({stable_set.runs} sağlıklı koşudan türetildi, {stable_set.measured_on})",
    ]
    for result in verdict.regressed:
        lines.append(f"  GERİLEME {result.id} ({result.category}): {result.reason or 'yanlış'}")
    for qid in verdict.unscored:
        lines.append(f"  PUANLANMADI {qid}: kararlı soru puanlanamadıysa geçmiş sayılmaz")
    for qid in verdict.missing:
        lines.append(f"  KOŞULMADI {qid}: kapı bu alt kümede uygulanamaz")
    if verdict.passed:
        lines.append("  gerileme yok")
    return lines


def summarise(verdict: StableVerdict, stable_set: StableSet) -> dict[str, float]:
    """Metrics for MLflow, each next to its denominator."""
    return {
        "stable_held": float(len(verdict.held)),
        "stable_total": float(len(stable_set.stable)),
        "stable_regressed": float(len(verdict.regressed)),
        "stable_unscored": float(len(verdict.unscored)),
        "stable_missing": float(len(verdict.missing)),
    }
