"""The Streamlit page, executed headlessly with Streamlit's own AppTest.

Without this the page is the one piece of day 12 that nothing runs: the unit
tests cover its two table builders and the API below it, but a typo in a
widget call or a renamed response field would only surface in a browser. The
API is stubbed at the `ui.client` boundary, so these tests fail for UI
reasons only.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from streamlit.testing.v1 import AppTest

from football_ai.ui import client as ui_client
from football_ai.ui.app import password_ok

# Absolute: AppTest resolves relative paths against the *calling* file, so
# "src/..." would be looked up under tests/.
APP = str(Path(__file__).resolve().parents[1] / "src" / "football_ai" / "ui" / "app.py")

_PLAYER = {
    "player_id": 1,
    "player": "Test Player",
    "teams": "Test FC",
    "comp": "eng",
    "season": "2526",
    "position_group": "CM",
    "minutes_played": 1800,
    "matches": 20,
    "qualified": True,
}

_METRIC = {
    "key": "passes_per90",
    "label": "Pas / 90",
    "value": 54.2,
    "unit": "per 90",
    "higher_is_better": True,
    "percentile": 81.0,
    "comparison_scope": "league_position",
    "comparison_comp": "eng",
    "comparison_group_size": 47,
    "possession_adjusted_value": None,
}


def _profile_payload(**overrides: Any) -> dict[str, Any]:
    payload = {
        **_PLAYER,
        "position_group_broad": "MID",
        "position_source": "starts",
        "position_share": 0.9,
        "min_minutes_threshold": 900,
        "sample_warning": None,
        "avg_opponent_possession_pct": 50.0,
        "possession_adjustment_note": None,
        "radar_categories": ["passing", "progression", "creation"],
        "categories": [
            {"category": name, "score": 70.0, "metrics": [dict(_METRIC, key=f"m_{name}")]}
            for name in ("passing", "progression", "creation")
        ],
        "data_attribution": "openplay (Noah Bair)",
        "generated_at": datetime.now(UTC).isoformat(),
    }
    payload.pop("qualified")
    return {**payload, **overrides}


def _similarity_payload() -> dict[str, Any]:
    return {
        "query_player_id": 1,
        "query_player": "Test Player",
        "comp": "eng",
        "season": "2526",
        "position_group": "CM",
        "weighting": "role",
        "comparison_pool_size": 163,
        "min_minutes_threshold": 900,
        "imputed_dimensions": 0,
        "metric_keys": ["passes_per90"],
        "results": [
            {
                "player_id": 2,
                "player": "Neighbour",
                "teams": "Other FC",
                "comp": "esp",
                "season": "2526",
                "position_group": "CM",
                "minutes_played": 2000,
                "matches": 25,
                "similarity": 0.71,
                "imputed_dimensions": 0,
            }
        ],
        "similarity_note": "Benzerlik oyun profilinin benzerliğidir, oyuncu kalitesi değildir.",
        "data_attribution": "openplay (Noah Bair)",
        "generated_at": datetime.now(UTC).isoformat(),
    }


def _xg_payload(**overrides: object) -> dict:
    """A day 15 analysis as JSON, shaped exactly as the endpoint returns it."""
    from football_ai.scouting.xg import Shot, XgReconciliation, aggregate, simulate

    shots = [
        Shot(
            match_id=1,
            minute=minute,
            x=x,
            y=50.0,
            xg=xg,
            is_goal=goal,
            is_penalty=False,
            is_on_target=goal,
            is_header=False,
            is_big_chance=False,
            is_set_piece=False,
            body_part=None,
            play_pattern=None,
            result="Goal" if goal else "MissedShots",
            distance_m=12.0,
            opponent="Rakip FC",
        )
        for minute, x, xg, goal in [(10, 92.0, 0.3, True), (40, 80.0, 0.05, False)]
    ]
    totals = aggregate(shots)
    simulation = simulate(
        [s.xg for s in shots if s.xg is not None],
        actual_goals=totals.non_penalty_goals,
        seed=1,
    )
    payload = {
        "player_id": _PLAYER["player_id"],
        "player": _PLAYER["player"],
        "teams": _PLAYER["teams"],
        "comp": "eng",
        "comp_name": "Premier League",
        "season": "2526",
        "season_label": "2025/26",
        "position_group": "FW",
        "minutes_played": 1800,
        "matches": 20,
        "totals": totals.model_dump(),
        "simulation": simulation.model_dump() if simulation else None,
        "simulation_unavailable_reason": None,
        "reconciliation": XgReconciliation(
            season_shots=2,
            season_non_penalty_goals=1,
            season_npxg=0.35,
            shots_diff=0,
            goals_diff=0,
            npxg_diff=0.0,
            agrees=True,
            note=None,
        ).model_dump(),
        "shots": [shot.model_dump() for shot in shots],
        "regression_note": "G − xG tek sezonda büyük ölçüde şanstır.",
        "attacking_direction_note": "Kale üstte.",
        "limitations": ["xG değerleri OpenPlay'in modelinden gelir."],
        "data_attribution": "openplay (Noah Bair)",
        "generated_at": "2026-12-08T00:00:00Z",
    }
    payload.update(overrides)
    return payload


@pytest.fixture
def stub_api(monkeypatch: pytest.MonkeyPatch) -> None:
    # Empty, not deleted: `load_env` would otherwise read it back from .env.
    monkeypatch.setenv("DEMO_PASSWORD", "")
    monkeypatch.setattr(
        ui_client, "health", lambda **k: {"status": "ok", "corpus_chunks": 50, "vectors": 3216}
    )
    monkeypatch.setattr(ui_client, "search_players", lambda *a, **k: [dict(_PLAYER)])
    monkeypatch.setattr(ui_client, "get_profile", lambda *a, **k: _profile_payload())
    monkeypatch.setattr(ui_client, "get_similar", lambda *a, **k: _similarity_payload())
    monkeypatch.setattr(ui_client, "get_xg", lambda *a, **k: _xg_payload())


def _run(timeout: float = 30.0) -> AppTest:
    return AppTest.from_file(APP, default_timeout=timeout).run()


def test_the_page_renders_without_a_player_selected(stub_api: None) -> None:
    app = _run()
    assert not app.exception
    assert app.title[0].value == "Football Intelligence AI"
    # The attribution is a licence obligation (CC-BY 4.0), so it is on screen
    # before anything is selected, not only inside a result.
    assert any("openplay (Noah Bair)" in caption.value for caption in app.caption)


def test_selecting_a_player_renders_the_profile_and_the_radar(stub_api: None) -> None:
    app = AppTest.from_file(APP, default_timeout=60)
    app.run()
    app.text_input(key="player-search").input("Test").run()
    assert not app.exception
    # Minutes, matches and the threshold are on screen: a percentile without
    # its sample is a number nobody can check.
    metric_labels = {metric.label for metric in app.metric}
    assert {"Lig", "Pozisyon", "Dakika", "Maç", "Min. eşik"} <= metric_labels
    assert any(metric.value == "Premier League" for metric in app.metric), (
        "the stored code `eng` must be displayed as its league name"
    )
    assert app.dataframe, "the metric table did not render"


def test_a_sub_threshold_profile_shows_the_warning_instead_of_a_radar(
    monkeypatch: pytest.MonkeyPatch, stub_api: None
) -> None:
    monkeypatch.setattr(
        ui_client,
        "get_profile",
        lambda *a, **k: _profile_payload(
            minutes_played=240,
            sample_warning="240 dakika 900 dakikalık eşiğin altında.",
            categories=[{"category": "passing", "score": None, "metrics": []}],
        ),
    )
    app = AppTest.from_file(APP, default_timeout=60)
    app.run()
    app.text_input(key="player-search").input("Test").run()
    assert not app.exception
    assert any("900" in warning.value for warning in app.warning)


def test_the_report_tab_renders_the_markdown_report(
    monkeypatch: pytest.MonkeyPatch, stub_api: None
) -> None:
    from test_scouting_report import report as build_report

    monkeypatch.setattr(
        ui_client, "get_report", lambda *a, **k: build_report().model_dump(mode="json")
    )
    app = AppTest.from_file(APP, default_timeout=60)
    app.run()
    app.text_input(key="player-search").input("Test").run()
    app.button(key="report-run").click().run()
    assert not app.exception
    rendered = " ".join(block.value for block in app.markdown)
    # The mandatory elements are on screen, not just in the JSON.
    assert "Scouting raporu" in rendered
    assert "oyuncu kalitesi değildir" in rendered
    assert "Grup n" in rendered
    assert "Sınırlamalar" in rendered
    assert not app.error


def test_the_report_tab_shouts_when_the_prose_contains_an_unsupported_number(
    monkeypatch: pytest.MonkeyPatch, stub_api: None
) -> None:
    """The one failure this project treats as disqualifying must be loud."""
    from test_scouting_report import report as build_report

    from football_ai.scouting.report import ReportNarrative, attach_narrative

    narrated = attach_narrative(
        build_report(),
        ReportNarrative(summary="Sezonda 99 gol attı.", role="Santrfor.", strengths=["Güçlü."]),
    )
    monkeypatch.setattr(ui_client, "get_report", lambda *a, **k: narrated.model_dump(mode="json"))
    app = AppTest.from_file(APP, default_timeout=60)
    app.run()
    app.text_input(key="player-search").input("Test").run()
    app.button(key="report-run").click().run()
    assert not app.exception
    assert any("99" in error.value for error in app.error)


def test_the_sql_tab_shows_the_query_next_to_the_rows(
    monkeypatch: pytest.MonkeyPatch, stub_api: None
) -> None:
    sql = "select player from player_season limit 2"
    monkeypatch.setattr(
        ui_client,
        "ask_sql",
        lambda *a, **k: {
            "question": "q",
            "sql": sql,
            "columns": ["player"],
            "rows": [["A"], ["B"]],
            "row_count": 2,
            "row_limit": 1000,
            "repairs_used": 0,
            "model": "stub",
            "elapsed_s": 1.5,
            "data_attribution": "openplay (Noah Bair)",
            "generated_at": datetime.now(UTC).isoformat(),
        },
    )
    app = AppTest.from_file(APP, default_timeout=60)
    app.run()
    app.text_input(key="sql-question").input("en çok gol atan kim").run()
    app.button(key="sql-run").click().run()
    assert not app.exception
    # The SQL is on screen with the numbers: a result whose derivation is
    # hidden cannot be checked, and checking is the whole point.
    assert any(sql in block.value for block in app.code)


def test_the_methodology_tab_shows_abstention_as_information(
    monkeypatch: pytest.MonkeyPatch, stub_api: None
) -> None:
    monkeypatch.setattr(
        ui_client,
        "ask_kb",
        lambda *a, **k: {
            "query": "q",
            "mode": "hybrid_rerank",
            "passages": [],
            "abstained": True,
            "abstain_reason": "Bilgi tabanında bu konuda bilgi yok.",
            "relevance_signal": "rerank_score",
            "relevance_score": 0.0,
            "threshold": 0.5,
            "generated_at": datetime.now(UTC).isoformat(),
        },
    )
    app = AppTest.from_file(APP, default_timeout=60)
    app.run()
    app.text_input(key="kb-question").input("2027 transfer bütçesi").run()
    app.button(key="kb-run").click().run()
    assert not app.exception
    # Day 10's measured silence is correct behaviour, so it must not be
    # rendered as a failure.
    assert any("bilgi yok" in info.value for info in app.info)
    assert not app.error


def test_an_api_failure_is_shown_as_an_error_not_a_crash(
    monkeypatch: pytest.MonkeyPatch, stub_api: None
) -> None:
    def dead(*args: object, **kwargs: object) -> None:
        raise ui_client.ApiError("API'ye ulaşılamıyor (http://x). Başlat: make api")

    monkeypatch.setattr(ui_client, "get_profile", dead)
    app = AppTest.from_file(APP, default_timeout=60)
    app.run()
    app.text_input(key="player-search").input("Test").run()
    # The page must stay usable: an unreachable API is an expected state, and
    # a traceback on screen hides the one actionable line.
    assert not app.exception
    assert any("make api" in error.value for error in app.error)


def _agent_payload(**overrides: Any) -> dict[str, Any]:
    payload = {
        "question": "Rodri nasıl bir oyuncu?",
        "status": "answered",
        "answer": "Rodri 2.400 dakikada 54,2 pas/90 yaptı (yüzdelik 81, grup n=47).",
        "error": None,
        "tool_calls": [
            {
                "step": 1,
                "name": "player_profile",
                "arguments": {"player": "Rodri"},
                "ok": True,
                "result": '{"minutes_played": 2400}',
                "error": None,
                "elapsed_s": 0.6,
            }
        ],
        "steps_used": 1,
        "max_steps": 6,
        "model": "stub",
        "elapsed_s": 4.2,
        "prompt_tokens": 1200,
        "completion_tokens": 160,
        "dropped_parameters": [],
        "data_attribution": "openplay (Noah Bair)",
        "generated_at": datetime.now(UTC).isoformat(),
    }
    return {**payload, **overrides}


def test_the_agent_tab_shows_the_tool_trace_with_the_answer(
    monkeypatch: pytest.MonkeyPatch, stub_api: None
) -> None:
    monkeypatch.setattr(ui_client, "ask_agent", lambda *a, **k: _agent_payload())
    app = AppTest.from_file(APP, default_timeout=60)
    app.run()
    app.text_input(key="agent-question").input("Rodri nasıl bir oyuncu?").run()
    app.button(key="agent-run").click().run()
    assert not app.exception
    # The answer is on screen *and* so is what the tool returned. The project
    # rule is that the model writes no numbers; on screen that is only visible
    # if the tool result is there to check the sentence against.
    assert any("54,2 pas/90" in block.value for block in app.markdown)
    assert any('"minutes_played": 2400' in block.value for block in app.code)
    assert any("1/6 tur" in caption.value for caption in app.caption)


def test_a_failed_tool_call_is_shown_verbatim_as_a_warning(
    monkeypatch: pytest.MonkeyPatch, stub_api: None
) -> None:
    # "played 200 minutes, below the 900-minute threshold" is the answer to the
    # question, not a glitch. Summarising it away removes the one line that
    # tells the user why there is no similarity list.
    reason = "player 7 played 200 minutes, below the 900-minute threshold"
    monkeypatch.setattr(
        ui_client,
        "ask_agent",
        lambda *a, **k: _agent_payload(
            tool_calls=[
                {
                    "step": 1,
                    "name": "similar_players",
                    "arguments": {"player": "X"},
                    "ok": False,
                    "result": None,
                    "error": reason,
                    "elapsed_s": 0.2,
                }
            ],
            answer="Bu oyuncu için benzerlik listesi üretilemez: 200 dakika oynadı.",
        ),
    )
    app = AppTest.from_file(APP, default_timeout=60)
    app.run()
    app.text_input(key="agent-question").input("X'in benzerleri?").run()
    app.button(key="agent-run").click().run()
    assert not app.exception
    assert any(reason in warning.value for warning in app.warning)


def test_the_agent_step_limit_is_shown_as_an_error_with_the_tools_it_used(
    monkeypatch: pytest.MonkeyPatch, stub_api: None
) -> None:
    def exhausted(*args: object, **kwargs: object) -> None:
        raise ui_client.ApiError(
            "Ajan adım bütçesini tüketti: budget of 6 tool rounds "
            "(çağrılan araçlar: sql_query, player_profile)"
        )

    monkeypatch.setattr(ui_client, "ask_agent", exhausted)
    app = AppTest.from_file(APP, default_timeout=60)
    app.run()
    app.text_input(key="agent-question").input("çok katmanlı bir soru").run()
    app.button(key="agent-run").click().run()
    assert not app.exception
    assert any("sql_query, player_profile" in error.value for error in app.error)


def test_the_xg_tab_shows_the_simulation_next_to_the_raw_difference(stub_api: None) -> None:
    """G - xG on its own is the number a reader over-reads.

    The tab is asserted to carry both: the raw difference as a metric, and
    `P(>= actual)` in the prose beside it, which is what turns
    kb/xg-regression.md's sentence into something a scout can weigh.
    """
    app = AppTest.from_file(APP, default_timeout=60)
    app.run()
    app.text_input(key="player-search").input("Test").run()
    assert not app.exception
    assert not app.error
    labels = {metric.label for metric in app.metric}
    assert {"npxG", "G − xG", "Penaltı dışı gol", "Penaltı dışı şut"} <= labels
    rendered = " ".join(block.value for block in app.markdown)
    assert "sezon simülasyonu" in rendered
    assert "veya daha fazla gol olasılığı" in rendered


def test_the_xg_tab_reports_a_reconciliation_failure_instead_of_hiding_it(
    monkeypatch: pytest.MonkeyPatch, stub_api: None
) -> None:
    # Two sources disagreeing about npxG is the reader's problem before it is
    # anyone else's, so it is a warning on screen rather than a logged line.
    payload = _xg_payload()
    payload["reconciliation"] = {**payload["reconciliation"], "agrees": False, "npxg_diff": 1.5}
    monkeypatch.setattr(ui_client, "get_xg", lambda *a, **k: payload)
    app = AppTest.from_file(APP, default_timeout=60)
    app.run()
    app.text_input(key="player-search").input("Test").run()
    assert any("Mutabakat tutmuyor" in warning.value for warning in app.warning)


PASSWORD = "doğru-parola"


def _log_in(app: AppTest, given: str) -> AppTest:
    app.text_input(key="demo-password").input(given)
    return app.button(key="demo-login").click().run()


def test_password_comparison_handles_turkish_characters() -> None:
    assert password_ok("şifre-ğüı", "şifre-ğüı")
    assert not password_ok("sifre-gui", "şifre-ğüı")


def test_nothing_is_rendered_or_called_before_the_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DEMO_PASSWORD", PASSWORD)
    calls: list[str] = []
    monkeypatch.setattr(ui_client, "request", lambda *a, **k: calls.append("request"))
    app = _run()
    assert not app.exception
    assert not app.tabs
    assert not app.sidebar.children
    assert calls == []
    # The licence obligation does not wait for the password.
    assert any("openplay (Noah Bair)" in caption.value for caption in app.caption)


def test_a_wrong_password_stays_outside(monkeypatch: pytest.MonkeyPatch, stub_api: None) -> None:
    monkeypatch.setenv("DEMO_PASSWORD", PASSWORD)
    app = _log_in(_run(), "yanlış")
    assert [error.value for error in app.error] == ["Parola yanlış."]
    assert not app.tabs


def test_the_right_password_opens_the_page_and_is_remembered(
    monkeypatch: pytest.MonkeyPatch, stub_api: None
) -> None:
    monkeypatch.setenv("DEMO_PASSWORD", PASSWORD)
    app = _log_in(_run(), PASSWORD)
    assert not app.exception
    assert app.tabs
    app.run()
    assert app.tabs


def test_there_is_no_password_field_when_none_is_set(stub_api: None) -> None:
    app = _run()
    assert app.tabs
    assert "demo-password" not in {field.key for field in app.text_input}
