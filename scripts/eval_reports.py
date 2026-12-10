"""Day 17's acceptance run: 20 reports, three criteria, two of them free.

    make eval-reports                        # arithmetic + mandatory fields, $0
    make eval-reports ARGS="--narrative"     # also writes prose and judges it
    make eval-reports ARGS="--narrative --regrade"   # judge cached prose, $0
    make eval-reports ARGS="--narrative --force"     # rewrite prose (pays again)
    make eval-reports ARGS="--only cell-dm-q,edge-high-xg"

Writes reports/report_eval.md, and one narrative per subject under
reports/report_eval/runs/<model>/. Default is without narratives: numeric
accuracy and mandatory fields are the two criteria that hold on every commit
and they need no provider key (day 14's reason for defaulting prose off).

The subject file is validated before anything is built. A subject whose
minutes or position group moved would otherwise be scored against the wrong
expectations and reported as a broken report (day 6).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from football_ai.console import force_utf8
from football_ai.data.db import REPO_ROOT, connect, etl_dsn
from football_ai.evals.reports.goldset import GoldSetError, Subject, load, validate
from football_ai.evals.reports.report import gate, scores, to_markdown
from football_ai.evals.reports.runner import RUNS_ROOT, NarrativeStore, run_suite
from football_ai.evals.reports.tracking import log_suite
from football_ai.metrics import load as load_metrics
from football_ai.scouting.narrative import LiteLLMNarrativeClient

REPORT_PATH = REPO_ROOT / "reports" / "report_eval.md"


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", default=None, help="comma-separated subject ids")
    parser.add_argument(
        "--narrative",
        action="store_true",
        help="write and judge the prose half (needs an LLM key)",
    )
    parser.add_argument(
        "--regrade",
        action="store_true",
        help="judge cached narratives only; never writes new prose",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="ignore cached narratives and pay for them again",
    )
    parser.add_argument("--model", default=None, help="narrative model (default: REPORT_MODEL)")
    parser.add_argument(
        "--judge-model",
        default=None,
        help="judge model; defaults to the narrative model",
    )
    parser.add_argument("--no-mlflow", action="store_true")
    parser.add_argument("--report", default=str(REPORT_PATH))
    return parser.parse_args()


def select(subjects: tuple[Subject, ...], args: argparse.Namespace) -> list[Subject]:
    if not args.only:
        return list(subjects)
    wanted = [part.strip() for part in args.only.split(",") if part.strip()]
    by_id = {subject.id: subject for subject in subjects}
    unknown = [name for name in wanted if name not in by_id]
    if unknown:
        raise SystemExit(f"unknown subject id(s) {unknown}; available: {list(by_id)}")
    return [by_id[name] for name in wanted]


def main() -> int:
    force_utf8()
    args = _parse_args()

    try:
        gold = load()
    except GoldSetError as exc:
        print(f"subject file unusable: {exc}")
        return 1

    config = load_metrics()
    conn = connect(etl_dsn(), autocommit=True)
    try:
        validation = validate(gold, conn)
        if not validation.ok:
            print(f"subject file has {len(validation.findings)} finding(s); not running:")
            for finding in validation.findings:
                print(f"  [{finding.subject_id}] {finding.problem}")
            return 1

        selected = select(gold.subjects, args)
        narrative_client = None
        judge_client = None
        store = None
        if args.narrative:
            narrative_client = LiteLLMNarrativeClient(model=args.model)
            # The judge is a separate client even when it is the same model:
            # a verdict is a decision, not prose, so it decodes greedily
            # while the narrative keeps day 14's 0.3.
            judge_client = LiteLLMNarrativeClient(
                model=args.judge_model or narrative_client.model, temperature=0.0
            )
            store = NarrativeStore(root=RUNS_ROOT, model=narrative_client.model)
            print(f"narrative model: {narrative_client.model}  judge: {judge_client.model}")
        else:
            print("narratives off: arithmetic and mandatory fields only (no model call)")
        print(
            f"subjects: {len(selected)}  season: {gold.season}  min_minutes: {config.min_minutes}"
        )
        print()

        suite = run_suite(
            gold,
            selected,
            conn=conn,
            config=config,
            narrative_client=narrative_client,
            judge_client=judge_client,
            store=store,
            force=args.force,
            regrade_only=args.regrade,
            on_event=lambda message: print(message, flush=True),
        )
    finally:
        conn.close()

    if not suite.results:
        print("\nno subject was scored")
        return 1

    markdown = to_markdown(suite, gold)
    destination = Path(args.report)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(markdown, encoding="utf-8")

    run_id = None
    if not args.no_mlflow:
        run_id = log_suite(suite, gold, config, run_name=f"day17-{suite.model or 'no-narrative'}")

    measured = scores(suite)
    passed, reasons = gate(suite)
    print(f"\nreport -> {destination}")
    if run_id:
        print(f"mlflow run: {run_id}")
    print(f"sayısal doğruluk:  {measured.numeric}  (eşik {suite.thresholds_numeric:.0%})")
    print(f"zorunlu alanlar:   {measured.mandatory}  (eşik {suite.thresholds_mandatory:.0%})")
    print(f"faithfulness:      {measured.faithfulness}  (eşik {suite.thresholds_faithfulness:.2f})")
    print(f"doğrulanmayan hücre: {measured.unverified_cells} (paydaya girmez)")
    for reason in reasons:
        print(f"  - {reason}")
    if suite.stopped:
        print(f"stopped early: {suite.stopped}")
        return 2
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
