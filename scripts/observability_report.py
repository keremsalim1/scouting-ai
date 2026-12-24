"""Drive the live API, then ask it what it recorded.

Day 21's criterion is "100% of requests traceable", and the only way to check
it from outside is to make the client the source of truth: every request below
carries an `X-Request-ID` this script generated, and afterwards `/ops/requests`
is asked which of them came back. Counting lines on the server would answer
"did the log get as many rows as I sent"; correlating ids answers "is *this*
request findable", which is the question an operator holding a failed response
actually has.

Three deliberate shapes:

* **Failures are part of the traffic, not an afterthought.** A 401, a 404 and
  a 400 are issued on purpose. They are the requests most worth finding later,
  and they are also the ones an inner middleware would have missed - day 19's
  `RequestProtection` answers 401 before routing.
* **Latency is reported with its sample size.** Each endpoint is called
  `--repeat` times and the percentile is nearest-rank, so every number printed
  is a request that happened. At n=3 a p95 is the slowest of three; the report
  says that rather than implying a tail estimate.
* **The paid endpoints are opt-in.** `/sql` and `/agent` cost real money per
  call, so they are skipped unless `--with-llm` is passed, and the report
  declares them unmeasured rather than quoting an earlier day's figure as if
  this run had produced it.

Needs `make api` in another terminal, and the API key in the environment.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from football_ai.console import force_utf8
from football_ai.data.db import REPO_ROOT, load_env
from football_ai.observability import LlmCall, RequestRecord, coverage, percentile
from football_ai.pricing import as_of as pricing_as_of

DEFAULT_OUT = REPO_ROOT / "reports" / "observability.md"
DEFAULT_BASE_URL = "http://127.0.0.1:8000"
SEASON = "2025/26"


@dataclass
class Call:
    """One request this script issued, with the id it will look for."""

    label: str
    method: str
    path: str
    request_id: str
    status: int = 0
    seconds: float = 0.0
    expected: int = 200
    note: str = ""

    @property
    def as_expected(self) -> bool:
        return self.status == self.expected


@dataclass
class Session:
    client: httpx.Client
    calls: list[Call] = field(default_factory=list)

    def fire(
        self,
        label: str,
        method: str,
        path: str,
        *,
        expected: int = 200,
        authenticate: bool = True,
        **kwargs: Any,
    ) -> httpx.Response | None:
        request_id = f"obs-{uuid.uuid4().hex[:12]}"
        headers = dict(kwargs.pop("headers", {}))
        headers["X-Request-ID"] = request_id
        if not authenticate:
            headers.pop("X-API-Key", None)
            headers["X-API-Key"] = ""
        call = Call(label, method, path, request_id, expected=expected)
        try:
            response = self.client.request(method, path, headers=headers, **kwargs)
        except httpx.HTTPError as exc:
            call.note = f"istemci hatası: {exc}"
            self.calls.append(call)
            return None
        call.status = response.status_code
        call.seconds = response.elapsed.total_seconds()
        if response.headers.get("X-Request-ID") != request_id:
            # Worth naming separately from a missing record: the id came back
            # changed, which means correlation is broken even though the line
            # exists.
            call.note = "yanıt başlığı istek id'sini geri vermedi"
        self.calls.append(call)
        return response


def _player_id(session: Session, name: str, comp: str) -> int | None:
    response = session.fire(
        "players (lookup)",
        "GET",
        "/players",
        params={"q": name, "comp": comp, "season": SEASON},
    )
    if response is None or response.status_code != 200 or not response.json():
        return None
    return int(response.json()[0]["player_id"])


def _drive(
    session: Session,
    *,
    repeat: int,
    with_llm: bool,
    kb_mode: str,
    embedder_loaded: bool,
) -> None:
    # Warm `/health`, measured against the probe above: the first request of
    # the process pays for the connection and the first database handshake,
    # and day 12 measured `/health` at 7 ms warm.
    for _ in range(repeat):
        session.fire("health", "GET", "/health")

    player_id = _player_id(session, "Rodri", "eng")
    if player_id is None:
        print("oyuncu bulunamadı: veritabanı yüklü mü? (make setup)")
        return

    scouting: list[tuple[str, str, dict[str, Any]]] = [
        ("players", "/players", {"q": "Rodri", "comp": "eng", "season": SEASON}),
        (
            "profile",
            f"/players/{player_id}/profile",
            {"comp": "eng", "season": SEASON},
        ),
        (
            "similar",
            f"/players/{player_id}/similar",
            {"comp": "eng", "season": SEASON, "n": 5},
        ),
        ("xg", f"/players/{player_id}/xg", {"comp": "eng", "season": SEASON}),
        (
            "report",
            f"/players/{player_id}/report",
            {"comp": "eng", "season": SEASON, "narrative": "false"},
        ),
    ]
    for _ in range(repeat):
        for label, path, params in scouting:
            session.fire(label, "GET", path, params=params)

    # Retrieval is free but slow, and the *first* call is slow for a different
    # reason: bge-m3 is built lazily on it (~2.3 GB, day 12). Reporting one
    # number for both would describe a model load as retrieval latency - day
    # 10 measured dense at 0.32 s, and a 14 s row next to it reads as a
    # regression rather than a cold start. So the first call gets its own
    # label and the warm ones are measured separately.
    # Which of the two it is comes from `/health`, not from the order of the
    # calls: a second run against the same process finds the model already
    # built, and a row still labelled "cold" would be a wrong label - the one
    # failure mode this project treats as worse than a missing section.
    body = {"query": "G - xG nedir?", "mode": kb_mode}
    first = "zaten yüklü model" if embedder_loaded else "soğuk model"
    session.fire(f"kb/ask ({first}, {kb_mode})", "POST", "/kb/ask", json=body)
    for _ in range(repeat):
        session.fire(f"kb/ask ({kb_mode})", "POST", "/kb/ask", json=body)

    # The failure paths, on purpose. These are the requests an operator looks
    # for, and the 401 is the one the observability middleware only sees
    # because it sits outside the guard.
    session.fire(
        "401 (anahtarsız)",
        "GET",
        "/players",
        params={"q": "Rodri", "season": SEASON},
        expected=401,
        authenticate=False,
    )
    session.fire(
        "404 (olmayan oyuncu)",
        "GET",
        "/players/99999999/profile",
        params={"comp": "eng", "season": SEASON},
        expected=404,
    )
    session.fire(
        "400 (çözülemeyen lig)",
        "GET",
        f"/players/{player_id}/profile",
        params={"comp": "Bundesliga", "season": SEASON},
        expected=400,
    )

    if with_llm:
        session.fire(
            "sql",
            "POST",
            "/sql",
            json={"question": "Premier League'de en çok gol atan 5 oyuncu kim?"},
            timeout=180,
        )
        session.fire(
            "agent",
            "POST",
            "/agent",
            json={"question": "Rodri bu sezon kaç maç oynadı?"},
            timeout=300,
        )


def _fetch_log(client: httpx.Client, limit: int) -> dict[str, Any]:
    response = client.get("/ops/requests", params={"limit": limit})
    response.raise_for_status()
    return response.json()


def _as_record(entry: dict[str, Any]) -> RequestRecord:
    """The server's view, back in the server's own dataclass.

    The wire shape sums the tokens and does not name the model, so the
    rebuilt record carries one placeholder call: enough to report token totals
    and to tell a request that spent nothing from one that spent something.
    The dollar figure is *not* recomputed from it - an unnamed model has no
    listed price, and a placeholder priced at zero would read as a free call.
    The cost column prints the server's own figure, which was computed where
    the model name was known.
    """
    tokens = (entry.get("prompt_tokens", 0), entry.get("completion_tokens", 0))
    calls: tuple[LlmCall, ...] = ()
    if any(tokens):
        calls = (LlmCall("wire", tokens[0], tokens[1]),)
    return RequestRecord(
        request_id=entry["request_id"],
        method=entry["method"],
        path=entry["path"],
        status=entry["status"],
        duration_ms=float(entry["duration_ms"]),
        llm_calls=calls,
    )


def _markdown(
    calls: list[Call],
    payload: dict[str, Any],
    *,
    base_url: str,
    repeat: int,
    with_llm: bool,
    kb_mode: str,
) -> str:
    records = payload["records"]
    # Rebuilt into the same dataclass the server used, so coverage and the
    # percentiles here run through exactly one implementation rather than a
    # second one written for the report (the `naming.py` lesson, day 13).
    rebuilt = [_as_record(record) for record in records]
    issued = [call.request_id for call in calls if call.status]
    seen_ids = {record.request_id for record in rebuilt}
    cov = coverage(issued, rebuilt)
    missing = [call for call in calls if call.status and call.request_id not in seen_ids]

    by_label: dict[str, list[Call]] = {}
    for call in calls:
        if call.status:
            by_label.setdefault(call.label, []).append(call)

    server_ms: dict[str, float] = {record.request_id: record.duration_ms for record in rebuilt}

    lines = [
        "# Gözlemlenebilirlik raporu (Gün 21)",
        "",
        f"- Hedef: `{base_url}`",
        f"- Üretildi: {dt.datetime.now(dt.UTC).isoformat(timespec='seconds')}",
        f"- Langfuse izleme: **{payload.get('tracing', 'bilinmiyor')}**",
        f"- Süreç başından beri kaydedilen istek: {payload['seen']}"
        f" (halka kapasitesi {payload['capacity']}, bu raporda dönen {payload['returned']})",
        f"- Fiyat tablosu: `{pricing_as_of()}`",
        "",
        "## Kapsam (kabul kriteri)",
        "",
        f"- İstemcinin gönderdiği istek: **{cov.issued}**",
        f"- Sunucunun kaydettiği ve id'si eşleşen: **{cov.correlated}**",
        f"- Kapsam: **%{(cov.correlated / cov.issued * 100) if cov.issued else 0:.1f}**"
        f" ({cov.correlated}/{cov.issued})",
        "",
    ]
    if missing:
        lines += ["Eşleşmeyen istekler:", ""]
        lines += [f"- `{call.request_id}` — {call.label} ({call.status})" for call in missing]
        lines += [""]
    else:
        lines += [
            "Her istek kendi `X-Request-ID`'si ile geri bulundu — 401, 404 ve 400 dahil."
            " Hata yolları kasten sürülüyor: bunlar sonradan aranacak isteklerin"
            " ta kendisi, ve 401 ara katmanın güvenlik katmanının **dışında**"
            " olması sayesinde kayda giriyor.",
            "",
        ]

    lines += [
        "## Gecikme (istemci tarafı, HTTP dahil)",
        "",
        "| uç | n | p50 (ms) | p95 (ms) | en yavaş (ms) | sunucu p95 (ms) | beklenen kod |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for label, group in by_label.items():
        client_ms = [call.seconds * 1000 for call in group]
        inner = [server_ms[call.request_id] for call in group if call.request_id in server_ms]
        lines.append(
            f"| {label} | {len(group)} "
            f"| {percentile(client_ms, 50) or 0:.1f} "
            f"| {percentile(client_ms, 95) or 0:.1f} "
            f"| {max(client_ms):.1f} "
            f"| {f'{percentile(inner, 95):.1f}' if inner else '—'} "
            f"| {group[0].expected} → {', '.join(sorted({str(c.status) for c in group}))} |"
        )

    lines += [
        "",
        f"Her uç {repeat} kez çağrıldı; `{kb_mode}` retrieval'da ilk çağrı ayrı"
        " satırda, çünkü onu yavaşlatan şey retrieval değil bge-m3'ün tembel"
        " kurulumu (Gün 12). İki sayıyı tek satırda toplamak model yüklemesini"
        " retrieval gecikmesi diye raporlamak olurdu."
        " Yüzdelikler **en yakın sıra** ile hesaplanır: basılan her sayı gerçekten"
        " ölçülmüş tek bir isteğin süresidir, iki ölçümün ortalaması değil."
        f" n={repeat} iken p95 üç koşunun en yavaşıdır; kuyruk tahmini değildir.",
        "",
        "Sunucu sütunu ara katmanın kendi ölçümü; istemci sütunuyla arasındaki fark"
        " ağ ve istemci tarafı serileştirmedir.",
        "",
        "## Maliyet",
        "",
        "| uç | prompt | completion | maliyet |",
        "| --- | --- | --- | --- |",
    ]
    priced = [entry for entry in records if entry["prompt_tokens"] or entry["completion_tokens"]]
    if priced:
        for entry in priced:
            cost = entry["cost_usd"]
            lines.append(
                f"| {entry['method']} {entry['path']} "
                f"| {entry['prompt_tokens']} | {entry['completion_tokens']} "
                f"| {'fiyatı yok' if cost is None else f'${cost:.6f}'} |"
            )
    else:
        lines.append("| — | 0 | 0 | $0 |")
    if not with_llm:
        lines += [
            "",
            "`/sql` ve `/agent` bu koşuda **çağrılmadı** (`--with-llm` ile açılır), yani"
            " bu raporun maliyet satırı ölçülmedi. Önceki günlerin rakamlarını buraya"
            " kopyalamak, bu koşunun ölçmediği bir şeyi ölçmüş gibi göstermek olurdu.",
        ]
    lines += [
        "",
        "Token sayıları sağlayıcının kendi `usage` bloğundan, çarpım"
        " `config/llm_pricing.yaml`'dan. Fiyatı listelenmemiş bir model, kısmi"
        " toplam yerine **bilinmiyor** döndürür.",
        "",
        "Veri atfı: openplay (Noah Bair).",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    force_utf8()
    load_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=os.environ.get("API_BASE_URL", DEFAULT_BASE_URL))
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--kb-mode", default="dense", choices=["dense", "hybrid", "hybrid_rerank"])
    parser.add_argument("--with-llm", action="store_true", help="also drive /sql and /agent")
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)

    key = os.environ.get("SCOUTING_API_KEY", "")
    if not key:
        print("SCOUTING_API_KEY tanımlı değil: korumalı uçlar 401 döner")

    with httpx.Client(
        base_url=args.base_url,
        headers={"X-API-Key": key},
        timeout=120,
    ) as client:
        session = Session(client=client)
        # The reachability probe goes through `fire` as well. Outside it, the
        # first *recorded* request would already be warm, and the row labelled
        # "ilk istek" would quietly describe the second one.
        probe = session.fire("health (önkontrol)", "GET", "/health")
        if probe is None or probe.status_code != 200:
            print(f"API'ye ulaşılamadı ({args.base_url}). `make api` çalışıyor mu?")
            return 2
        embedder_loaded = bool(probe.json().get("embedder_loaded"))

        _drive(
            session,
            repeat=args.repeat,
            with_llm=args.with_llm,
            kb_mode=args.kb_mode,
            embedder_loaded=embedder_loaded,
        )
        payload = _fetch_log(client, limit=2000)

    unexpected = [call for call in session.calls if call.status and not call.as_expected]
    for call in unexpected:
        print(f"beklenmeyen kod: {call.label} → {call.status} (beklenen {call.expected})")

    markdown = _markdown(
        session.calls,
        payload,
        base_url=args.base_url,
        repeat=args.repeat,
        with_llm=args.with_llm,
        kb_mode=args.kb_mode,
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(markdown, encoding="utf-8")
    print(f"\n{out}")

    issued = [call.request_id for call in session.calls if call.status]
    seen = {record["request_id"] for record in payload["records"]}
    correlated = sum(1 for request_id in issued if request_id in seen)
    print(f"kapsam {correlated}/{len(issued)}")
    if not issued:
        print("hiç istek gönderilemedi: kapsam ölçülmedi")
        return 1
    # Coverage below 100% fails: the criterion is not "most requests".
    return 0 if correlated == len(issued) else 1


if __name__ == "__main__":
    raise SystemExit(main())
