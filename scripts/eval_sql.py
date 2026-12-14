"""Run the 40-question text-to-SQL benchmark against one or more models.

    make eval-sql                       # the default model
    make eval-sql-both                  # strong + weak, with a disagreement table

    uv run python scripts/eval_sql.py --category rates
    uv run python scripts/eval_sql.py --only totals-01,rates-03
    uv run python scripts/eval_sql.py --models gemini/gemini-3.8-flash,gemini/gemini-3.1-flash-lite

This needs an LLM key and a loaded database, so it is a local command. CI runs
`make eval-sql-gold`, which validates the gold set with no provider at all.

The exit code is the threshold verdict: 0 when the first model met it, 1 when
it did not or when no accuracy could be computed, 2 when the question filter
selected nothing. Day 20's eval gate reads that code, so it is wired now
rather than wrapped later.

Only the FIRST model gates. The weak model is a diagnostic: where the two
disagree is where the prompt is ambiguous (D-025).
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from football_ai.console import force_utf8
from football_ai.data.db import REPO_ROOT, connect, readonly_dsn
from football_ai.evals.sql import goldset, report, stable
from football_ai.evals.sql.runner import QuestionResult, run_suite
from football_ai.evals.sql.tracking import log_suite
from football_ai.sql_agent import guard
from football_ai.sql_agent.generate import DEFAULT_MODEL, LiteLLMClient

DEFAULT_OUT = REPO_ROOT / "reports" / "eval_sql"
LATEST_REPORT = REPO_ROOT / "reports" / "eval_sql_latest.md"
DEFAULT_THRESHOLD = 0.70
WEAK_MODEL = "gemini/gemini-3.1-flash-lite"


def _verdict(result: QuestionResult) -> str:
    if result.infra_error:
        return "INFRA"
    if result.reference_failed:
        return "GOLD?"
    if result.correct is None:
        return "ran" if result.executes else "FAIL"
    if not result.correct:
        return "WRONG"
    if not (result.required_columns and result.no_forbidden):
        return "ok*"
    return "ok"


def _progress(result: QuestionResult) -> None:
    """One line per question: a 40-question run takes minutes."""
    print(f"  {result.id:<16} {_verdict(result):<6} {result.seconds:5.1f}s  {result.reason[:70]}")
    sys.stdout.flush()


def _select(gold: goldset.GoldSet, args: argparse.Namespace) -> tuple[goldset.Question, ...] | None:
    """The questions to run, or None after printing why there are none.

    A filter that silently matched nothing would be reported as 0% accuracy,
    which reads as a model failure.
    """
    if args.smoke:
        if args.category or args.only:
            print("--smoke picks the questions itself; drop --category/--only")
            return None
        # One question per category: enough to notice a prompt change broke a
        # whole category, small enough to run inside one day of free-tier
        # quota (20 requests), which the full suite is not.
        return tuple(items[0] for items in gold.by_category().values())
    if args.only:
        ids = tuple(part.strip() for part in args.only.split(",") if part.strip())
        try:
            return gold.select(ids=ids)
        except KeyError as exc:
            print(f"no such question id: {exc}")
            return None
    if args.category:
        if args.category not in goldset.CATEGORIES:
            print(f"unknown category {args.category!r}; known: {', '.join(goldset.CATEGORIES)}")
            return None
        selected = gold.select(category=args.category)
        if not selected:
            print(f"no questions in category {args.category!r}")
            return None
        return selected
    return gold.select()


def _write_report(out_dir: Path, name: str, suites: list, threshold: float) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / f"{name}.json"
    md_path = out_dir / f"{name}.md"
    # Trailing newline so the end-of-file-fixer hook does not rewrite every
    # report the moment it is committed.
    json_path.write_text(report.to_json(suites) + "\n", encoding="utf-8")
    md_path.write_text(report.to_markdown(suites, threshold=threshold), encoding="utf-8")
    LATEST_REPORT.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(md_path, LATEST_REPORT)
    print(f"\n{json_path}\n{md_path}")
    return json_path


def _stable_gate(suite, *, require: bool) -> int | None:
    """Day 21's per-question gate. Returns an exit code, or None when it did
    not apply to this run.

    Runs *before* the threshold and can only fail: the two are independent
    checks on the same run, and a stable-set regression is the finer signal
    (D-049). A run that does not include every gated question reports that
    rather than passing - `--only` narrows the suite, and a gate that passed
    because it checked nothing is the failure D-042 keeps naming.
    """
    try:
        stable_set = stable.load()
    except (OSError, stable.StableSetError) as exc:
        print(f"kararlı küme okunamadı: {exc}")
        return 1 if require else None
    verdict = stable.check(suite, stable_set)
    if verdict.missing and not require:
        # Not every invocation is the gate: a single-category run legitimately
        # leaves most of the stable set out, and saying so once is enough.
        print(f"kararlı küme uygulanmadı: {len(verdict.missing)} soru bu koşuda yok")
        return None
    for line in stable.describe(verdict, stable_set):
        print(line)
    if verdict.passed:
        return 0
    return 1 if require else None


def _stable_metrics(suite) -> dict[str, float] | None:
    """Stable-set numbers for MLflow, or None when the gate did not apply."""
    try:
        stable_set = stable.load()
    except (OSError, stable.StableSetError):
        return None
    if not stable.applies_to(suite, stable_set):
        return None
    return stable.summarise(stable.check(suite, stable_set), stable_set)


def _verdict_code(suite, threshold: float, *, require_stable: bool = False) -> int:
    # Quota exhaustion specifically - the provider's daily allowance ran out
    # mid-run - is not a prompt regression. Day 20's CI gate reads this exit
    # code to decide whether a PR is broken, and a key that is merely out of
    # requests for the day must report as inconclusive (0), not block the
    # merge. This is narrower than "nothing could be scored" on purpose:
    # every question independently infra-erroring (each a real exception, not
    # one shared cause) still returns 1 below, same as before day 20 - "no
    # number, so no pass" is the safer default when there is no single known
    # cause to excuse.
    if suite.quota_exhausted:
        print("sağlayıcı kotası tükendi: eşik değerlendirilmedi (altyapı, regresyon değil)")
        return 0
    stable_code = _stable_gate(suite, require=require_stable)
    scores = report.score(suite.results)
    if scores.accuracy is None:
        print("doğruluk hesaplanamadı: puanlanabilir soru yok")
        return 1
    print(
        f"doğruluk %{scores.accuracy * 100:.1f} "
        f"({scores.correct}/{scores.scored}), eşik %{threshold * 100:.0f}"
    )
    if scores.accuracy < threshold:
        return 1
    # Either check can fail the gate. The threshold still runs because a
    # stable set derived from three runs would report a broad collapse as
    # eleven separate regressions without ever naming it as one.
    return stable_code or 0


def _merge_runs(args: argparse.Namespace) -> int:
    """Stitch earlier partial runs into one report, with no provider call.

    This exists because the free tier allows 20 requests a day while the gold
    set has 40 questions: the suite is run in batches with `--category` or
    `--only` and the batches are only useful if they combine into a single
    accuracy number.
    """
    source = Path(args.merge)
    files = sorted(source.glob("*.json")) if source.is_dir() else []
    files = [f for f in files if not f.name.endswith("-merged.json")]
    if not files:
        print(f"no run files to merge in {source}")
        return 2

    loaded = [s for f in files for s in report.from_json(f.read_text(encoding="utf-8"))]
    wanted = args.model or args.models
    if wanted:
        loaded = [s for s in loaded if s.model == wanted]
    models = sorted({s.model for s in loaded})
    if not loaded:
        print(f"no runs for model {wanted!r} in {source}")
        return 2
    if len(models) > 1:
        print(f"several models present; pass --model to pick one: {', '.join(models)}")
        return 2

    merged = report.merge(loaded)
    print(
        f"{len(files)} dosyadan {len(merged.results)} soru birleştirildi "
        f"({merged.model}, {len(loaded)} koşu)"
    )
    _write_report(Path(args.out), f"{merged.run_id}-merged", [merged], args.threshold)
    return _verdict_code(merged, args.threshold, require_stable=args.require_stable)


def main(argv: list[str] | None = None) -> int:
    force_utf8()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", help=f"one model (default {DEFAULT_MODEL})")
    parser.add_argument("--models", help="comma-separated; the first one gates the exit code")
    parser.add_argument("--category", help=f"one of: {', '.join(goldset.CATEGORIES)}")
    parser.add_argument("--only", help="comma-separated question ids")
    parser.add_argument(
        "--smoke",
        action="store_true",
        help="one question per category: a quick regression check inside one day's quota",
    )
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="report directory")
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    parser.add_argument("--max-rows", type=int, default=guard.DEFAULT_LIMIT)
    # Benchmark runs default to ONE retry, not the three ask.py uses. Day 6
    # batch 1 lost its whole 20-request daily allowance this way: five
    # questions that never answered cost three requests each at a 120s
    # timeout. An unanswered question leaves the denominator regardless, so
    # spending the allowance trying to rescue it buys nothing.
    parser.add_argument("--retries", type=int, default=1, help="provider retries per call")
    parser.add_argument(
        "--require-stable",
        action="store_true",
        help="fail when a question that passed in every healthy run regresses (day 21)",
    )
    parser.add_argument(
        "--no-mlflow",
        action="store_true",
        help="skip MLflow logging (CI has no mlflow; the gate passes this)",
    )
    parser.add_argument(
        "--run-label",
        default="",
        help="tag for the MLflow run, e.g. the variance series this run belongs to",
    )
    parser.add_argument(
        "--budget",
        type=int,
        metavar="N",
        help="stop after N questions, to keep some of the daily allowance in reserve",
    )
    parser.add_argument(
        "--merge",
        metavar="DIR",
        help="stitch earlier runs in DIR into one report; makes no provider call",
    )
    args = parser.parse_args(argv)

    if args.merge:
        return _merge_runs(args)

    if args.models:
        models = [part.strip() for part in args.models.split(",") if part.strip()]
    else:
        models = [args.model or DEFAULT_MODEL]

    gold = goldset.load()
    questions = _select(gold, args)
    if questions is None:
        return 2

    print(f"{len(questions)} soru, {len(models)} model: {', '.join(models)}")

    # One connection and one reference cache for the whole run: the reference
    # queries are the same for every model and the season is frozen data, so
    # running them once per model would double the database work for nothing.
    reference_cache: dict = {}
    suites = []
    conn = connect(readonly_dsn())
    try:
        for model in models:
            print(f"\n{model}")
            client = LiteLLMClient(model=model, max_retries=args.retries)
            suites.append(
                run_suite(
                    questions,
                    conn=conn,
                    client=client,
                    model=model,
                    on_result=_progress,
                    max_rows=args.max_rows,
                    reference_cache=reference_cache,
                    max_questions=args.budget,
                )
            )
    finally:
        conn.close()

    _write_report(Path(args.out), suites[0].run_id, suites, args.threshold)
    stable_metrics = _stable_metrics(suites[0])
    if not args.no_mlflow:
        for suite in suites:
            # One run per model, named so a variance series stays groupable:
            # day 20 left the gate's threshold open pending several runs of
            # the same healthy configuration, and runs that cannot be grouped
            # afterwards cannot produce a distribution.
            log_suite(
                suite,
                run_name=f"{suite.model_slug}-{len(suite.results)}q"
                + (f"-{args.run_label}" if args.run_label else ""),
                extra_params={
                    "label": args.run_label or "ad-hoc",
                    "category": args.category or "all",
                    "threshold": args.threshold,
                    "require_stable": args.require_stable,
                },
                extra_metrics=stable_metrics if suite is suites[0] else None,
            )
    return _verdict_code(suites[0], args.threshold, require_stable=args.require_stable)


if __name__ == "__main__":
    raise SystemExit(main())
