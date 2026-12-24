"""HTTP client for the API, with failures turned into readable Turkish.

Separate from app.py so it can be tested without starting Streamlit. The
error translation lives here rather than in the page because the mapping is
the interesting part: an API that says 422 "below the minutes threshold" and
a UI that shows "bir şeyler ters gitti" throws away the one piece of
information the user needs to understand the answer.
"""

from __future__ import annotations

import os
import uuid
from typing import Any

import httpx

from football_ai.api.security import API_KEY_ENV, API_KEY_HEADER
from football_ai.data.db import load_env
from football_ai.observability import REQUEST_ID_HEADER

DEFAULT_BASE_URL = "http://127.0.0.1:8000"

# Long enough for `hybrid_rerank` on CPU, which day 10 measured at 10.8-35.3 s.
# A 30 s default would make the default retrieval mode look broken.
DEFAULT_TIMEOUT_S = 90.0


class ApiError(Exception):
    """A failure already phrased for the person reading the screen."""


def base_url() -> str:
    return os.environ.get("API_BASE_URL", DEFAULT_BASE_URL).rstrip("/")


def _explain(response: httpx.Response) -> str:
    request_id = response.headers.get(REQUEST_ID_HEADER, "")
    try:
        payload = response.json()
    except ValueError:
        return f"API {response.status_code}: {response.text[:200]}"

    detail = payload.get("detail", payload)
    if isinstance(detail, list):  # FastAPI validation errors
        parts = [
            f"{'.'.join(str(p) for p in item.get('loc', []))}: {item.get('msg')}" for item in detail
        ]
        detail = "; ".join(parts)
    elif isinstance(detail, dict):
        # `/agent` sends a structured 409: the message plus how far the loop
        # got. Both halves are shown - "which tools did it manage to call" is
        # the first thing anyone asks about a step limit.
        message = detail.get("message", "")
        tools = ", ".join(detail.get("tools_used", [])) or "yok"
        detail = f"{message} (çağrılan araçlar: {tools})"

    if response.status_code == 429 and response.headers.get("Retry-After"):
        seconds = response.headers["Retry-After"]
        return _with_id(
            f"API istek sınırına ulaşıldı. {seconds} saniye sonra tekrar deneyin.", request_id
        )

    prefix = {
        400: "İstek reddedildi",
        401: f"API anahtarı eksik veya geçersiz. {API_KEY_ENV} ayarını kontrol edin",
        402: "Demo LLM bütçesi doldu; profil, xG ve benzerlik çalışmaya devam ediyor",
        404: "Bulunamadı",
        409: "Ajan adım bütçesini tüketti",
        413: "İstek gövdesi boyut sınırını aştı",
        422: "Bu soru bu veriyle cevaplanamaz",
        429: "LLM kotası tükendi",
        502: "LLM sağlayıcısı cevap vermedi",
        503: "Servis hazır değil",
    }.get(response.status_code, f"API {response.status_code}")
    return _with_id(f"{prefix}: {detail}", request_id)


def _with_id(message: str, request_id: str) -> str:
    """Append the correlation id, because the screen is where a user is when
    something fails.

    Day 12's rule is that the UI never shortens an error. Day 21 adds the
    other half: an error the user can quote back by id is one an operator can
    find in the request log without asking what time it was and what they
    clicked.
    """
    return message if not request_id else f"{message}  [istek: {request_id}]"


def request(
    method: str,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    json: dict[str, Any] | None = None,
    timeout: float | None = None,
    client: httpx.Client | None = None,
) -> Any:
    """One call, one place where transport failures become ApiError."""
    load_env()
    key = os.environ.get(API_KEY_ENV) if path != "/health" else None
    # The id is generated here rather than left to the server so that a
    # request which never produced a response still has one in the UI's own
    # log line; the server reuses it when it is usable (short printable
    # ASCII), which is what makes the two sides correlatable.
    headers = {REQUEST_ID_HEADER: f"ui-{uuid.uuid4().hex[:12]}"}
    if key:
        headers[API_KEY_HEADER] = key
    owned = client is None
    http = client or httpx.Client(base_url=base_url(), timeout=timeout or DEFAULT_TIMEOUT_S)
    try:
        response = http.request(method, path, params=params, json=json, headers=headers)
    except httpx.ConnectError as exc:
        raise ApiError(f"API'ye ulaşılamıyor ({base_url()}). Başlat: make api") from exc
    except httpx.TimeoutException as exc:
        raise ApiError(
            "API zaman aşımına uğradı. hybrid_rerank CPU'da ~14 sn sürer; "
            "daha hızlı cevap için dense modunu seçin."
        ) from exc
    finally:
        if owned:
            http.close()

    if response.status_code >= 400:
        raise ApiError(_explain(response))
    return response.json()


def search_players(
    query: str, *, comp: str | None = None, limit: int = 20, client: httpx.Client | None = None
) -> list[dict[str, Any]]:
    params: dict[str, Any] = {"q": query, "limit": limit}
    if comp:
        params["comp"] = comp
    return request("GET", "/players", params=params, client=client)


def get_profile(
    player_id: int, comp: str, season: str, *, client: httpx.Client | None = None
) -> dict[str, Any]:
    return request(
        "GET",
        f"/players/{player_id}/profile",
        params={"comp": comp, "season": season},
        client=client,
    )


def get_similar(
    player_id: int,
    comp: str,
    season: str,
    *,
    n: int = 10,
    weighting: str = "role",
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    return request(
        "GET",
        f"/players/{player_id}/similar",
        params={"comp": comp, "season": season, "n": n, "weighting": weighting},
        client=client,
    )


def get_xg(
    player_id: int, comp: str, season: str, *, client: httpx.Client | None = None
) -> dict[str, Any]:
    """Day 15's shot-level analysis, shots included.

    The shots are the payload rather than a rendered image on purpose: the
    page draws them, so the shot map has one definition and it lives next to
    the radar's.
    """
    return request(
        "GET",
        f"/players/{player_id}/xg",
        params={"comp": comp, "season": season},
        client=client,
    )


def get_report(
    player_id: int,
    comp: str,
    season: str,
    *,
    n_similar: int = 5,
    narrative: bool = False,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Day 14's report. The narrative flag is what makes this call cost money.

    The evidence-only report is a database read, so it keeps the default
    timeout; asking for the commentary adds one provider call and is given the
    same headroom as `/sql` (measured at 28.9 s on day 12).
    """
    return request(
        "GET",
        f"/players/{player_id}/report",
        params={
            "comp": comp,
            "season": season,
            "n_similar": n_similar,
            "narrative": narrative,
        },
        timeout=180.0 if narrative else None,
        client=client,
    )


def ask_sql(question: str, *, client: httpx.Client | None = None) -> dict[str, Any]:
    return request("POST", "/sql", json={"question": question}, client=client)


def ask_kb(query: str, *, mode: str = "hybrid_rerank", client: httpx.Client | None = None) -> dict:
    return request("POST", "/kb/ask", json={"query": query, "mode": mode}, client=client)


def ask_agent(question: str, *, client: httpx.Client | None = None) -> dict[str, Any]:
    """The day 13 agent. Its own timeout, because it is several tools deep.

    One `/agent` call can contain a text-to-SQL round (~29 s measured on day
    12) and a `hybrid_rerank` retrieval round (~14-39 s), more than once. The
    90 s default would time out on a question that is working correctly.
    """
    return request("POST", "/agent", json={"question": question}, timeout=300.0, client=client)


def health(*, client: httpx.Client | None = None) -> dict[str, Any]:
    return request("GET", "/health", timeout=10.0, client=client)
