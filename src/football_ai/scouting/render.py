"""`ScoutingReport` -> markdown. Pure, so it is testable and diffable.

Why a renderer and not f-strings in the Streamlit page: the same report is
read on screen, written to `reports/` by `make report`, and will be graded by
day 17's rubric judge. Three renderings would be three report standards, and
the one that drifts is the one nobody is looking at.

Two layout rules that are not cosmetic:

* **A percentile never appears without its comparison group size.** They are
  columns of the same row, so a copy-paste of the table carries both. This is
  the one thing CLAUDE.md requires of every reported percentile and the
  easiest to lose in formatting.
* **The numeric audit prints before the prose, not after.** If the narrative
  contains a number no tool produced, that is the most important sentence on
  the page; putting it in a footnote would make the reader trust the
  paragraph they just read.
"""

from __future__ import annotations

from football_ai.scouting.report import ReportMetric, ScoutingReport

_UNIT_SUFFIX = {"per90": "/90", "percent": "%", "ratio": "", "count": ""}


def _number(value: float | None, *, places: int = 2) -> str:
    """Turkish decimal comma, fixed places, em dash for absent.

    An absent value is printed as a dash rather than 0: day 4 returns NULL
    for a zero denominator, and "0,00 npxG/şut" claims the player shoots
    without ever scoring from his chances, which is a different statement
    from "he has taken no shots".
    """
    if value is None:
        return "—"
    return f"{value:,.{places}f}".replace(",", " ").replace(".", ",")


def _metric_row(metric: ReportMetric) -> str:
    suffix = _UNIT_SUFFIX.get(metric.unit, "")
    percentile = _number(metric.percentile, places=0)
    scope = metric.comparison_comp or metric.comparison_scope
    padj = _number(metric.possession_adjusted_value) if metric.possession_adjusted_value else ""
    arrow = "↑" if metric.higher_is_better else "↓"
    return (
        f"| {metric.label} {arrow} | {_number(metric.value)}{suffix} | {percentile} | "
        f"{metric.comparison_group_size} | {scope} | {padj} |"
    )


def render_markdown(report: ScoutingReport) -> str:
    lines: list[str] = [
        f"# Scouting raporu — {report.player}",
        "",
        f"**{report.teams}** · {report.comp_name} · {report.season_label} · "
        f"pozisyon grubu **{report.position_group}** ({report.position_group_broad})",
        "",
        f"- Dakika: **{report.minutes_played}** · Maç: **{report.matches}**",
        f"- Yüzdelik eşiği: {report.min_minutes_threshold} dakika "
        f"({'eşiğin üstünde' if report.qualified else 'eşiğin ALTINDA'})",
        f"- Pozisyon kaynağı: {report.position_source}"
        + (
            f" (pay {_number(report.position_share * 100, places=0)}%)"
            if report.position_share is not None
            else ""
        ),
    ]
    if report.avg_opponent_possession_pct is not None:
        lines.append(
            f"- Rakip possession ortalaması: "
            f"{_number(report.avg_opponent_possession_pct, places=1)}% "
            "(savunma metrikleri bununla düzeltilir)"
        )
    if report.possession_adjustment_note:
        lines.append(f"- {report.possession_adjustment_note}")
    if report.sample_warning:
        lines += ["", f"> ⚠️ **Örneklem uyarısı.** {report.sample_warning}"]

    if report.narrative_unsupported_numbers:
        # Printed above the narrative on purpose: see the module docstring.
        tokens = ", ".join(report.narrative_unsupported_numbers)
        lines += [
            "",
            "> 🚨 **Sayısal doğrulama başarısız.** Anlatıdaki şu sayılar hiçbir "
            f"araç çıktısında bulunamadı: {tokens}. Bu rapordaki yorum metni "
            "doğrulanmamıştır.",
        ]

    if report.narrative is not None:
        lines += [
            "",
            "## Değerlendirme",
            "",
            report.narrative.summary,
            "",
            "**Rol.** " + report.narrative.role,
        ]
        if report.narrative.strengths:
            lines += ["", "**Güçlü yönler**", ""]
            lines += [f"- {item}" for item in report.narrative.strengths]
        if report.narrative.weaknesses:
            lines += ["", "**Zayıf yönler**", ""]
            lines += [f"- {item}" for item in report.narrative.weaknesses]
        if report.narrative.sample_comment:
            lines += ["", f"*{report.narrative.sample_comment}*"]
        if report.narrative.model:
            lines += [
                "",
                f"<sup>Yorum metni: {report.narrative.model}. "
                "Tüm sayılar araç çıktısından gelir.</sup>",
            ]

    lines += ["", "## Metrikler", ""]
    for category in report.categories:
        if not category.metrics:
            continue
        score = _number(category.score, places=0)
        lines += [
            f"### {category.label} ({category.category}) — kategori skoru {score}",
            "",
            "| Metrik | Değer | Yüzdelik | Grup n | Karşılaştırma | PAdj |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        lines += [_metric_row(metric) for metric in category.metrics]
        lines.append("")

    lines += ["## xG değerlendirmesi", ""]
    if report.xg.applicable:
        lines += [
            "| Metrik | Değer | Yüzdelik | Grup n |",
            "| --- | --- | --- | --- |",
        ]
        lines += [
            f"| {metric.label} | {_number(metric.value)}"
            f"{_UNIT_SUFFIX.get(metric.unit, '')} | "
            f"{_number(metric.percentile, places=0)} | {metric.comparison_group_size} |"
            for metric in report.xg.metrics
        ]
        simulation = report.xg.simulation
        if simulation is not None:
            # The simulation goes above the regression note, not below it: the
            # note is the general claim and these are this player's numbers
            # for it, and a reader who stops after the first paragraph should
            # have met the probability already.
            # The thousands separator is substituted on the number alone. The
            # first version ran `.replace(",", ".")` over the whole sentence
            # and turned the comma between its two clauses into a full stop.
            runs = f"{simulation.n_simulations:,}".replace(",", ".")
            lines += [
                "",
                f"**Şut simülasyonu** — {simulation.shots_simulated} penaltı dışı şut, "
                f"{runs} sezon tekrarı",
                "",
                "| Ortalama gol | xG toplamı | %5 | Medyan | %95 | Gerçekleşen | "
                "P(≥ gerçekleşen) |",
                "| --- | --- | --- | --- | --- | --- | --- |",
                f"| {_number(simulation.mean_goals)} | {_number(simulation.xg_total)} | "
                f"{_number(simulation.p05, places=0)} | {_number(simulation.p50, places=0)} | "
                f"{_number(simulation.p95, places=0)} | {simulation.actual_goals} | "
                f"%{_number(simulation.prob_at_least_actual * 100, places=1)} |",
                "",
                f"> {simulation.independence_note}",
            ]
        elif report.xg.simulation_unavailable_reason:
            lines += ["", f"Şut simülasyonu yapılamadı: {report.xg.simulation_unavailable_reason}"]
        lines += ["", f"> {report.xg.regression_note}"]
    else:
        lines.append(f"Uygulanmadı: {report.xg.reason}")

    lines += ["", "## Benzer profiller", ""]
    if report.similarity.profiles:
        lines += [
            f"Havuz: {report.similarity.comparison_pool_size} oyuncu · "
            f"ağırlıklandırma `{report.similarity.weighting}` · "
            f"{report.similarity.metric_count} boyut",
            "",
            "| # | Oyuncu | Takım | Lig | Poz. | Benzerlik | Dakika | Imputed |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
        lines += [
            f"| {profile.rank} | {profile.player} | {profile.teams} | {profile.comp} | "
            f"{profile.position_group} | {_number(profile.similarity, places=3)} | "
            f"{profile.minutes_played} | {profile.imputed_dimensions} |"
            for profile in report.similarity.profiles
        ]
        lines += ["", f"> **{report.similarity.note}**"]
    else:
        lines.append(f"Yok: {report.similarity.unavailable_reason}")

    lines += ["", "## Veri kapsamı", ""]
    if report.coverage.checks:
        stamp = (
            f"{report.coverage.run_at:%Y-%m-%d %H:%M} UTC"
            if report.coverage.run_at is not None
            else "zaman damgası yok"
        )
        lines += [
            f"Doğrulama koşusu: {stamp} · veri sürümü `{report.coverage.data_tag}`",
            "",
            "| Kontrol | Değer | Hedef | Kritik eşik | Durum |",
            "| --- | --- | --- | --- | --- |",
        ]
        lines += [
            f"| {check.metric} | {_number(check.value)} | {_number(check.target)} | "
            f"{_number(check.critical_floor)} | {check.status} |"
            for check in report.coverage.checks
        ]
        if report.coverage.disabled_features:
            lines += [
                "",
                "Kapatılmış özellikler: " + ", ".join(report.coverage.disabled_features),
            ]
    else:
        lines.append(report.coverage.note or "—")

    # Every metric printed above, including the xG ones a defender's radar
    # does not carry: a number in a table whose definition is missing from the
    # glossary is a number the reader has to take on trust.
    lines += ["", "## Metrik tanımları", ""]
    seen: set[str] = set()
    for metric in [*report.metrics, *report.xg.metrics]:
        if metric.key in seen:
            continue
        seen.add(metric.key)
        lines.append(
            f"- **{metric.label}** (`{metric.key}`): {metric.definition} Formül: `{metric.formula}`"
        )

    lines += ["", "## Sınırlamalar", ""]
    lines += [f"- {item}" for item in report.limitations]

    lines += [
        "",
        "---",
        "",
        f"Veri: **{report.data_attribution}**, CC-BY 4.0. "
        f"Üretildi: {report.generated_at:%Y-%m-%d %H:%M} UTC.",
        "",
    ]
    return "\n".join(lines)
