"""Validate `evals/reports/players.yaml` without calling a model.

    make eval-reports-gold

Checks the file is well formed (20 subjects, unique ids, one subject per
cell, thresholds in range) and then re-reads every declaration from the
database: league, position group, and whether the player is above the minutes
threshold. It also checks the other direction - a (position group x qualified)
cell that exists in the data but has no subject means the sample has stopped
covering the population.

Free and offline-safe in the sense that matters for CI: no LLM. It does need
a loaded database, so CI runs it only where the migrations and ETL have run.
"""

from __future__ import annotations

import sys

from football_ai.console import force_utf8
from football_ai.data.db import connect, etl_dsn
from football_ai.evals.reports.goldset import GoldSetError, load, validate


def main() -> int:
    force_utf8()
    try:
        gold = load()
    except GoldSetError as exc:
        print(f"subject file unusable: {exc}")
        return 1

    print(f"subjects: {len(gold.subjects)}  season: {gold.season}")
    print(
        "thresholds: "
        f"numeric={gold.thresholds.numeric_accuracy:.0%} "
        f"mandatory={gold.thresholds.mandatory_fields:.0%} "
        f"faithfulness={gold.thresholds.faithfulness:.2f}"
    )

    conn = connect(etl_dsn(), autocommit=True)
    try:
        validation = validate(gold, conn)
    finally:
        conn.close()

    cells = sorted(
        {subject.cell for subject in gold.subjects if subject.rule == "cell_mean_minutes"}
    )
    edges = [subject.id for subject in gold.subjects if subject.rule == "edge_case"]
    print(f"cells covered: {len(cells)}  edge cases: {len(edges)} ({', '.join(edges)})")
    print(f"minutes threshold in metrics.yaml: {validation.min_minutes}")

    if not validation.ok:
        print(f"\n{len(validation.findings)} finding(s):")
        for finding in validation.findings:
            print(f"  [{finding.subject_id}] {finding.problem}")
        return 1

    print("\nno findings: every declaration still matches the database")
    for subject in gold.subjects:
        observed = validation.observed.get(subject.id, {})
        print(
            f"  {subject.id:<16} {observed.get('player', '?'):<22} "
            f"{subject.comp} {subject.position_group:<4} "
            f"{observed.get('minutes_played', '?'):>5} dk  "
            f"{observed.get('matches', '?'):>3} maç  "
            f"{'eşik üstü' if subject.qualified else 'eşik altı'}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
