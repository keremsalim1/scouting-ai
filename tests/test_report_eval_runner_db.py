"""Day 17 against a real database: does the verifier actually fail?

A verifier that reports 100% is only worth something if it can report less.
So the central test here is a mutation: one number in a real report is moved
by a percent and the re-derivation has to flag exactly that cell and no
other. Without it, "1 900/1 900" is indistinguishable from a comparison that
never ran.

The rest covers the two halves' independence: the deterministic score is
produced with no model at all, a cached narrative is reused instead of paid
for, and `--regrade` with an empty cache reports the subject as unjudged
rather than scoring it.
"""

from __future__ import annotations

import json

import psycopg
import pytest

from football_ai.data.db import connect, etl_dsn
from football_ai.evals.reports.goldset import load, validate
from football_ai.evals.reports.runner import NarrativeStore, run_suite
from football_ai.evals.reports.verify import RawSource, verify_report
from football_ai.metrics import load as load_metrics
from football_ai.scouting.report import ReportNarrative, scouting_report

pytestmark = pytest.mark.db


@pytest.fixture(scope="module")
def conn():
    try:
        connection = connect(etl_dsn(), autocommit=True)
    except psycopg.OperationalError as exc:  # pragma: no cover - env dependent
        pytest.skip(f"no database: {exc}")
    yield connection
    connection.close()


@pytest.fixture(scope="module")
def gold():
    return load()


@pytest.fixture(scope="module")
def config():
    return load_metrics()


class ScriptedNarrator:
    """A narrative client that never touches the network."""

    model = "scripted/narrator"

    def __init__(self) -> None:
        self.calls = 0

    def complete(self, messages: list[dict[str, str]]) -> str:
        self.calls += 1
        if "grading" in messages[0]["content"]:
            return json.dumps(
                {
                    "claims": [{"claim": "a", "verdict": "supported", "reason": "r"}],
                    "prohibited_claims": [],
                    "percentile_direction_ok": True,
                    "sample_honest": True,
                }
            )
        return json.dumps(
            {
                "summary": "Ölçülen verilere göre dengeli bir profil.",
                "role": "Rolü verilerden okunuyor.",
                "strengths": ["Savunma müdahalelerinde grubunun üstünde."],
                "weaknesses": ["Örneklem bağlamı dikkate alınmalı."],
                "sample_comment": "Örneklem bağlamı raporda yazılı.",
            }
        )


# --------------------------------------------------------------------------
# The subject file still describes the database
# --------------------------------------------------------------------------


def test_every_declaration_in_the_subject_file_holds(conn, gold) -> None:
    validation = validate(gold, conn)
    assert validation.findings == []


def test_the_sample_covers_every_cell_that_exists(conn, gold) -> None:
    # Phrased as the absence of a coverage finding, so a new position group
    # in the data fails here rather than narrowing the benchmark silently.
    validation = validate(gold, conn)
    assert not [finding for finding in validation.findings if finding.subject_id == "*"]


# --------------------------------------------------------------------------
# The mutation test: the verifier can fail
# --------------------------------------------------------------------------


def test_a_moved_number_is_caught_and_nothing_else_is(conn, gold, config) -> None:
    subject = gold.by_id()["cell-dm-q"]
    report = scouting_report(conn, subject.player_id, subject.comp, gold.season)
    source = RawSource(conn=conn, season=gold.season, config=config)

    clean = verify_report(report, source=source, conn=conn, subject_id=subject.id)
    assert clean.failures == []
    assert clean.total > 50

    target = report.categories[0].metrics[0]
    poisoned_category = report.categories[0].model_copy(
        update={
            "metrics": [
                target.model_copy(update={"value": target.value * 1.01}),
                *report.categories[0].metrics[1:],
            ]
        }
    )
    poisoned = report.model_copy(update={"categories": [poisoned_category, *report.categories[1:]]})
    dirty = verify_report(poisoned, source=source, conn=conn, subject_id=subject.id)
    assert [cell.name for cell in dirty.failures] == [f"metric.{target.key}.value"]


def test_a_moved_minute_count_is_caught(conn, gold, config) -> None:
    subject = gold.by_id()["cell-cb-q"]
    report = scouting_report(conn, subject.player_id, subject.comp, gold.season)
    source = RawSource(conn=conn, season=gold.season, config=config)
    poisoned = report.model_copy(update={"minutes_played": report.minutes_played + 1})
    dirty = verify_report(poisoned, source=source, conn=conn, subject_id=subject.id)
    assert "sample.minutes_played" in [cell.name for cell in dirty.failures]


def test_similarity_scores_are_declared_unverified_not_passed(conn, gold, config) -> None:
    subject = gold.by_id()["cell-dm-q"]
    report = scouting_report(conn, subject.player_id, subject.comp, gold.season)
    source = RawSource(conn=conn, season=gold.season, config=config)
    result = verify_report(report, source=source, conn=conn, subject_id=subject.id)
    names = [cell.name for cell in result.unverified]
    assert "similarity.scores" in names


# --------------------------------------------------------------------------
# The two halves are independent
# --------------------------------------------------------------------------


def test_the_deterministic_half_needs_no_model(conn, gold, config) -> None:
    subjects = [gold.by_id()["cell-unk-s"], gold.by_id()["edge-no-shots"]]
    suite = run_suite(gold, subjects, conn=conn, config=config)
    assert suite.model is None
    assert all(result.verification.failures == [] for result in suite.results)
    assert all(result.mandatory_ok for result in suite.results)
    assert all(result.narrative_score is None for result in suite.results)


def test_a_cached_narrative_is_reused_rather_than_paid_for(conn, gold, config, tmp_path) -> None:
    subject = gold.by_id()["cell-fw-s"]
    client = ScriptedNarrator()
    store = NarrativeStore(root=tmp_path, model=client.model)

    first = run_suite(
        gold,
        [subject],
        conn=conn,
        config=config,
        narrative_client=client,
        judge_client=client,
        store=store,
    )
    assert first.narratives_written == 1
    assert first.results[0].narrative_score is not None
    calls_after_first = client.calls

    second = run_suite(
        gold,
        [subject],
        conn=conn,
        config=config,
        narrative_client=client,
        judge_client=client,
        store=store,
        regrade_only=True,
    )
    assert second.narratives_cached == 1
    assert second.narratives_written == 0
    # Only the judge was called again: re-grading does not rewrite prose.
    assert client.calls == calls_after_first + 1


def test_regrading_an_empty_cache_reports_rather_than_scores(conn, gold, config, tmp_path) -> None:
    subject = gold.by_id()["cell-fw-s"]
    client = ScriptedNarrator()
    store = NarrativeStore(root=tmp_path, model=client.model)
    suite = run_suite(
        gold,
        [subject],
        conn=conn,
        config=config,
        narrative_client=client,
        judge_client=client,
        store=store,
        regrade_only=True,
    )
    assert client.calls == 0
    assert suite.results[0].narrative_score is None
    assert "no cached narrative" in (suite.results[0].narrative_error or "")
    # The free half still ran.
    assert suite.results[0].verification.total > 0
    assert suite.results[0].mandatory_ok


def test_the_store_round_trips_a_narrative(tmp_path) -> None:
    store = NarrativeStore(root=tmp_path, model="gemini/some-model")
    narrative = ReportNarrative(
        summary="s", role="r", strengths=["a"], weaknesses=["b"], sample_comment=None
    )
    store.save("cell-x", narrative)
    assert store.load("cell-x") == narrative
    assert store.load("missing") is None


def test_a_cached_verdict_makes_regenerating_the_report_free(conn, gold, config, tmp_path) -> None:
    subject = gold.by_id()["cell-fw-s"]
    client = ScriptedNarrator()
    store = NarrativeStore(root=tmp_path, model=client.model)
    kwargs = {
        "conn": conn,
        "config": config,
        "narrative_client": client,
        "judge_client": client,
        "store": store,
    }

    first = run_suite(gold, [subject], **kwargs)
    assert first.verdicts_written == 1
    paid = client.calls

    # Re-rendering the report must not buy a second opinion: day 16 could
    # re-grade for free because grading was arithmetic, here it is a call.
    second = run_suite(gold, [subject], **kwargs)
    assert second.verdicts_cached == 1
    assert second.verdicts_written == 0
    assert client.calls == paid
    assert second.results[0].narrative_score is not None

    # `--regrade` is what asks for a new verdict.
    third = run_suite(gold, [subject], **kwargs, regrade_only=True)
    assert third.verdicts_written == 1
    assert client.calls == paid + 1
