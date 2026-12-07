"""Validate the RAG gold set before trusting any number it produces.

    make eval-rag-gold            # structural + corpus checks
    uv run python scripts/eval_rag_gold.py --no-db   # structural only (CI)

`--no-db` exists because CI applies migrations but never runs `make
ingest-kb`, so there is no corpus to resolve chunk references against. The
structural half - calibration reuse, unsatisfiable `requires_all`, duplicate
text across all three suites, shape coverage and suite sizes - needs neither a
database nor a model and is exactly the half that catches authoring mistakes.

Exits 1 on any finding. A gold set that fails this is not a gold set.
"""

from __future__ import annotations

import argparse
import sys

from football_ai.console import force_utf8
from football_ai.data.db import connect, readonly_dsn
from football_ai.evals.rag.goldset import calibration_questions, load
from football_ai.evals.rag.validate import corpus_findings, structural_findings
from football_ai.rag.config import load as load_rag_config


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--no-db",
        action="store_true",
        help="skip the chunk-reference check (no corpus available, e.g. CI)",
    )
    return parser.parse_args()


def main() -> None:
    force_utf8()
    args = _parse_args()

    gold = load()
    findings = structural_findings(
        gold,
        calibration=calibration_questions(),
        top_n=load_rag_config().top_n,
    )

    if args.no_db:
        print("corpus check skipped (--no-db)")
    else:
        conn = connect(readonly_dsn(), autocommit=True)
        try:
            findings.extend(corpus_findings(conn, gold))
        finally:
            conn.close()

    print(
        f"questions: {len(gold.questions)}  refusals: {len(gold.refusals)}  "
        f"traps: {len(gold.traps)}"
    )
    for shape, questions in sorted(gold.by_category().items()):
        print(f"  {shape:<12} {len(questions)}")

    if findings:
        print(f"\n{len(findings)} finding(s):")
        for finding in findings:
            print(f"  - {finding}")
        sys.exit(1)
    print("\nno findings")


if __name__ == "__main__":
    main()
