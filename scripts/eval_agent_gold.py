"""Validate the agent task file. No model call, so it is free and CI-safe.

    make eval-agent-gold

Two halves. The structural half (tool names, ids, categories, criteria) needs
nothing but the file and runs anywhere. The reference half runs every expected
fact's query and needs a loaded database; without one it is skipped and the
output says so, because a validator that quietly checks less than it claims is
worse than one that refuses.

Day 6's version of this script found five errors in its own gold set on the
first run. That is the expected outcome, not a sign something went wrong.
"""

from __future__ import annotations

import argparse
import sys

from football_ai.console import force_utf8
from football_ai.data.db import connect, readonly_dsn
from football_ai.evals.agent.goldset import GoldSetError, load, validate


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--no-db",
        action="store_true",
        help="skip the reference queries (what CI does: migrations only, no data)",
    )
    return parser.parse_args()


def main() -> int:
    force_utf8()
    args = _parse_args()

    try:
        gold = load()
    except GoldSetError as exc:
        print(f"task file unusable: {exc}")
        return 1

    conn = None
    if not args.no_db:
        try:
            conn = connect(readonly_dsn(), autocommit=True)
        except Exception as exc:  # any connection failure degrades the same way
            print(f"no database ({exc.__class__.__name__}: {exc}); reference queries skipped")

    try:
        result = validate(gold, conn)
    finally:
        if conn is not None:
            conn.close()

    print(f"tasks: {result.task_count}")
    print(
        "categories: "
        + ", ".join(f"{name}={count}" for name, count in sorted(result.category_counts.items()))
    )
    # Coverage is reported, not enforced - the same posture day 6 takes with
    # relation and metric coverage. A tool no task expects is a tool whose
    # routing nothing measures, and that is worth seeing even when it is a
    # deliberate choice.
    print(
        "tool coverage (tasks expecting each tool): "
        + ", ".join(f"{name}={count}" for name, count in sorted(result.tool_coverage.items()))
    )
    uncovered = [name for name, count in result.tool_coverage.items() if count == 0]
    if uncovered:
        print(f"  note: no task expects {uncovered}")
    print(f"reference values resolved: {len(result.resolved)}")

    if result.ok:
        print("gold set: no findings")
        return 0

    print(f"\ngold set: {len(result.findings)} finding(s)")
    for finding in result.findings:
        print(f"  [{finding.task_id}] {finding.problem}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
