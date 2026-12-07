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
