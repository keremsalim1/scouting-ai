"""The UI's HTTP client and its two pure table builders.

No Streamlit runtime and no server: httpx is driven by a MockTransport, so
these tests assert the thing that is actually easy to get wrong - that each
API failure reaches the screen as the specific sentence the user needs, not as
a generic error.
"""

from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest

from football_ai.scouting.profile import CategoryScore, MetricValue, PlayerProfile
from football_ai.ui import client as ui_client
from football_ai.ui.app import category_table, metric_table


def _profile(categories: list[CategoryScore] | None = None) -> PlayerProfile:
    return PlayerProfile(
        player_id=1,
        player="Test Player",
        teams="Test FC",
        comp="Premier League",
        season="2025/26",
        position_group="CM",
        position_group_broad="MID",
        position_source="starts",
        position_share=0.9,
        minutes_played=1800,
        matches=20,
        min_minutes_threshold=900,
        sample_warning=None,
        avg_opponent_possession_pct=50.0,
        possession_adjustment_note=None,
        radar_categories=["passing"],
        categories=categories or [],
        generated_at=datetime.now(UTC),
    )


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler), base_url="http://test")


def test_server_side_client_sends_the_shared_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SCOUTING_API_KEY", "test-api-key")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("X-API-Key") == "test-api-key"
        return httpx.Response(200, json={})

    with _client(handler) as client:
        assert ui_client.ask_sql("Kaç oyuncu var?", client=client) == {}


def test_api_rate_limit_displays_the_retry_time() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"Retry-After": "40"}, json={"detail": "Limited"})

    with _client(handler) as client, pytest.raises(ui_client.ApiError, match="40 saniye"):
        ui_client.ask_sql("Kaç oyuncu var?", client=client)


def test_search_players_passes_comp_and_limit() -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(request.url.params)
        return httpx.Response(200, json=[])

    ui_client.search_players("rod", comp="La Liga", limit=5, client=_client(handler))
    assert seen == {"q": "rod", "limit": "5", "comp": "La Liga"}


def test_comp_is_omitted_when_not_given() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert "comp" not in request.url.params
        return httpx.Response(200, json=[])

    ui_client.search_players("rod", client=_client(handler))


def test_similar_defaults_to_role_weighting() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["weighting"] == "role"
        return httpx.Response(200, json={})

    ui_client.get_similar(1, "Serie A", "2025/26", client=_client(handler))


def test_report_defaults_to_the_free_evidence_only_call() -> None:
    # The default must be the half that costs nothing and cannot fail on a
    # provider: a report standard that needs an API key is not a standard.
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["narrative"] == "false"
        assert request.url.params["n_similar"] == "5"
        return httpx.Response(200, json={})

    ui_client.get_report(1, "eng", "2025/26", client=_client(handler))


def test_report_with_a_narrative_gets_more_headroom() -> None:
    seen: dict[str, object] = {}

    def spy(method: str, path: str, **kwargs: object) -> dict[str, str]:
        seen.update(kwargs)
        return {}

    original = ui_client.request
    try:
        ui_client.request = spy  # type: ignore[assignment]
        ui_client.get_report(1, "eng", "2025/26", narrative=False)
        assert seen["timeout"] is None
        ui_client.get_report(1, "eng", "2025/26", narrative=True)
        assert seen["timeout"] == 180.0
    finally:
        ui_client.request = original  # type: ignore[assignment]


def test_api_detail_reaches_the_user_verbatim() -> None:
    # 422 from /similar carries the reason the question cannot be answered.
    # Replacing it with "bir hata oluştu" would delete the only part the
    # reader can act on.
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(422, json={"detail": "player 7 played 200 minutes"})

    with pytest.raises(ui_client.ApiError) as excinfo:
        ui_client.get_similar(7, "Serie A", "2025/26", client=_client(handler))
    assert "200 minutes" in str(excinfo.value)
    assert "cevaplanamaz" in str(excinfo.value)


def test_validation_errors_are_flattened() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            422,
            json={"detail": [{"loc": ["query", "comp"], "msg": "Field required"}]},
        )

    with pytest.raises(ui_client.ApiError) as excinfo:
        ui_client.get_profile(1, "", "2025/26", client=_client(handler))
    assert "query.comp: Field required" in str(excinfo.value)


def test_non_json_error_body_does_not_crash() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="<html>nginx</html>")

    with pytest.raises(ui_client.ApiError) as excinfo:
        ui_client.health(client=_client(handler))
    assert "500" in str(excinfo.value)


def test_a_dead_api_says_how_to_start_it() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(ui_client.ApiError) as excinfo:
        ui_client.health(client=_client(handler))
    assert "make api" in str(excinfo.value)


def test_a_timeout_points_at_the_cheaper_mode() -> None:
    # The default retrieval mode genuinely takes ~14 s on CPU (D-035), so the
    # useful advice is "switch modes", not "try again".
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("too slow", request=request)

    with pytest.raises(ui_client.ApiError) as excinfo:
        ui_client.ask_kb("q", client=_client(handler))
    assert "dense" in str(excinfo.value)


def test_base_url_is_env_overridable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_BASE_URL", "http://example.test:9000/")
    assert ui_client.base_url() == "http://example.test:9000"


def test_metric_table_carries_the_comparison_group_size() -> None:
    profile = _profile(
        [
            CategoryScore(
                category="passing",
                score=72.0,
                metrics=[
                    MetricValue(
                        key="passes_per90",
                        label="Pas / 90",
                        value=54.2,
                        unit="per 90",
                        higher_is_better=True,
                        percentile=81.0,
                        comparison_scope="comp_and_role",
                        comparison_comp="Premier League",
                        comparison_group_size=47,
                    )
                ],
            )
        ]
    )
    frame = metric_table(profile)
    assert list(frame["grup n"]) == [47]
    assert list(frame["yüzdelik"]) == [81.0]
    assert list(category_table(profile)["skor"]) == [72.0]


def test_tables_are_empty_not_broken_for_a_profile_without_metrics() -> None:
    assert metric_table(_profile()).empty
    assert category_table(_profile()).empty


def test_the_agent_endpoint_gets_its_own_longer_timeout() -> None:
    # One /agent call can hold a text-to-SQL round (~29 s, day 12) and a
    # hybrid_rerank round (~14-39 s, day 10), more than once. The 90 s default
    # would time out on a question that is working correctly.
    seen: dict[str, object] = {}

    def spy(method: str, path: str, **kwargs: object) -> dict[str, str]:
        seen.update({"method": method, "path": path, **kwargs})
        return {"answer": "ok"}

    original = ui_client.request
    try:
        ui_client.request = spy  # type: ignore[assignment]
        assert ui_client.ask_agent("soru") == {"answer": "ok"}
    finally:
        ui_client.request = original  # type: ignore[assignment]

    assert (seen["method"], seen["path"]) == ("POST", "/agent")
    assert seen["timeout"] == 300.0
    assert seen["timeout"] > ui_client.DEFAULT_TIMEOUT_S


def test_the_agent_step_limit_detail_is_unpacked_for_the_screen() -> None:
    # /agent's 409 carries a structured detail. A UI that printed the dict
    # would show "{'message': ...}" and bury the one thing a reader wants:
    # how far the loop got before it gave up.
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            409,
            json={
                "detail": {
                    "message": "budget of 6 tool rounds",
                    "steps_used": 6,
                    "max_steps": 6,
                    "tools_used": ["sql_query", "player_profile"],
                }
            },
        )

    with _client(handler) as http, pytest.raises(ui_client.ApiError) as excinfo:
        ui_client.ask_agent("soru", client=http)
    message = str(excinfo.value)
    assert "Ajan adım bütçesini tüketti" in message
    assert "budget of 6 tool rounds" in message
    assert "sql_query, player_profile" in message


def test_every_call_carries_a_correlation_id() -> None:
    """Generated client-side: a request that never gets a response still has
    an id in the UI's own log line, and the server reuses it (day 21)."""
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("X-Request-ID", ""))
        return httpx.Response(200, json={})

    with _client(handler) as client:
        ui_client.ask_sql("Kaç oyuncu var?", client=client)
    assert seen[0].startswith("ui-")


def test_a_failure_tells_the_user_which_request_to_quote() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            422,
            json={"detail": "oyuncu 200 dakika oynadı, eşik 900"},
            headers={"X-Request-ID": "ui-deadbeef1234"},
        )

    with _client(handler) as client, pytest.raises(ui_client.ApiError) as excinfo:
        ui_client.ask_sql("soru", client=client)
    message = str(excinfo.value)
    # Both halves: the API's own reason verbatim (day 12) and the id (day 21).
    assert "200 dakika oynadı" in message
    assert "ui-deadbeef1234" in message


def test_a_spent_demo_budget_is_named_as_such() -> None:
    # Not 429: that already means "slow down" or "the provider's quota", and
    # neither tells a visitor that the rest of the page still works.
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(402, json={"detail": "the demo LLM budget is spent"})

    with (
        _client(handler) as client,
        pytest.raises(ui_client.ApiError, match=r"^Demo LLM bütçesi doldu"),
    ):
        ui_client.ask_sql("Kaç oyuncu var?", client=client)
