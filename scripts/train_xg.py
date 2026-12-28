"""Train and measure our own xG model against OpenPlay's.

    make train-xg                  # train, measure, report, plot. No database.
    make train-xg ARGS=--write     # also store per-shot predictions

Training reads parquet only, so the acceptance run is reproducible without
Docker. `--write` is the single path that opens a connection, and it declares
its outcome (`written` / `skipped` / `failed`) in the report rather than
raising: by the time it runs the numbers already exist and are worth keeping.

No model calls anywhere. The whole day costs $0.
"""

from __future__ import annotations

import argparse
import sys
import time

from football_ai.console import force_utf8
from football_ai.data.db import REPO_ROOT, load_env
from football_ai.ml.xg.pipeline import load_run, run_pipeline, save_run
from football_ai.ml.xg.plots import calibration_plot
from football_ai.ml.xg.report import render_markdown
from football_ai.ml.xg.tracking import log_run

REPORT_PATH = REPO_ROOT / "reports" / "xg_model.md"
PLOT_DIR = REPO_ROOT / "reports" / "xg_model"
PLOT_PATH = PLOT_DIR / "calibration.png"
# The run is cached because rendering is cheap and training is not: the real
# run takes ~9 minutes (measured 538 s), almost all of it in the 16 LightGBM
# fits the grid implies. Day 16 and 17
# split running from scoring for the same reason.
RUN_PATH = PLOT_DIR / "run.json"


def _parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write",
        action="store_true",
        help="store per-shot predictions in football.shot_xg (needs the database)",
    )
    parser.add_argument("--no-plots", action="store_true", help="skip the calibration curve")
    parser.add_argument(
        "--rerender",
        action="store_true",
        help="re-render the report from the cached run instead of training again",
    )
    parser.add_argument(
        "--resamples",
        type=int,
        default=1000,
        help="bootstrap resamples per interval (default 1000)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    force_utf8()
    load_env()  # OPENPLAY_DATA_DIR
    args = _parse(argv)

    started = time.perf_counter()
    if args.rerender:
        if not RUN_PATH.exists():
            print(f"No cached run at {RUN_PATH}; run `make train-xg` first.")
            return 1
        print(f"Re-rendering from {RUN_PATH.relative_to(REPO_ROOT).as_posix()}")
        run = load_run(RUN_PATH)
    else:
        print("Loading shots and splitting by season...")
        run = run_pipeline(write=args.write, n_resamples=args.resamples)
        save_run(run, RUN_PATH)

    print(
        f"Population {run.exclusions.kept:,} shots | "
        f"train {run.split_sizes['train']:,} | test {run.split_sizes['test']:,}"
    )
    print(
        f"Scored on {run.comparable.n_scored:,} rows "
        f"({run.comparable.n_dropped_null_xg} dropped: OpenPlay has no xg)"
    )
    print()
    header = f"{'model':<28}{'log loss':>10}{'Brier':>10}{'ECE':>9}{'bins':>6}"
    print(header)
    print("-" * len(header))
    for score in run.scores:
        print(
            f"{score.name:<28}{score.log_loss:>10.4f}{score.brier:>10.5f}"
            f"{score.ece:>9.4f}{score.calibration.n_bins_effective:>6}"
        )
    print()

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(render_markdown(run), encoding="utf-8")
    print(f"Report: {REPORT_PATH.relative_to(REPO_ROOT).as_posix()}")

    if not args.no_plots:
        calibration_plot(run.scores, PLOT_PATH)
        print(f"Curve:  {PLOT_PATH.relative_to(REPO_ROOT).as_posix()}")

    mlflow_run = log_run(run)
    print(f"MLflow: {mlflow_run or 'not installed, skipped'}")
    print(f"Predictions: {run.write.status} ({run.write.rows} rows)")
    if run.write.detail:
        print(f"  detail: {run.write.detail}")
    print(f"Elapsed: {time.perf_counter() - started:.1f} s | cost $0")
    return 0


if __name__ == "__main__":
    sys.exit(main())
