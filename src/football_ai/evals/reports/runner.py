"""Build the 20 reports, score them, and keep the paid half on disk.

Two halves with very different prices. The evidence report and both
deterministic checks cost nothing and are recomputed every run, because a
cached arithmetic check is a check that stops noticing. The narrative costs a
model call per subject, so each one is written to
`reports/report_eval/runs/<model>/<subject>.json` - day 16's separation of
running from grading, for the reason day 16 measured: its own first grading
was 28/30 and three of the four failures were the judge's, fixed for $0.

**The verdict is cached beside the prose, which day 16 did not have to do.**
There, grading was free arithmetic over a stored run, so it could be redone
on every invocation. Here the judge is itself a model call, so re-rendering
the report would pay for a second opinion nobody asked for - and it did:
running the free half after the full run overwrote a complete report with one
that said "faithfulness unmeasured". `--regrade` is what asks for a new
verdict; without it a cached one is reused.

Narratives off is the default and the common mode: numeric accuracy and
mandatory fields are the two criteria that must hold on every commit, and
they need no key at all. A report standard that cannot be verified without a
provider is not a standard (day 14's reason for defaulting narratives off).
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import psycopg

from football_ai.data.db import REPO_ROOT
from football_ai.evals.reports.goldset import GoldSet, Subject
from football_ai.evals.reports.judge import (
    JudgeUnavailable,
    JudgeVerdict,
    NarrativeScore,
    judge_narrative,
)
from football_ai.evals.reports.mandatory import Check, check_report
from football_ai.evals.reports.verify import RawSource, ReportVerification, verify_report
from football_ai.metrics import MetricsConfig
from football_ai.scouting.narrative import (
    NarrativeClient,
    NarrativeUnavailable,
    write_narrative,
)
from football_ai.scouting.render import render_markdown
from football_ai.scouting.report import (
    ReportNarrative,
    ScoutingReport,
    attach_narrative,
    scouting_report,
    unsupported_numbers,
)
from football_ai.sql_agent.generate import QuotaExhausted

RUNS_ROOT = REPO_ROOT / "reports" / "report_eval" / "runs"


def model_slug(model: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-._" else "-" for ch in model)


@dataclass
class NarrativeStore:
    """Where the paid half lives: one narrative per subject, as JSON."""

    root: Path
    model: str

    @property
    def directory(self) -> Path:
        return self.root / model_slug(self.model)

    def path(self, subject_id: str) -> Path:
        return self.directory / f"{subject_id}.json"

    def load(self, subject_id: str) -> ReportNarrative | None:
        path = self.path(subject_id)
        if not path.exists():
            return None
        return ReportNarrative.model_validate_json(path.read_text(encoding="utf-8"))

    def save(self, subject_id: str, narrative: ReportNarrative) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path(subject_id).write_text(narrative.model_dump_json(indent=2), encoding="utf-8")

    # The verdict is cached beside the prose because grading here is itself a
    # model call, unlike day 16 where it was free arithmetic over a stored
    # run. Without this, regenerating the report after a `$0` deterministic
    # run costs another judging pass - which is how the first full report got
    # overwritten by one that said "faithfulness unmeasured".
    def verdict_path(self, subject_id: str) -> Path:
        return self.directory / f"{subject_id}.judge.json"

    def load_verdict(self, subject_id: str) -> JudgeVerdict | None:
        path = self.verdict_path(subject_id)
        if not path.exists():
            return None
        return JudgeVerdict.model_validate_json(path.read_text(encoding="utf-8"))

    def save_verdict(self, subject_id: str, verdict: JudgeVerdict) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        self.verdict_path(subject_id).write_text(
            verdict.model_dump_json(indent=2), encoding="utf-8"
        )


@dataclass
class SubjectResult:
    """One subject: the report, both deterministic checks, and maybe the prose."""

    subject: Subject
    report: ScoutingReport
    verification: ReportVerification
    checks: list[Check]
    elapsed_s: float
    narrative_cached: bool = False
    narrative_score: NarrativeScore | None = None
    narrative_error: str | None = None

    @property
    def mandatory_ok(self) -> bool:
        return all(check.ok for check in self.checks)

    @property
    def mandatory_failures(self) -> list[Check]:
        return [check for check in self.checks if not check.ok]


@dataclass
class SuiteResult:
    model: str | None
    season: str
    thresholds_numeric: float
    thresholds_mandatory: float
    thresholds_faithfulness: float
    total_subjects: int
    results: list[SubjectResult] = field(default_factory=list)
    narratives_cached: int = 0
    narratives_written: int = 0
    verdicts_cached: int = 0
    verdicts_written: int = 0
    stopped: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    dropped_parameters: list[str] = field(default_factory=list)
    generated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    wall_clock_s: float = 0.0
    raw_queries: int = 0

    @property
    def attempted(self) -> int:
        return len(self.results)


ClientFactory = Callable[[], NarrativeClient]


def _write_or_reuse(
    report: ScoutingReport,
    subject: Subject,
    *,
    store: NarrativeStore,
    client: NarrativeClient,
    force: bool,
    regrade_only: bool,
) -> tuple[ScoutingReport | None, bool]:
    """Attach a narrative from cache, or pay for one. `None` means skip."""
    cached = None if force else store.load(subject.id)
    if cached is not None:
        return attach_narrative(report, cached), True
    if regrade_only:
        return None, False
    with_prose = write_narrative(report, client=client)
    if with_prose.narrative is None:  # pragma: no cover - write_narrative raises instead
        return None, False
    store.save(subject.id, with_prose.narrative)
    return with_prose, False


def run_suite(
    gold: GoldSet,
    subjects: Iterable[Subject],
    *,
    conn: psycopg.Connection,
    config: MetricsConfig,
    narrative_client: NarrativeClient | None = None,
    judge_client: NarrativeClient | None = None,
    store: NarrativeStore | None = None,
    force: bool = False,
    regrade_only: bool = False,
    on_event: Callable[[str], None] = lambda _message: None,
) -> SuiteResult:
    """Build and score every subject.

    The narrative half runs only when a client is given, and a failure in it
    never costs the deterministic half: a provider outage must not be able to
    report the arithmetic as broken.
    """
    selected = list(subjects)
    suite = SuiteResult(
        model=getattr(narrative_client, "model", None),
        season=gold.season,
        thresholds_numeric=gold.thresholds.numeric_accuracy,
        thresholds_mandatory=gold.thresholds.mandatory_fields,
        thresholds_faithfulness=gold.thresholds.faithfulness,
        total_subjects=len(selected),
    )
    source = RawSource(conn=conn, season=gold.season, config=config)
    started = time.perf_counter()

    for index, subject in enumerate(selected, start=1):
        on_event(f"[{index}/{len(selected)}] {subject.id} (player {subject.player_id})")
        subject_started = time.perf_counter()
        report = scouting_report(conn, subject.player_id, subject.comp, gold.season)

        narrative_score: NarrativeScore | None = None
        narrative_error: str | None = None
        cached = False
        if narrative_client is not None and store is not None:
            try:
                with_prose, cached = _write_or_reuse(
                    report,
                    subject,
                    store=store,
                    client=narrative_client,
                    force=force,
                    regrade_only=regrade_only,
                )
                if with_prose is not None:
                    report = with_prose
                    suite.narratives_cached += 1 if cached else 0
                    suite.narratives_written += 0 if cached else 1
                    stored = None if (force or regrade_only) else store.load_verdict(subject.id)
                    if stored is not None:
                        narrative_score = NarrativeScore(
                            subject_id=subject.id,
                            verdict=stored,
                            unsupported_numbers=unsupported_numbers(report),
                        )
                        suite.verdicts_cached += 1
                    else:
                        narrative_score = judge_narrative(
                            report, client=judge_client or narrative_client, subject_id=subject.id
                        )
                        store.save_verdict(subject.id, narrative_score.verdict)
                        suite.verdicts_written += 1
                else:
                    narrative_error = "no cached narrative and --regrade was given"
            except QuotaExhausted as exc:
                suite.stopped = f"daily quota exhausted at `{subject.id}`: {exc}"
                on_event(f"  quota exhausted - stopping, cached narratives are kept ({exc})")
                narrative_error = str(exc)
            except (NarrativeUnavailable, JudgeUnavailable) as exc:
                narrative_error = str(exc)
                on_event(f"  narrative/judge unusable: {exc}")

        # Always after the narrative, so the numeric audit of the prose is
        # part of what gets verified rather than a separate pass.
        verification = verify_report(report, source=source, conn=conn, subject_id=subject.id)
        checks = check_report(report, render_markdown(report))
        result = SubjectResult(
            subject=subject,
            report=report,
            verification=verification,
            checks=checks,
            elapsed_s=time.perf_counter() - subject_started,
            narrative_cached=cached,
            narrative_score=narrative_score,
            narrative_error=narrative_error,
        )
        suite.results.append(result)

        cells = f"{verification.correct}/{verification.total} hücre"
        fields = "ok" if result.mandatory_ok else f"{len(result.mandatory_failures)} EKSİK"
        faith = (
            f" faithfulness={narrative_score.faithfulness:.2f}"
            if narrative_score is not None and narrative_score.faithfulness is not None
            else ""
        )
        on_event(f"  -> {cells}  zorunlu alanlar: {fields}{faith}  {result.elapsed_s:.2f}s")
        for cell in verification.failures:
            on_event(f"     - {cell}")
        for check in result.mandatory_failures:
            on_event(f"     - eksik alan {check.name}: {check.detail}")
        if narrative_score is not None:
            for claim in narrative_score.verdict.contradicted + narrative_score.verdict.unsupported:
                on_event(f"     - [{claim.verdict}] {claim.claim} ({claim.reason})")
            if narrative_score.unsupported_numbers:
                on_event(f"     - dayanaksız sayı: {narrative_score.unsupported_numbers}")
        if suite.stopped:
            break

    suite.wall_clock_s = time.perf_counter() - started
    suite.raw_queries = source.queries
    for client in {id(c): c for c in (narrative_client, judge_client) if c is not None}.values():
        suite.prompt_tokens += int(getattr(client, "prompt_tokens", 0) or 0)
        suite.completion_tokens += int(getattr(client, "completion_tokens", 0) or 0)
        suite.dropped_parameters += list(getattr(client, "dropped_parameters", []))
    return suite
