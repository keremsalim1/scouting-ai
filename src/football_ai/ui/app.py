"""Streamlit page: agent, profile, radar, xG, similar players, SQL and methodology.

    make ui        # needs `make api` running in another terminal

Two choices worth stating:

**The figures are drawn here, not served by the API.** The profile and xG
endpoints return JSON, which this page validates back into the day 7
`PlayerProfile` and the day 15 `XgAnalysis` and hands to `plot_radar` and
`plot_shotmap`. So each figure has exactly one definition, and the
matplotlib backend is forced at this process entry point rather than as an
import side effect in the library (see tests/conftest.py).

**Every number on screen carries its sample context.** Minutes, matches,
comparison group size and the sample warning are rendered next to the values
rather than in a tooltip, because a percentile without its population is a
number nobody can check.
"""

from __future__ import annotations

import os
from hmac import compare_digest

import matplotlib

matplotlib.use("Agg", force=True)

import pandas as pd
import streamlit as st

from football_ai.data.db import load_env
from football_ai.naming import COMP_NAMES, comp_name, season_label
from football_ai.scouting.profile import PlayerProfile
from football_ai.scouting.radar import plot_radar
from football_ai.scouting.render import render_markdown
from football_ai.scouting.report import ScoutingReport
from football_ai.scouting.shotmap import plot_shotmap
from football_ai.scouting.xg import XgAnalysis
from football_ai.ui import client

# Names for the dropdown, codes for the API. The mapping is imported, not
# retyped: the data stores `eng`/`esp`/`ita` and a hardcoded "Premier League"
# here would send every request to a competition that matches no rows.
COMPS = COMP_NAMES
SEASON = "2025/26"
PASSWORD_ENV = "DEMO_PASSWORD"
ATTRIBUTION = "Veri: openplay (Noah Bair), CC-BY 4.0 — 2025/26 Premier League, La Liga, Serie A."


def metric_table(profile: PlayerProfile) -> pd.DataFrame:
    """Flatten the profile into one row per metric.

    `comparison_group_size` is a column and not a caption: CLAUDE.md requires
    a scouting report to state the size of the group a percentile was computed
    against, and a column survives copy-paste into a report while a caption
    does not.
    """
    rows = [
        {
            "kategori": category.category,
            "metrik": metric.label,
            "değer": metric.value,
            "birim": metric.unit,
            "yüzdelik": metric.percentile,
            "karşılaştırma": metric.comparison_scope,
            "grup n": metric.comparison_group_size,
            "PAdj": metric.possession_adjusted_value,
            "yüksek iyi": metric.higher_is_better,
        }
        for category in profile.categories
        for metric in category.metrics
    ]
    return pd.DataFrame(rows)


def category_table(profile: PlayerProfile) -> pd.DataFrame:
    return pd.DataFrame(
        [{"kategori": category.category, "skor": category.score} for category in profile.categories]
    )


def _identity_header(profile: PlayerProfile) -> None:
    st.subheader(f"{profile.player} — {profile.teams} ({season_label(profile.season)})")
    columns = st.columns(5)
    # The engine speaks in stored codes (`eng`, `2526`); the screen speaks the
    # way a report does. One translation table, imported from the API layer.
    columns[0].metric("Lig", comp_name(profile.comp))
    columns[1].metric("Pozisyon", profile.position_group)
    columns[2].metric("Dakika", f"{profile.minutes_played:,}")
    columns[3].metric("Maç", profile.matches)
    columns[4].metric("Min. eşik", profile.min_minutes_threshold)
    st.caption(
        f"Pozisyon kaynağı: {profile.position_source}"
        + (f" (pay {profile.position_share:.0%})" if profile.position_share is not None else "")
    )
    if profile.sample_warning:
        st.warning(profile.sample_warning)
    if profile.possession_adjustment_note:
        st.caption(profile.possession_adjustment_note)


def _profile_tab(player_id: int, comp: str) -> None:
    try:
        payload = client.get_profile(player_id, comp, SEASON)
    except client.ApiError as exc:
        st.error(str(exc))
        return

    profile = PlayerProfile.model_validate(payload)
    _identity_header(profile)

    left, right = st.columns([3, 2])
    with left:
        st.dataframe(metric_table(profile), width="stretch", hide_index=True)
    with right:
        if any(category.score is not None for category in profile.categories):
            st.pyplot(plot_radar(profile))
        else:
            st.info("Radar için yüzdelik yok (dakika eşiğinin altında).")
        st.dataframe(category_table(profile), width="stretch", hide_index=True)


def _xg_tab(player_id: int, comp: str) -> None:
    """Day 15's shot map and the simulated season.

    The simulation is shown next to G - xG rather than below it, because the
    raw difference is the number a reader over-reads and `P(>= actual)` is
    the one that qualifies it. kb/xg-regression.md says a one-season
    difference is largely variance; this is that sentence with a number.
    """
    try:
        payload = client.get_xg(player_id, comp, SEASON)
    except client.ApiError as exc:
        st.error(str(exc))
        return

    analysis = XgAnalysis.model_validate(payload)
    totals = analysis.totals
    st.subheader(f"{analysis.player} — {analysis.teams}")
    st.caption(
        f"{analysis.comp_name} {analysis.season_label} · {analysis.position_group} · "
        f"{analysis.minutes_played} dk · {analysis.matches} maç"
    )

    columns = st.columns(4)
    columns[0].metric("Penaltı dışı şut", totals.non_penalty_shots)
    columns[1].metric("npxG", f"{totals.npxg:.2f}")
    columns[2].metric("Penaltı dışı gol", totals.non_penalty_goals)
    columns[3].metric("G − xG", f"{totals.goals_minus_npxg:+.2f}")

    left, right = st.columns([3, 2])
    with left:
        st.pyplot(plot_shotmap(analysis))
    with right:
        simulation = analysis.simulation
        if simulation is None:
            st.info(f"Simülasyon yapılamadı: {analysis.simulation_unavailable_reason}")
        else:
            st.markdown(
                "\n".join(
                    [
                        f"**{simulation.n_simulations:,} sezon simülasyonu**",
                        "",
                        f"- Ortalama: **{simulation.mean_goals:.2f}** gol "
                        f"(xG toplamı {simulation.xg_total:.2f}, sapma "
                        f"%{simulation.pct_error:.2f})",
                        f"- %90 aralık: **{simulation.p05:.0f} – {simulation.p95:.0f}** gol",
                        f"- Gerçekleşen: **{simulation.actual_goals}** gol",
                        f"- Bu şutlarla {simulation.actual_goals} veya daha fazla "
                        f"gol olasılığı: **{simulation.prob_at_least_actual:.1%}**",
                    ]
                )
            )
            st.caption(simulation.independence_note)
        st.caption(analysis.regression_note)

    if not analysis.reconciliation.agrees:
        # Surfaced, not swallowed: two sources disagreeing about npxG is the
        # reader's problem before it is anyone else's.
        st.warning(f"Mutabakat tutmuyor: {analysis.reconciliation.model_dump()}")
    elif analysis.reconciliation.note:
        st.caption(analysis.reconciliation.note)

    with st.expander("Şut listesi"):
        st.dataframe(
            pd.DataFrame([shot.model_dump() for shot in analysis.shots]),
            width="stretch",
            hide_index=True,
        )
    st.caption("Sınırlamalar: " + " ".join(analysis.limitations))


def _similar_tab(player_id: int, comp: str) -> None:
    columns = st.columns(2)
    weighting = columns[0].selectbox("Ağırlıklandırma", ["role", "equal", "pca"], key="weighting")
    count = columns[1].slider("Kaç oyuncu", 3, 25, 10, key="similar-n")
    try:
        payload = client.get_similar(player_id, comp, SEASON, n=count, weighting=weighting)
    except client.ApiError as exc:
        st.error(str(exc))
        return

    st.caption(
        f"Havuz: {payload['comparison_pool_size']} oyuncu · pozisyon "
        f"{payload['position_group']} · {payload['min_minutes_threshold']}+ dk · "
        f"{len(payload['metric_keys'])} metrik · imputed boyut "
        f"{payload['imputed_dimensions']}"
    )
    st.dataframe(
        pd.DataFrame(payload["results"])[
            [
                "player",
                "teams",
                "comp",
                "position_group",
                "similarity",
                "minutes_played",
                "matches",
                "imputed_dimensions",
            ]
        ],
        width="stretch",
        hide_index=True,
    )
    # Mandatory on every similarity result (D-032), so it is printed from the
    # payload rather than retyped here: one wording, defined server-side.
    st.info(payload["similarity_note"])


def _report_tab(player_id: int, comp: str) -> None:
    """Day 14's report, rendered from the same markdown `make report` writes.

    The commentary is a checkbox and it is off by default. Two reasons, in
    order: the evidence report is free and deterministic, and the one thing
    this page has to make visible is that the numbers do not depend on the
    model being reachable.
    """
    columns = st.columns([1, 1, 2])
    count = columns[0].slider("Benzer oyuncu", 3, 15, 5, key="report-n")
    narrative = columns[1].checkbox(
        "Yorum metni ekle",
        value=False,
        help="Bir LLM çağrısı harcar. Sayılar her durumda araçlardan gelir.",
        key="report-narrative",
    )
    if not st.button("Rapor üret", key="report-run"):
        return

    with st.spinner("Rapor kuruluyor..."):
        try:
            payload = client.get_report(
                player_id, comp, SEASON, n_similar=count, narrative=narrative
            )
        except client.ApiError as exc:
            st.error(str(exc))
            return

    report = ScoutingReport.model_validate(payload)
    if report.narrative_unsupported_numbers:
        # The loudest element on the page, by design: a number in the prose
        # that no tool produced is the one failure this project treats as
        # disqualifying, and a caption would let the reader trust the
        # paragraph they just read.
        st.error(
            "Sayısal doğrulama başarısız — anlatıdaki şu sayılar hiçbir araç "
            f"çıktısında yok: {', '.join(report.narrative_unsupported_numbers)}"
        )
    if report.sample_warning:
        st.warning(report.sample_warning)

    markdown = render_markdown(report)
    st.download_button(
        "Markdown indir",
        data=markdown,
        file_name=f"scouting_{report.player_id}_{report.comp}_{report.season}.md",
        mime="text/markdown",
        key="report-download",
    )
    st.markdown(markdown)


def _sql_tab() -> None:
    question = st.text_input(
        "Soru",
        placeholder="Premier League'de en çok asist yapan 5 oyuncu",
        key="sql-question",
    )
    if not st.button("Sorgula", key="sql-run") or not question.strip():
        return
    with st.spinner("SQL üretiliyor ve koşuluyor..."):
        try:
            payload = client.ask_sql(question)
        except client.ApiError as exc:
            st.error(str(exc))
            return
    st.caption(
        f"{payload['model']} · {payload['elapsed_s']:.1f} sn · "
        f"{payload['row_count']} satır (limit {payload['row_limit']}) · "
        f"{payload['repairs_used']} onarım"
    )
    # The query is shown, always: a number whose derivation is hidden cannot
    # be checked, and checking is the point.
    st.code(payload["sql"], language="sql")
    st.dataframe(
        pd.DataFrame(payload["rows"], columns=payload["columns"]),
        width="stretch",
        hide_index=True,
    )


def _kb_tab() -> None:
    question = st.text_input(
        "Metodoloji sorusu",
        placeholder="Yüzdelikler nasıl hesaplanıyor?",
        key="kb-question",
    )
    mode = st.radio(
        "Mod",
        ["hybrid_rerank", "hybrid", "dense"],
        horizontal=True,
        help="hybrid_rerank susmayı güvenilir yapan tek mod (~14 sn, CPU). dense ~0,3 sn.",
        key="kb-mode",
    )
    if not st.button("Ara", key="kb-run") or not question.strip():
        return
    with st.spinner("Korpus aranıyor..."):
        try:
            payload = client.ask_kb(question, mode=mode)
        except client.ApiError as exc:
            st.error(str(exc))
            return

    if payload["abstained"]:
        # Abstaining is the measured, correct behaviour for an out-of-corpus
        # question, so it is shown as information and not as an error.
        st.info(payload["abstain_reason"])
        return
    for position, passage in enumerate(payload["passages"], start=1):
        with st.expander(f"[{position}] {passage['title']} — {passage['source']}"):
            st.caption(f"konu: {passage['topic']} · chunk {passage['chunk_index']}")
            st.markdown(passage["content"])


def _agent_tab() -> None:
    """The agent page shows the trace above the answer, not below it.

    The project rule is that every number comes from a tool. On screen that
    rule is only visible if the tool calls are there to look at, so they are
    rendered first and expanded by default rather than hidden behind a
    "details" toggle.
    """
    question = st.text_input(
        "Soru",
        placeholder="Rodri ne tür bir orta saha? Benzerleri kimler?",
        key="agent-question",
    )
    st.caption(
        "Ajan araçları kendisi seçer: sql_query · player_profile · "
        "similar_players · methodology_search. Sayılar araçlardan gelir, "
        "modelden değil."
    )
    if not st.button("Sor", key="agent-run") or not question.strip():
        return
    with st.spinner("Ajan araçları çağırıyor... (birkaç dakika sürebilir)"):
        try:
            payload = client.ask_agent(question)
        except client.ApiError as exc:
            st.error(str(exc))
            return

    st.caption(
        f"{payload['model']} · {payload['elapsed_s']:.1f} sn · "
        f"{payload['steps_used']}/{payload['max_steps']} tur · "
        f"{len(payload['tool_calls'])} araç çağrısı · "
        f"{payload['prompt_tokens']}+{payload['completion_tokens']} token"
    )
    if payload.get("dropped_parameters"):
        st.caption(f"düşürülen parametreler: {', '.join(payload['dropped_parameters'])}")

    for record in payload["tool_calls"]:
        label = f"{record['step']}. {record['name']} — {record['elapsed_s']:.1f} sn"
        with st.expander(label, expanded=not record["ok"]):
            st.json(record["arguments"])
            if record["ok"]:
                st.code(record["result"], language="json")
            else:
                # Shown verbatim: "below the 900-minute threshold" is the
                # answer to the question, not a glitch to be summarised away.
                st.warning(record["error"])

    st.markdown(payload["answer"])


def password_ok(given: str, expected: str) -> bool:
    """Constant-time, and on bytes: `compare_digest` raises on non-ASCII text."""
    return compare_digest(given.encode("utf-8"), expected.encode("utf-8"))


def _signed_in() -> bool:
    """Ask for `DEMO_PASSWORD` when one is set (the public demo, D-051).

    This page attaches the shared API key to every request it makes, so on a
    public link whoever can use the page can spend the owner's LLM budget.
    """
    load_env()
    expected = os.environ.get(PASSWORD_ENV, "")
    if not expected or st.session_state.get("signed-in"):
        return True
    with st.form("demo-login-form"):
        given = st.text_input("Demo parolası", type="password", key="demo-password")
        submitted = st.form_submit_button("Giriş", key="demo-login")
    if submitted and password_ok(given, expected):
        st.session_state["signed-in"] = True
        st.rerun()
    if submitted:
        st.error("Parola yanlış.")
    st.caption(ATTRIBUTION)
    return False


def main() -> None:
    st.set_page_config(page_title="Football Intelligence AI", layout="wide")
    st.title("Football Intelligence AI")
    if not _signed_in():
        return

    with st.sidebar:
        st.header("Oyuncu")
        comp = st.selectbox("Lig", list(COMPS), format_func=lambda code: COMPS[code], key="comp")
        # Widgets carry explicit keys so the headless AppTest can address them by
        # key: positional order in that API is not the order on screen.
        query = st.text_input("Ad ara", value="", placeholder="en az 2 harf", key="player-search")
        selected: dict | None = None
        if len(query.strip()) >= 2:
            try:
                hits = client.search_players(query.strip(), comp=comp)
            except client.ApiError as exc:
                st.error(str(exc))
                hits = []
            if not hits:
                st.caption("Eşleşme yok.")
            else:
                labels = {
                    f"{hit['player']} — {hit['teams']} ({hit['minutes_played']} dk)": hit
                    for hit in hits
                }
                selected = labels[st.selectbox("Sonuçlar", list(labels), key="player-pick")]
        st.divider()
        try:
            status = client.health()
            st.caption(
                f"API: {status['status']} · {status['corpus_chunks']} chunk · "
                f"{status['vectors']} vektör"
            )
        except client.ApiError as exc:
            st.caption(f"API: {exc}")

    agent_tab, profile_tab, report_tab, xg_tab, similar_tab, sql_tab, kb_tab = st.tabs(
        ["Ajan", "Profil", "Rapor", "xG", "Benzer oyuncular", "Soru → SQL", "Metodoloji"]
    )
    with agent_tab:
        _agent_tab()
    with profile_tab:
        if selected:
            _profile_tab(selected["player_id"], selected["comp"])
        else:
            st.info("Soldan bir oyuncu seçin.")
    with report_tab:
        if selected:
            _report_tab(selected["player_id"], selected["comp"])
        else:
            st.info("Soldan bir oyuncu seçin.")
    with xg_tab:
        if selected:
            _xg_tab(selected["player_id"], selected["comp"])
        else:
            st.info("Soldan bir oyuncu seçin.")
    with similar_tab:
        if selected:
            _similar_tab(selected["player_id"], selected["comp"])
        else:
            st.info("Soldan bir oyuncu seçin.")
    with sql_tab:
        _sql_tab()
    with kb_tab:
        _kb_tab()

    st.divider()
    st.caption(ATTRIBUTION)


if __name__ == "__main__":
    # Streamlit runs the script as `__main__`, so the guard does not stop the
    # page - it stops `import football_ai.ui.app` from rendering one, which is
    # what lets the pure helpers above be unit-tested.
    main()
