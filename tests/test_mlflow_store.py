"""The MLflow tracking URI has one home, at the package root.

It lived in `evals/rag/tracking.py` because day 11 was the first day to use
MLflow, and days 16 and 17 imported it sideways from there. Day 18 needs it
from `football_ai.ml`, which is production code -- importing it from `evals/`
would make the eval package a runtime dependency of model training, so a
deploy image or a CI job that excluded `evals/` would break training for an
unrelated-looking reason.

This is the move the project already made three times: `naming.py`,
`numbers.py` and `pricing.py` were each promoted to the package root the moment
a second subsystem needed them. No backwards-compatibility alias is left
behind -- a second import path is a diverging copy.
"""

from __future__ import annotations

import re
from pathlib import Path

import football_ai
from football_ai.evals.agent import tracking as agent_tracking
from football_ai.evals.rag import tracking as rag_tracking
from football_ai.evals.reports import tracking as report_tracking
from football_ai.mlflow_store import TRACKING_DB, TRACKING_URI


def test_tracking_uri_is_a_local_sqlite_file() -> None:
    # Not ./mlruns: MLflow 3.18 raises on the filesystem backend unless
    # MLFLOW_ALLOW_FILE_STORE is set.
    assert TRACKING_URI.startswith("sqlite:///")
    assert TRACKING_DB.name == "mlflow.db"


def test_every_eval_module_reads_the_same_object() -> None:
    for module in (rag_tracking, agent_tracking, report_tracking):
        assert module.TRACKING_URI is TRACKING_URI


def test_each_suite_keeps_its_own_experiment_name() -> None:
    # Promoting the shared constant must not merge the experiments.
    names = {
        rag_tracking.EXPERIMENT,
        agent_tracking.EXPERIMENT,
        report_tracking.EXPERIMENT,
    }
    assert len(names) == 3


def test_exactly_one_module_defines_the_uri() -> None:
    # A second definition is a diverging copy; the day-13 naming.py lesson.
    # Structural rather than a string search of one file: the point is that no
    # future subsystem quietly grows its own copy.
    package = Path(football_ai.__file__).parent
    definers = [
        path.relative_to(package).as_posix()
        for path in package.rglob("*.py")
        if re.search(r"^TRACKING_URI\s*=", path.read_text(encoding="utf-8"), re.MULTILINE)
    ]
    assert definers == ["mlflow_store.py"]
