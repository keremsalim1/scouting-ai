"""The reference queries, against the loaded database.

This is the half that catches a rotten reference, and the reason it is a test
rather than only a script: a migration that renames a column must turn the
benchmark red before anyone pays for a run that would blame the model.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterator

import psycopg
import pytest

from football_ai.data.db import connect, readonly_dsn
from football_ai.evals.agent.goldset import load, validate

pytestmark = pytest.mark.db


@pytest.fixture(scope="module")
def ro_conn() -> Iterator[psycopg.Connection]:
    try:
        connection = connect(readonly_dsn(), autocommit=True)
    except psycopg.OperationalError as exc:  # pragma: no cover - env dependent
        pytest.skip(f"no read-only access: {exc}")
    yield connection
    connection.close()


def test_every_reference_query_returns_exactly_one_value(ro_conn: psycopg.Connection) -> None:
    gold = load()
    result = validate(gold, ro_conn)
    assert result.ok, [(f.task_id, f.problem) for f in result.findings]

    expected = sum(len(task.success.expect) for task in gold.tasks)
    assert len(result.resolved) == expected
    assert expected > 0


def test_a_renamed_column_is_a_gold_set_finding(ro_conn: psycopg.Connection) -> None:
    gold = load()
    task = gold.tasks[0]
    broken = dataclasses.replace(
        task,
        success=dataclasses.replace(
            task.success,
            expect=(
                dataclasses.replace(
                    task.success.expect[0], sql="select no_such_column from football.player_season"
                ),
            ),
        ),
    )
    result = validate(dataclasses.replace(gold, tasks=(broken, *gold.tasks[1:])), ro_conn)
    assert not result.ok
    assert any("reference query failed" in finding.problem for finding in result.findings)
