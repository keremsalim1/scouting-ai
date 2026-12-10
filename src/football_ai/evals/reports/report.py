"""Aggregate the suite into three rates, each printed with its denominator.

Three numbers, three denominators, and they are different on purpose:

* numeric accuracy counts **cells** (~70 per report), because one wrong
  percentile in seventy numbers is not the same failure as thirty wrong ones.
* mandatory fields counts **reports**, because the standard is a property of
  a document: a report missing its attribution is not 97% compliant.
* faithfulness counts **claims**, because a narrative's unit of truth is the
  sentence, not the file.

Unverified cells are reported separately and never counted as passes. Day 6
set that rule for the three cases that drop out of a text-to-SQL denominator,
and the reason is the same: a cell that could not be checked tells you
nothing about the system, and folding it into either column invents evidence.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass

from football_ai.evals.reports.goldset import GoldSet
from football_ai.evals.reports.runner import SubjectResult, SuiteResult
from football_ai.pricing import as_of, cost_usd


@dataclass(frozen=True)
class Rate:
    """A proportion that refuses to be quoted without its denominator."""

    hits: int
    total: int

    @property
    def value(self) -> float | None:
        return self.hits / self.total if self.total else None

    def __str__(self) -> str:
        if self.total == 0:
            return "ölçülmedi (0)"
        return f"{self.value:.1%} ({self.hits}/{self.total})"


@dataclass(frozen=True)
class Scores:
    numeric: Rate
    mandatory: Rate
    faithfulness: Rate
    unverified_cells: int
    narrative_numbers: Rate
    prohibited_claims: int
    direction_failures: int
    sample_honesty: Rate
    judged_reports: int
    narrative_errors: int


def scores(suite: SuiteResult) -> Scores:
    cells_total = sum(result.verification.total for result in suite.results)
    cells_ok = sum(result.verification.correct for result in suite.results)
    unverified = sum(len(result.verification.unverified) for result in suite.results)

    judged = [result for result in suite.results if result.narrative_score is not None]
    claims_total = sum(result.narrative_score.verdict.total for result in judged)  # type: ignore[union-attr]
    claims_ok = sum(result.narrative_score.verdict.supported for result in judged)  # type: ignore[union-attr]
    clean_numbers = sum(
        1
        for result in judged
        if not result.narrative_score.unsupported_numbers  # type: ignore[union-attr]
    )
    honest = sum(1 for result in judged if result.narrative_score.verdict.sample_honest)  # type: ignore[union-attr]

    return Scores(
        numeric=Rate(cells_ok, cells_total),
        mandatory=Rate(sum(1 for r in suite.results if r.mandatory_ok), len(suite.results)),
        faithfulness=Rate(claims_ok, claims_total),
        unverified_cells=unverified,
        narrative_numbers=Rate(clean_numbers, len(judged)),
        prohibited_claims=sum(
            len(result.narrative_score.verdict.prohibited_claims)
            for result in judged  # type: ignore[union-attr]
        ),
        direction_failures=sum(
            1
            for result in judged
            if not result.narrative_score.verdict.percentile_direction_ok  # type: ignore[union-attr]
        ),
        sample_honesty=Rate(honest, len(judged)),
        judged_reports=len(judged),
        narrative_errors=sum(1 for result in suite.results if result.narrative_error),
    )


def gate(suite: SuiteResult) -> tuple[bool, list[str]]:
    """The plan's three criteria. Faithfulness is skipped, never assumed."""
    measured = scores(suite)
    reasons: list[str] = []
    passed = True

    numeric = measured.numeric.value
    if numeric is None:
        passed = False
        reasons.append("sayısal doğruluk ölçülmedi: hiç hücre doğrulanmadı")
    elif numeric < suite.thresholds_numeric:
        passed = False
        reasons.append(f"sayısal doğruluk {measured.numeric} < eşik {suite.thresholds_numeric:.0%}")

    mandatory = measured.mandatory.value
    if mandatory is None:
        passed = False
        reasons.append("zorunlu alanlar ölçülmedi: hiç rapor kurulmadı")
    elif mandatory < suite.thresholds_mandatory:
        passed = False
        reasons.append(
            f"zorunlu alanlar {measured.mandatory} < eşik {suite.thresholds_mandatory:.0%}"
        )

    faithfulness = measured.faithfulness.value
    if faithfulness is None:
        # Not a failure and not a pass: an unmeasured criterion is reported as
        # unmeasured, so a run without a key cannot be read as a green run.
        reasons.append("faithfulness ölçülmedi (anlatı üretilmedi) - kriter açık kaldı")
    elif faithfulness < suite.thresholds_faithfulness:
        passed = False
        reasons.append(
            f"faithfulness {measured.faithfulness} < eşik {suite.thresholds_faithfulness:.2f}"
        )

    if suite.attempted != suite.total_subjects:
        reasons.append(f"{suite.attempted}/{suite.total_subjects} özne işlendi; ölçüm kısmi")
    return passed, reasons


@dataclass(frozen=True)
class Resources:
    median_s: float | None
    p95_s: float | None
    max_s: float | None
    prompt_tokens: int
    completion_tokens: int
    cost: float | None
    price_as_of: str | None


def resources(suite: SuiteResult) -> Resources:
    durations = sorted(result.elapsed_s for result in suite.results)
    cost = None
    price_date = None
    if suite.model and (suite.prompt_tokens or suite.completion_tokens):
        cost = cost_usd(suite.model, suite.prompt_tokens, suite.completion_tokens)
        price_date = as_of()
    return Resources(
        median_s=statistics.median(durations) if durations else None,
        p95_s=(
            durations[min(len(durations) - 1, round(0.95 * (len(durations) - 1)))]
            if durations
            else None
        ),
        max_s=durations[-1] if durations else None,
        prompt_tokens=suite.prompt_tokens,
        completion_tokens=suite.completion_tokens,
        cost=cost,
        price_as_of=price_date,
    )


def _subject_row(result: SubjectResult) -> str:
    verification = result.verification
    faith = "—"
    if result.narrative_score is not None and result.narrative_score.faithfulness is not None:
        score = result.narrative_score
        faith = f"{score.faithfulness:.2f} ({score.verdict.supported}/{score.verdict.total})"
    return (
        f"| `{result.subject.id}` | {result.report.player} | {result.report.position_group} | "
        f"{result.report.minutes_played} | {'evet' if result.report.qualified else 'HAYIR'} | "
        f"{verification.correct}/{verification.total} | "
        f"{'ok' if result.mandatory_ok else f'{len(result.mandatory_failures)} eksik'} | "
        f"{faith} | {result.elapsed_s:.2f} |"
    )


def to_markdown(suite: SuiteResult, gold: GoldSet) -> str:
    measured = scores(suite)
    used = resources(suite)
    passed, reasons = gate(suite)

    lines = [
        "# Rapor kalitesi ölçümü (Gün 17)",
        "",
        f"Koşu: {suite.generated_at:%Y-%m-%d %H:%M} UTC · sezon {gold.season} · "
        f"{suite.attempted}/{suite.total_subjects} özne · "
        f"model `{suite.model or 'yok (anlatı üretilmedi)'}`",
        "",
        "## Kabul kriterleri",
        "",
        "| Kriter | Ölçüm | Eşik | Durum | Payda |",
        "| --- | --- | --- | --- | --- |",
        f"| Sayısal doğruluk | {measured.numeric} | {suite.thresholds_numeric:.0%} | "
        f"{_verdict(measured.numeric.value, suite.thresholds_numeric)} | hücre |",
        f"| Zorunlu alanlar | {measured.mandatory} | {suite.thresholds_mandatory:.0%} | "
        f"{_verdict(measured.mandatory.value, suite.thresholds_mandatory)} | rapor |",
        f"| Faithfulness | {measured.faithfulness} | {suite.thresholds_faithfulness:.2f} | "
        f"{_verdict(measured.faithfulness.value, suite.thresholds_faithfulness)} | iddia |",
        "",
        f"**Sonuç: {'GEÇTİ' if passed else 'GEÇMEDİ'}**",
        "",
    ]
    if reasons:
        lines += [f"- {reason}" for reason in reasons] + [""]

    lines += [
        "## Eşiksiz raporlananlar",
        "",
        f"- Doğrulanmayan hücre: **{measured.unverified_cells}** "
        "(benzerlik skorları ve eşik altı grup büyüklükleri; paydaya girmez)",
        f"- Anlatısında dayanaksız sayı olmayan rapor: **{measured.narrative_numbers}** "
        "(deterministik denetim, LLM'siz)",
        "- Yasak iddia (transfer, tahmin, yaş/sakatlık/mentalite): "
        f"**{measured.prohibited_claims}**",
        f"- Yüzdelik yönünü ters okuyan rapor: **{measured.direction_failures}**",
        f"- Örneklemi dürüst anlatan rapor: **{measured.sample_honesty}**",
        f"- Anlatı/hakem hatası: **{measured.narrative_errors}**",
        "",
        "## Özneler",
        "",
        "| Özne | Oyuncu | Poz. | Dakika | Eşik üstü | Doğru hücre | Zorunlu alanlar | "
        "Faithfulness | Süre (sn) |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    lines += [_subject_row(result) for result in suite.results]

    failures = [(result, cell) for result in suite.results for cell in result.verification.failures]
    lines += ["", "## Yanlış hücreler", ""]
    if failures:
        lines += ["| Özne | Hücre | Raporda | Beklenen |", "| --- | --- | --- | --- |"]
        lines += [
            f"| `{result.subject.id}` | `{cell.name}` | {cell.reported!r} | {cell.expected!r} |"
            for result, cell in failures
        ]
    else:
        lines.append(
            "Yok: doğrulanan her hücre ham maç satırlarından yeniden türetilen değerle uyuştu."
        )

    missing = [(result, check) for result in suite.results for check in result.mandatory_failures]
    lines += ["", "## Eksik zorunlu alanlar", ""]
    if missing:
        lines += ["| Özne | Alan | Sorun |", "| --- | --- | --- |"]
        lines += [
            f"| `{result.subject.id}` | `{check.name}` | {check.detail} |"
            for result, check in missing
        ]
    else:
        lines.append("Yok.")

    judged = [result for result in suite.results if result.narrative_score is not None]
    lines += ["", "## Desteklenmeyen ve çelişen iddialar", ""]
    rows = [
        (result, claim)
        for result in judged
        for claim in result.narrative_score.verdict.unsupported  # type: ignore[union-attr]
        + result.narrative_score.verdict.contradicted  # type: ignore[union-attr]
    ]
    if rows:
        lines += ["| Özne | Karar | İddia | Hakem gerekçesi |", "| --- | --- | --- | --- |"]
        lines += [
            f"| `{result.subject.id}` | {claim.verdict} | {claim.claim} | {claim.reason} |"
            for result, claim in rows
        ]
    elif judged:
        lines.append("Yok: hakem her iddiayı kanıt kümesinde buldu.")
    else:
        lines.append("Anlatı üretilmedi, bu yüzden ölçülmedi.")

    # Quoted, not counted. A prohibited claim is a sentence someone has to
    # read and remove; a number on its own sends the reader hunting for it.
    prohibited = [
        (result, claim)
        for result in judged
        for claim in result.narrative_score.verdict.prohibited_claims  # type: ignore[union-attr]
    ]
    lines += ["", "## Yasak iddialar", ""]
    if prohibited:
        lines += ["| Özne | Cümle |", "| --- | --- |"]
        lines += [f"| `{result.subject.id}` | {claim} |" for result, claim in prohibited]
    elif judged:
        lines.append(
            "Yok: transfer tavsiyesi, tahmin, yaş/sözleşme/sakatlık/mentalite iddiası yok."
        )
    else:
        lines.append("Anlatı üretilmedi, bu yüzden ölçülmedi.")

    lines += [
        "",
        "## Kaynak kullanımı",
        "",
        f"- Duvar saati: {suite.wall_clock_s:.1f} sn · ham veri sorgusu: {suite.raw_queries} "
        "(pozisyon grubu başına bir kez)",
        f"- Rapor süresi: ortanca {_seconds(used.median_s)} · p95 {_seconds(used.p95_s)} · "
        f"en yavaş {_seconds(used.max_s)}",
        f"- Anlatı: {suite.narratives_written} üretildi, {suite.narratives_cached} önbellekten"
        f" · hakem kararı: {suite.verdicts_written} üretildi, "
        f"{suite.verdicts_cached} önbellekten",
        f"- Token: {used.prompt_tokens:,} giriş + {used.completion_tokens:,} çıkış".replace(
            ",", " "
        ),
        f"- Maliyet: {f'${used.cost:.4f}' if used.cost is not None else '$0 (model çağrısı yok)'}"
        + (f" (fiyat tablosu {used.price_as_of})" if used.price_as_of else ""),
    ]
    if suite.dropped_parameters:
        lines.append(f"- Düşürülen parametre: {sorted(set(suite.dropped_parameters))}")
    if suite.stopped:
        lines.append(f"- Erken durdu: {suite.stopped}")

    lines += [
        "",
        "## Yöntem",
        "",
        "- **Sayısal doğruluk** raporun okuduğu view zincirini kullanmaz: her hücre "
        "`player_match_stats` ham satırlarından Python'da toplanıp `config/metrics.yaml`'ın "
        "**beyan ettiği formülle** yeniden hesaplanır. Yüzdelikler aynı yolla kurulan "
        "popülasyon üzerinde `(altındakiler + 0,5 × berabereler) / n` ile türetilir.",
        "- **Benzerlik skorları yeniden sıralanmaz** (D-041): popülasyonu saymak serbest, "
        "sıralamak yasak. Benzer oyuncuların dakikası ve geniş havuzu doğrulanır, skoru değil.",
        "- **Zorunlu alanlar render edilmiş markdown üzerinde** kontrol edilir; şema "
        "doğrulayıcısı (Gün 14) nesneyi zaten eksik kurulamaz yapıyor, buradaki kontrol "
        "ekrana ulaşıp ulaşmadığıdır.",
        "- **Faithfulness iddia bazında** ve hakemin yanında LLM'siz sayı denetimi raporlanır; "
        "hakem uydurma bir sayıyı 'desteklenmiş' sayarsa deterministik oran onunla açıkça "
        "çelişir.",
        "",
        "Veri: **openplay (Noah Bair)**, CC-BY 4.0.",
        "",
    ]
    return "\n".join(lines)


def _verdict(value: float | None, threshold: float) -> str:
    if value is None:
        return "ölçülmedi"
    return "geçti" if value >= threshold else "GEÇMEDİ"


def _seconds(value: float | None) -> str:
    return "—" if value is None else f"{value:.2f} sn"
