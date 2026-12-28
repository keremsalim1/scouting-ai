"""Aggregate the suite and render it.

Three rates, never one, and each printed with the count behind it. Day 11's
rule applies unchanged: in a 30-task suite one task is 3.3 points, so a
difference of one task between two runs is not a difference in quality, and a
percentage without its denominator invites reading it as one.

Steps, latency and cost are part of the acceptance criteria rather than
decoration. Latency is read from each run's own `elapsed_s`, not from the
suite's wall clock: a re-graded suite reads cached runs in milliseconds, and
reporting that as the agent's latency would be a lie that gets faster every
time you fix the judge.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass

from football_ai.evals.agent.goldset import CATEGORIES, GoldSet
from football_ai.evals.agent.runner import SuiteResult
from football_ai.pricing import as_of, cost_usd

CATEGORY_LABELS = {
    "sql": "Veritabanı",
    "profile": "Profil",
    "similarity": "Benzerlik",
    "xg": "xG",
    "methodology": "Metodoloji",
    "chart": "Grafik",
    "routing": "Yönlendirme",
    "refusal": "Ret / kapsam",
}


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
            return "ölçülmedi (0 görev)"
        return f"{self.value:.1%} ({self.hits}/{self.total})"


@dataclass(frozen=True)
class Scores:
    tool_choice: Rate
    task_success: Rate
    grounded: Rate
    both: Rate


def scores(suite: SuiteResult) -> Scores:
    total = len(suite.scores)
    return Scores(
        tool_choice=Rate(sum(1 for s in suite.scores if s.tool_choice), total),
        task_success=Rate(sum(1 for s in suite.scores if s.task_success), total),
        grounded=Rate(sum(1 for s in suite.scores if s.grounded), total),
        both=Rate(sum(1 for s in suite.scores if s.passed), total),
    )


def by_category(suite: SuiteResult) -> dict[str, Scores]:
    grouped: dict[str, Scores] = {}
    for category in CATEGORIES:
        subset = [s for s in suite.scores if s.task.category == category]
        if not subset:
            continue
        total = len(subset)
        grouped[category] = Scores(
            tool_choice=Rate(sum(1 for s in subset if s.tool_choice), total),
            task_success=Rate(sum(1 for s in subset if s.task_success), total),
            grounded=Rate(sum(1 for s in subset if s.grounded), total),
            both=Rate(sum(1 for s in subset if s.passed), total),
        )
    return grouped


@dataclass(frozen=True)
class Resources:
    prompt_tokens: int
    completion_tokens: int
    cost: float | None
    median_s: float | None
    p95_s: float | None
    max_s: float | None
    mean_steps: float | None
    max_steps: int | None
    step_limit_hits: int


def _percentile(values: list[float], share: float) -> float:
    """Nearest-rank percentile. At n=30 interpolation implies precision we do not have."""
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(share * (len(ordered) - 1))))
    return ordered[index]


def resources(suite: SuiteResult) -> Resources:
    runs = [s.run for s in suite.scores]
    prompt = sum(run.prompt_tokens for run in runs)
    completion = sum(run.completion_tokens for run in runs)
    latencies = [run.elapsed_s for run in runs]
    steps = [run.steps_used for run in runs]
    return Resources(
        prompt_tokens=prompt,
        completion_tokens=completion,
        cost=cost_usd(suite.model, prompt, completion),
        median_s=statistics.median(latencies) if latencies else None,
        p95_s=_percentile(latencies, 0.95) if latencies else None,
        max_s=max(latencies) if latencies else None,
        mean_steps=statistics.mean(steps) if steps else None,
        max_steps=max(steps) if steps else None,
        step_limit_hits=sum(1 for run in runs if run.status == "step_limit"),
    )


def gate(suite: SuiteResult) -> tuple[bool, list[str]]:
    """Does this run clear the plan's two bars?

    Grounding is not here on purpose. It is a new measurement with no
    acceptance number behind it in the plan, and day 17 is the day that turns
    it into a rate with a threshold. Gating on a bar nobody set would be
    inventing a criterion.
    """
    measured = scores(suite)
    reasons: list[str] = []
    if measured.tool_choice.value is None or measured.task_success.value is None:
        return False, ["hiçbir görev puanlanmadı"]
    if measured.tool_choice.value < suite.thresholds_tool_choice:
        reasons.append(
            f"araç seçimi {measured.tool_choice} < eşik {suite.thresholds_tool_choice:.0%}"
        )
    if measured.task_success.value < suite.thresholds_task_success:
        reasons.append(
            f"görev başarısı {measured.task_success} < eşik {suite.thresholds_task_success:.0%}"
        )
    if suite.attempted < suite.total_tasks:
        reasons.append(
            f"{suite.total_tasks} görevin {suite.attempted}'i puanlandı; "
            "eksik koşu kabul kriterini ölçmez"
        )
    if suite.infra_errors:
        reasons.append(f"modelden cevap gelmedi, puanlanmadı: {', '.join(suite.infra_errors)}")
    return not reasons, reasons


def to_markdown(suite: SuiteResult, gold: GoldSet, *, tracing: str) -> str:
    measured = scores(suite)
    used = resources(suite)
    passed, reasons = gate(suite)

    lines = [
        "# Ajan değerlendirmesi (Gün 16)",
        "",
        f"- Üretildi: {suite.generated_at.isoformat(timespec='seconds')}",
        f"- Model: `{suite.model}`",
        f"- Görev dosyası: `{gold.path.relative_to(gold.path.parents[2])}` "
        f"({len(gold.tasks)} görev, {len(by_category(suite))} kategori)",
        f"- Puanlanan: {suite.attempted}/{suite.total_tasks} "
        f"(bu çağrıda koşan {suite.executed}, önbellekten okunan {suite.cached})",
        f"- Langfuse izleme: {tracing}",
        "",
        "## Sonuç",
        "",
        f"- **Araç seçimi: {measured.tool_choice}** (eşik {suite.thresholds_tool_choice:.0%})",
        f"- **Görev başarısı: {measured.task_success}** (eşik {suite.thresholds_task_success:.0%})",
        f"- İkisi birlikte: {measured.both}",
        f"- Sayı dayanağı (grounding): {measured.grounded} — **raporlu, eşik yok**; "
        "cevaptaki her sayı bir araç çıktısında var mı",
        "",
        f"- **Kapı: {'GEÇTİ' if passed else 'GEÇMEDİ'}**",
    ]
    for reason in reasons:
        lines.append(f"  - {reason}")
    if suite.stopped:
        lines.append(f"  - **erken durdu:** {suite.stopped}")

    lines += [
        "",
        "## Adım, süre, maliyet",
        "",
        f"- Tur: ortalama {used.mean_steps:.2f}, en çok {used.max_steps} "
        f"(bütçe {suite.scores[0].run.max_steps if suite.scores else '-'}); "
        f"adım sınırına takılan {used.step_limit_hits}"
        if used.mean_steps is not None
        else "- Tur: ölçülmedi",
        f"- Süre: ortanca {used.median_s:.1f} sn, p95 {used.p95_s:.1f} sn, "
        f"en yavaş {used.max_s:.1f} sn (görev başına, araç çağrıları dahil)"
        if used.median_s is not None
        else "- Süre: ölçülmedi",
        f"- Token: girdi {used.prompt_tokens:,}, çıktı {used.completion_tokens:,} "
        "(sağlayıcının kendi sayımı)",
    ]
    if used.cost is None:
        lines.append("- Maliyet: fiyat bilinmiyor — `config/llm_pricing.yaml`'da bu model yok")
    else:
        lines.append(f"- **Maliyet: ${used.cost:.4f}** ({as_of()} fiyatlarıyla)")
    if suite.retries_used:
        lines.append(f"- Sağlayıcı yeniden denemesi: {suite.retries_used}")
    if suite.dropped_parameters:
        lines.append(f"- Düşürülen parametre: {', '.join(suite.dropped_parameters)}")
    if suite.cached:
        lines.append(
            f"- Not: {suite.cached} görev önbellekten okundu. Token, süre ve tur "
            "sayıları **koşunun kendi kaydından** gelir, yani yukarıdaki maliyet "
            "o koşuda gerçekten ödenen tutardır — bu çağrı yeniden puanlama "
            "yaptığı için $0. Yeniden deneme ve düşürülen parametre sayaçları ise "
            "yalnız bu çağrıda koşan görevleri sayar."
        )

    lines += [
        "",
        "## Kategori",
        "",
        "| kategori | görev | araç seçimi | görev başarısı | sayı dayanağı |",
        "| --- | --- | --- | --- | --- |",
    ]
    for category, category_scores in by_category(suite).items():
        label = CATEGORY_LABELS.get(category, category)
        lines.append(
            f"| {label} (`{category}`) | {category_scores.tool_choice.total} | "
            f"{category_scores.tool_choice} | {category_scores.task_success} | "
            f"{category_scores.grounded} |"
        )

    lines += [
        "",
        "## Görevler",
        "",
        "| görev | durum | araçlar | tur | sn | araç seçimi | başarı | sayı |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    mark = {True: "ok", False: "**FAIL**"}
    for task_score in suite.scores:
        run = task_score.run
        tools = ", ".join(dict.fromkeys(run.tools_used)) or "-"
        lines.append(
            f"| `{task_score.task.id}` | {run.status} | {tools} | "
            f"{run.steps_used}/{run.max_steps} | {run.elapsed_s:.1f} | "
            f"{mark[task_score.tool_choice]} | {mark[task_score.task_success]} | "
            f"{mark[task_score.grounded]} |"
        )

    failing = [s for s in suite.scores if not s.passed or not s.grounded]
    lines += ["", "## Başarısızlıklar", ""]
    if not failing:
        lines.append("Yok.")
    for task_score in failing:
        lines += [
            f"### `{task_score.task.id}` ({task_score.task.category})",
            "",
            f"**Soru:** {task_score.task.question}",
            "",
        ]
        if task_score.task.why:
            lines += [f"*Bu görev neyi ölçüyor:* {task_score.task.why}", ""]
        for failure in task_score.tool_failures:
            lines.append(f"- araç seçimi: {failure}")
        for failure in task_score.success_failures:
            lines.append(f"- başarı: {failure}")
        if task_score.unsupported:
            lines.append(f"- dayanaksız sayı: {', '.join(task_score.unsupported)}")
        if task_score.extra_tools:
            lines.append(
                f"- listede olmayan araç da çağrıldı (cezasız): {', '.join(task_score.extra_tools)}"
            )
        answer = (task_score.run.answer or "").strip()
        if answer:
            lines += ["", "**Cevap:**", "", answer, ""]
        else:
            lines += ["", f"**Cevap yok:** {task_score.run.error}", ""]

    lines += [
        "",
        "---",
        "",
        "Veri: openplay (Noah Bair), CC-BY 4.0.",
        "",
        "Araç seçimi ve görev başarısı ayrı puanlanır: doğru aracı seçip veriyi "
        "bulamamak ile yanlış aracı seçip tesadüfen doğru cevaba varmak aynı şey "
        "değildir ve düzeltmeleri de aynı yerde değildir.",
    ]
    return "\n".join(lines) + "\n"
