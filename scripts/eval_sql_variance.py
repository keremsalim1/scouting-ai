"""Run the CI gate's question set N times and report the spread.

Day 20 measured the gate against a deliberately broken prompt: accuracy fell
from 85.7% to 71.4% and the gate still passed, because the threshold is 70% -
inherited from day 6, where it guarded a 40-question set. Raising it needed a
number, and I had exactly one observation of the healthy prompt. Picking 80%
from that single point is what D-041 forbids: inventing a threshold for a
measurement the plan has no number for.

So this script produces the distribution. Same 15 questions, same prompt, N
runs, and three things reported:

* **The spread** (min / median / max), with the run count beside it. At n=3 a
  minimum is not a lower bound, and the report says so rather than implying a
  confidence interval three points cannot support.
* **Which questions flipped.** A spread of one question is only actionable if
  you know whether it is the same question every time (a genuinely marginal
  case) or a different one each run (decode noise). These are different
  conclusions and the mean hides both.
* **The threshold this supports**, computed from the worst observed run minus
  one question's worth of margin - stated as a proposal with its arithmetic,
  not applied automatically. Changing the gate is a decision; this is evidence.

Runs are sequential on purpose: the free tier's quota is per minute and per
day, and three parallel runs would make a 429 look like a regression.
"""

from __future__ import annotations

import argparse
import datetime as dt
import statistics
from pathlib import Path

from football_ai.console import force_utf8
from football_ai.data.db import REPO_ROOT, connect, readonly_dsn
from football_ai.evals.sql import goldset, report
from football_ai.evals.sql.runner import QuestionResult, SuiteResult, run_suite
from football_ai.evals.sql.tracking import log_suite
from football_ai.sql_agent import guard
from football_ai.sql_agent.generate import DEFAULT_MODEL, LiteLLMClient

DEFAULT_OUT = REPO_ROOT / "reports" / "eval_sql_variance.md"


def _progress(result: QuestionResult) -> None:
    verdict = "ok" if result.correct else ("-" if result.correct is None else "WRONG")
    print(f"  {result.id:<18} {verdict}")


def _accuracy(suite: SuiteResult) -> float | None:
    return report.score(suite.results).accuracy


def _verdicts(suite: SuiteResult) -> dict[str, bool | None]:
    return {result.id: result.correct for result in suite.results}


def _flips(suites: list[SuiteResult]) -> dict[str, list[bool | None]]:
    """Per-question verdicts across runs, keeping only the ones that moved."""
    series: dict[str, list[bool | None]] = {}
    for suite in suites:
        for qid, verdict in _verdicts(suite).items():
            series.setdefault(qid, []).append(verdict)
    return {qid: values for qid, values in series.items() if len(set(values)) > 1}


def _markdown(
    suites: list[SuiteResult],
    *,
    model: str,
    label: str,
    question_count: int,
) -> str:
    accuracies = [value for value in (_accuracy(s) for s in suites) if value is not None]
    lines = [
        "# Text-to-SQL kapısı: koşular arası varyans",
        "",
        f"- Model: `{model}`",
        f"- Soru kümesi: CI kapısının {question_count} sorusu (`GATE_QUESTION_IDS`)",
        f"- Koşu: {len(suites)}  ·  puanlanabilen koşu: {len(accuracies)}",
        f"- Etiket: `{label}`",
        f"- Üretildi: {dt.datetime.now(dt.UTC).isoformat(timespec='seconds')}",
        "",
    ]

    if not accuracies:
        lines += [
            "Hiçbir koşu puanlanamadı; varyans **ölçülmedi**. Eşik dokunulmadan kalır.",
            "",
        ]
        return "\n".join(lines)

    lines += [
        "## Koşular",
        "",
        "| # | doğruluk | doğru/puanlanan | süre (sn) | maliyet | not |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for index, suite in enumerate(suites, start=1):
        scores = report.score(suite.results)
        accuracy = scores.accuracy
        cost = report.cost_usd(suite)
        note = []
        if suite.quota_exhausted:
            note.append("kota tükendi")
        if scores.infra_errors:
            note.append(f"{scores.infra_errors} altyapı hatası")
        lines.append(
            f"| {index} "
            f"| {'—' if accuracy is None else f'%{accuracy * 100:.1f}'} "
            f"| {scores.correct}/{scores.scored} "
            f"| {suite.seconds:.1f} "
            f"| {'—' if cost is None else f'${cost:.4f}'} "
            f"| {', '.join(note) or '—'} |"
        )

    worst, best = min(accuracies), max(accuracies)
    median = statistics.median(accuracies)
    scored = report.score(suites[0].results).scored or question_count
    one_question = 1 / scored
    lines += [
        "",
        "## Dağılım",
        "",
        f"- En düşük: **%{worst * 100:.1f}**  ·  ortanca: **%{median * 100:.1f}**  "
        f"·  en yüksek: **%{best * 100:.1f}**  (n={len(accuracies)})",
        f"- Aralık: **{(best - worst) * 100:.1f} puan** "
        f"= {round((best - worst) / one_question)} soru",
        f"- Bir soru bu kümede **{one_question * 100:.1f} puan**.",
        "",
        "n=3'te bir minimum alt sınır değildir. Bu satırlar üç gözlemin kendisidir;",
        "güven aralığı değil, ve eşik önerisi de buna göre okunmalı.",
        "",
    ]

    flips = _flips(suites)
    lines += ["## Koşular arasında değişen sorular", ""]
    if not flips:
        lines += [
            "Yok: her soru her koşuda aynı kararı aldı. Aralığın kaynağı"
            " tek tek sorular değil, hiç değişmemiş olmasıdır.",
            "",
        ]
    else:
        lines += ["| soru | kararlar |", "| --- | --- |"]
        for qid, values in sorted(flips.items()):
            rendered = ", ".join("doğru" if v else ("—" if v is None else "yanlış") for v in values)
            lines.append(f"| `{qid}` | {rendered} |")
        lines += [
            "",
            "Her koşuda aynı sorunun düşmesi ile her koşuda başka bir sorunun"
            " düşmesi iki ayrı teşhistir: birincisi sınırda bir vaka, ikincisi"
            " çözümleme gürültüsü. Ortalama ikisini de gizler.",
            "",
        ]

    proposal = worst - one_question
    lines += [
        "## Eşik önerisi (uygulanmadı)",
        "",
        f"En kötü gözlem %{worst * 100:.1f}, bir soru %{one_question * 100:.1f} puan.",
        f"Bir soruluk pay bırakan eşik: **%{proposal * 100:.1f}**"
        f" (yuvarlanmış: %{round(proposal * 100 / 5) * 5}).",
        "",
        "Bu bir öneridir, otomatik uygulanmaz: kapıyı değiştirmek bir karardır,"
        " bu dosya ise onun kanıtı. Gün 20'nin bozuk prompt ölçümü %71,4 vermişti;"
        " önerilen eşiğin o koşuyu kırmış olup olmayacağı karar notunda yazılmalı.",
        "",
        "Veri atfı: openplay (Noah Bair).",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    force_utf8()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--label", default="gate-variance")
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--max-rows", type=int, default=guard.DEFAULT_LIMIT)
    parser.add_argument("--retries", type=int, default=1)
    parser.add_argument("--no-mlflow", action="store_true")
    args = parser.parse_args(argv)

    if args.runs < 2:
        print("varyans için en az 2 koşu gerekir")
        return 2

    gold = goldset.load()
    questions = gold.select(ids=goldset.GATE_QUESTION_IDS)
    print(f"{args.runs} koşu × {len(questions)} soru, model {args.model}")

    suites: list[SuiteResult] = []
    # One reference cache across every run: the reference queries are the same
    # and the season is frozen, so re-running them would multiply the database
    # work without changing a single verdict.
    reference_cache: dict = {}
    conn = connect(readonly_dsn())
    try:
        for index in range(1, args.runs + 1):
            print(f"\nkoşu {index}/{args.runs}")
            suite = run_suite(
                questions,
                conn=conn,
                client=LiteLLMClient(model=args.model, max_retries=args.retries),
                model=args.model,
                on_result=_progress,
                max_rows=args.max_rows,
                reference_cache=reference_cache,
            )
            suites.append(suite)
            accuracy = _accuracy(suite)
            print(f"  → {'puanlanamadı' if accuracy is None else f'%{accuracy * 100:.1f}'}")
            if not args.no_mlflow:
                log_suite(
                    suite,
                    run_name=f"{suite.model_slug}-{len(questions)}q-{args.label}-{index}",
                    extra_params={"label": args.label, "series_index": index},
                )
            if suite.quota_exhausted:
                # Stop rather than collect a series of empty runs: the rest
                # would all report "quota exhausted" and drag the spread.
                print("kota tükendi, seri burada kesildi")
                break
    finally:
        conn.close()

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        _markdown(
            suites,
            model=args.model,
            label=args.label,
            question_count=len(questions),
        ),
        encoding="utf-8",
    )
    print(f"\n{out}")

    accuracies = [value for value in (_accuracy(s) for s in suites) if value is not None]
    if len(accuracies) < 2:
        print("iki puanlanabilir koşu yok: varyans ölçülmedi")
        return 1
    print(
        f"en düşük %{min(accuracies) * 100:.1f} · ortanca "
        f"%{statistics.median(accuracies) * 100:.1f} · en yüksek %{max(accuracies) * 100:.1f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
