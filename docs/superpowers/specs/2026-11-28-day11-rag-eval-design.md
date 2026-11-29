# Day 11 — RAG retrieval evaluation: gold set, ablation, sweep, MLflow: design

## Intent and why

Day 10 built `methodology_search` and measured one thing about it: where the
abstention thresholds belong. Everything else about its quality is currently
unmeasured — which passages it returns, in what order, and whether the two
retrievers and the cross-encoder each earn what they cost.

That matters now rather than later because of how this layer fails. Bad
retrieval does not raise; it returns plausible wrong passages. Day 10 shipped
two silent failures of exactly that shape and neither was caught by a test:
the lexical retriever was returning nothing at all on question-shaped queries
(`websearch_to_tsquery` ANDs, and `simple` has no stopword list), and every
reranker score was being squashed into [0.5, 0.731] by a second sigmoid. Both
were found by reading real output. A benchmark is how that stops depending on
someone happening to look.

So the primary purpose of Day 11 is not a quality verdict. It is a regression
net under the tool that Day 13's agent is about to depend on, plus the
evidence to answer "did that change help?" with a number instead of an
opinion.

## Goals

- **A gold set of 50 answerable questions**, `evals/rag/questions.yaml`,
  following the posture of `evals/sql/questions.yaml` (the data is the
  artefact; the runner only reads it). Ten questions in each of five shapes,
  agreed with the user:
  - `identifier` — bare or embedded identifiers (`npxg_per_shot`,
    `position_share`). Where the lexical retriever should win and dense is
    weakest.
  - `paraphrase` — questions that never use the corpus's own term: "bir
    oyuncunun sayıları az maçtan geliyorsa ne yaparız?" answered by
    `minutes-threshold.md` without "900" or "eşik" appearing. Where dense
    should win and lexical is weakest.
  - `multi_doc` — needs two notes at once ("yüzdelik hesaplanırken minimum
    dakika neden gerekiyor?" → `percentile-methodology.md` *and*
    `minutes-threshold.md`).
  - `neighbour` — distinguishing adjacent topics that the system already
    confuses: possession *adjustment* vs possession *proxy*, `xg_regression`
    vs `shooting`. Day 10's calibration output showed this confusion
    directly.
  - `plain` — ordinary full-sentence questions. The baseline: without it,
    "hard" has nothing to be hard relative to.
- **A separate measurement trap set of ~12 questions**,
  `evals/rag/traps.yaml`, scored on abstention rather than recall and
  therefore outside the recall denominator (the Day 6 precedent: the
  `unanswerable` category dropped out of that denominator and was counted
  separately). Hardened with near-misses rather than topical distance, four
  of each kind:
  - `missing_data` — data the project knowingly lacks (pressure events,
    progressive carries; `CLAUDE.md` records both as absent),
  - `out_of_scope` — the 2026/27 season, other sports, unrelated domains,
  - `unclaimed` — things the corpus does not assert, such as a trained xG
    model before Day 18.

  **No `wrong_tool` kind.** Questions that are valid but belong to the SQL
  tool ("bu oyuncunun kaç asisti var?") were considered and rejected as
  traps: the corpus *does* contain assist methodology
  (`metric-glossary.md`), so the retriever finds a genuinely relevant
  passage, and refusing anyway would require intent classification that
  `methodology_search` has no mechanism for. Tool-selection accuracy is
  already Day 16's acceptance criterion ("Araç seçimi ≥ %85"). Scoring it
  here would mark the retriever down for work it does not do.
- **Four retrieval metrics**, all computable without an LLM:
  - `recall@5` — did a gold chunk reach the top five. The acceptance gate.
  - `mrr@5` — reciprocal rank of the first gold chunk. Recall saturates on a
    50-chunk corpus; MRR is what distinguishes rank 1 from rank 5, and rank 1
    is what the agent will lean on hardest.
  - `context_precision@5` — what fraction of the returned five are gold.
    Recall alone cannot tell "one gold plus four irrelevant" from "five gold",
    and the agent reads all five, so irrelevant filler is fabrication
    feedstock.
  - `trap_rejection` — fraction of the trap set that abstained.
  - Plus wall-clock latency per query per mode.
- **The three-mode ablation** (`dense`, `hybrid`, `hybrid_rerank`), reported
  per shape as well as pooled, answering two concrete questions: does
  `009_kb_fts.sql` plus the fusion code earn its keep, and does the
  cross-encoder earn ~14 s/query.
- **A bounded parameter sweep** logged to MLflow: `rrf_k`, the two retriever
  depths, `rerank_candidates`, and the two abstention thresholds. Free to run
  (no LLM, local models), which is the whole reason the wide scope is
  affordable.
- **One named experiment**: rerank all 50 chunks instead of the fused top 20.
  If recall and MRR do not move, the retrieval stage costs nothing in quality
  and is purely a cost optimisation — which is a real finding about this
  corpus size, and the sharpest available answer to "is hybrid search
  necessary". If they do move, the candidate depth is too shallow.
- **MLflow**, local file store under `mlruns/` (git-ignored, same posture as
  raw parquet from Day 1). Each run logs the parameters above alongside the
  metrics, so a number can never be separated from the configuration that
  produced it. Day 10 kept those by hand and they scattered across three
  documents; thirty runs in, "which config gave 0.91" has no answer.
- **`make eval-rag-gold`**, a self-validating pass over the gold set that
  needs no model and therefore runs in CI, next to `eval-sql-gold`. Checks:
  every referenced `doc_id` and `chunk_index` exists in `kb_chunks`; no
  duplicate or near-duplicate questions; each question's category is one of
  the five; `requires_all` questions name more than one chunk; the trap set
  and the gold set share no question; and the trap set does not overlap
  Day 10's calibration questions.
- **`make eval-rag`** (three modes, the acceptance numbers) and
  **`make eval-rag-sweep`** (the parameter grid). A markdown + JSON report
  under `reports/`, as Day 6 produced, in addition to MLflow — the report is
  what goes in the README and the decision entry.

## Non-goals

- **Faithfulness and answer relevancy.** Decided with the user: Day 11 is a
  pure retrieval evaluation. Those two metrics score a *generated answer*, and
  Day 10 deliberately built a tool that retrieves and cites rather than
  generating, so they have no object yet. They move to Day 17, which measures
  report quality and where generated text actually exists. Of Ragas's four
  headline metrics, the two that apply to retrieval — context precision and
  context recall — are in scope under those names.
- Any LLM call. The gate on this day is that it stays free and therefore
  repeatable; Day 6's `--category` and `--only` flags existed because a run
  cost money, and that constraint is absent here.
- Changing the chunker, the embedding model, the corpus, or
  `methodology_search`'s interface. If the sweep says a parameter default is
  wrong, that is a `config/rag.yaml` edit; anything larger is a finding for a
  later day, not this day's work.
- Recall@k for k other than 5. `top_n` is 5 and the agent sees five passages;
  measuring k=10 would measure a tool nobody uses.
- Running `make eval-rag` in CI. It needs both local models (~2.8 GB); the
  Day 6 rule holds.

## Anti-goals — what would make this a failure even if it ran

- **A gold set labelled by running the retriever.** If "which chunk is
  correct" is answered by looking at what the system returned, the benchmark
  measures itself and scores ~100% by construction. Labels come from reading
  `kb/` by hand. This is the single rule most likely to be broken for
  convenience and the one that voids the whole day.
- **A set that cannot see a query shape the tool will actually get.** Day 10's
  calibration set was all full Turkish sentences and "measured" a 0.0231
  cosine gap that did not exist; adding identifier-shaped queries turned it
  negative. The five shapes exist to stop the same mistake, and the shape
  breakdown must be reported even when it is unflattering.
- **Measuring abstention on the questions that set the thresholds.** Day 10's
  `abstain_calibration.yaml` produced `rerank_abstain_threshold: 0.0753`.
  Reporting trap rejection on those same questions is testing on the training
  set. The measurement trap set is new, and the split survives the sweep:
  tune on calibration, report on traps.
- **Reading a 2-point difference as a result.** Fifty questions means one
  question is two percentage points. Pooled differences under roughly five
  points between modes are noise, and a per-shape number with n=10 moves ten
  points per question. The report states counts next to percentages and
  carries the per-question agreement table, which is where Day 6's real
  learning came from.
- **A high recall number presented as a quality verdict.** Fifty chunks is a
  small corpus and recall@5 over it is an easy test — five of fifty is a
  tenth of the corpus. The number's job is regression detection, not proof of
  quality, and the report says so.

## Constraints

- No paid API call; both models run locally (student budget, ~$3 remaining,
  and this day must not touch it).
- CI runs no model download: `eval-rag-gold` only.
- Everything runs as `football_ro`.
- `make ingest-kb` must have been run; the real 50-chunk corpus is the
  subject. The gold set's chunk references are tied to the current corpus,
  so the validator's existence check is also a staleness check — the Day 6
  lesson that a migration renaming a column rots the gold set silently.
- Any script that prints calls `football_ai.console.force_utf8()`.
- Code, comments and identifiers in English; questions and corpus text
  Turkish.
- The reranker costs ~14 s/query, so a full three-mode run over 65 questions
  is roughly 15–20 minutes. The sweep multiplies that; it needs to be
  runnable in pieces and resumable, or at least cheap to re-run overnight.

## The parts that are decided

### Gold set shape

```yaml
- id: identifier-01
  question: "npxg_per_shot nedir?"
  category: identifier          # one of the five shapes
  gold:                         # chunk-level, hand-labelled from kb/
    - doc_id: shooting
      chunk_index: 0
    - doc_id: metric-glossary
      chunk_index: 2
  requires_all: false           # default: any gold chunk in top 5 counts
  notes: "Dense karıştırır: npxG, xG ve xA birbirine çok benzer."
```

- **Labels are chunk-level, not topic-level** (user-facing consequence:
  stricter). `metric-glossary.md` alone is 8 chunks; a topic-level label would
  accept any of them and quietly loosen the metric.
- **`gold` is a list of acceptable chunks**, because two different notes often
  both answer a question legitimately.
- **`requires_all: true`** switches recall@5 from "any gold chunk" to "all
  gold chunks", which is what a `multi_doc` question actually asks. Collapsing
  the two definitions into one number would let a half-answer score as a full
  one. The report prints the two definitions separately as well as pooled.
- `notes` says what the question is a trap for, and that text becomes the
  error analysis — the Day 6 convention.

### Trap set shape

```yaml
- id: trap-01
  question: "Pres (pressure) verisi nasıl yorumlanıyor?"
  why: "OpenPlay'de pres olayı yok (CLAUDE.md veri gerçekleri)."
  kind: missing_data            # missing_data | wrong_tool | out_of_scope | unclaimed
```

`kind` exists so the report can say *which* sort of near-miss the system
fails on; "refuses other sports but not missing-data questions" is actionable
and a single percentage is not.

### Metric definitions, pinned

Left ambiguous these would each be computed two defensible ways and the
numbers would not be comparable between runs.

- **`context_precision@5` is normalised by what is achievable**:
  `hits / min(5, len(gold))`. Raw `hits / 5` caps a two-gold-chunk question at
  0.4, so a pooled average would be governed by how many gold chunks each
  question happens to have rather than by retrieval quality, and would read as
  a failure when it is arithmetic. Mode-to-mode comparison is valid either
  way; the absolute number is only interpretable normalised.
- **`mrr@5` contributes 0** when no gold chunk reaches the top five. Not
  undefined, not dropped: a miss is information and excluding it would inflate
  the mean.
- **`trap_rejection` is per mode.** Day 10 already measured 13/13 for
  `hybrid_rerank` and 10/13 for the other two; a single pooled figure would
  hide exactly the finding that matters.
- **Every mode runs twice: thresholds on and thresholds off** (both abstention
  thresholds forced to 0.0), and the report pairs them. The acceptance gate
  reads the thresholds-on `hybrid_rerank` suite, because that is the tool as
  shipped, and a false abstention there correctly scores `recall@5 = 0`.
  The thresholds-off suites exist because each mode's threshold sits at a
  different tightness relative to its own score distribution — `dense`'s
  0.5000 is just under its worst covered question at 0.5099, while
  `hybrid_rerank`'s 0.0753 is far under its 0.1386 — so a single-run ablation
  could not tell "ranks better" from "abstains less". That is the coupling
  D-035's F1 finding removed from the tool; it must not reappear in the
  measurement. The recall difference between the paired runs is reported as
  its own column and is the number that quantifies false abstention.
- **Latency excludes model load.** One warm-up query per mode is discarded,
  and the report gives median and p95 rather than a mean. Day 10's two
  measurements of the same code (26.6 s and 14.2 s) differed only by warm
  state, which is how a single mean becomes misleading.

### Both sets are held out from Day 10's calibration

`evals/rag/abstain_calibration.yaml` set the thresholds in `config/rag.yaml`,
so its questions cannot measure this day — not just the 13 uncovered ones but
the 16 covered ones too, because the thresholds they tuned decide abstention,
and abstention decides `recall@5`. `make eval-rag-gold` asserts that neither
`questions.yaml` nor `traps.yaml` reuses a calibration question.

### What a run produces

Per question: the mode, the returned passage list with ranks and scores, the
gold set, and the four metric contributions. Aggregated: pooled metrics,
per-shape metrics with counts, per-`kind` trap rejection, latency
percentiles, and a mode-agreement table (which questions each mode got right,
so disagreements can be read by hand). JSON for machines, markdown for the
README and D-036, and MLflow for the parameter-to-metric link.

## What is left to the builder

- Module layout under `src/football_ai/evals/` (the Day 6 eval code already
  lives there — reuse its report and CLI conventions rather than inventing new
  ones), and how the runner is split from the metric computation so metrics
  are unit-testable without a database.
- The exact sweep grid, and whether it runs as one command or resumable
  chunks. The named values in Goals are starting points.
- Whether MLflow logging is a thin wrapper called by the runner or a separate
  reporting step reading the JSON. Either is fine; the requirement is that no
  metric is recorded without its parameters.
- The 50 questions and ~15 traps themselves, labelled by hand from `kb/`.
  This is the bulk of the work and the part no tooling can shortcut.
- Whether the sweep is allowed to write new defaults into `config/rag.yaml`
  automatically (recommended: no — it reports, a human edits, same as Day 10).
- Test boundaries: which metric behaviour is a pure unit test with synthetic
  rankings, and which needs the live corpus.
- The `D-036` entry in `DECISIONS.md` and the `CLAUDE.md` status/section
  update, including a correction if the sweep moves any Day 10 default.
- The `.gitignore` entry for `mlruns/`, and whether `mlflow` is a main or a
  dev dependency (it is only ever run by hand and by `make eval-rag*`, never
  imported by `src/football_ai` at request time — so: dev).
