# Day 18 — Own shot-based xG model (supervised ML)

**Date:** 2026-12-11
**Plan row:** `docs/PLAN.md` Day 18 · **Prior decision:** D-021 · **New decision to record:** D-043

---

## 1. Intent and why

This is the project's only supervised learning study. Everything else in 24 days is
LLM engineering (text-to-SQL, RAG, agent) or unsupervised statistics (Day 8's z-scores
and PCA). D-021 pinned it to a fixed day precisely because leaving it optional meant
"if there's time", which in practice means never.

Day 18 fits here because Day 15 already descended to the event level and built
shot-based xG analysis (G−xG, xG/shot, regression to the mean, Bernoulli simulation),
so the domain knowledge is fresh; because a ready-made reference exists in OpenPlay's
own `openplay_xg_v1`; and because the shot data goes back 12 seasons, which is enough
for a real temporal train/test split rather than a cross-validation gesture.

**What success means here was set by the project owner, and it is not "beat OpenPlay".**
Beating it is one input, not the bar. The day succeeds if (a) our model's calibration
is measurably better, or at least measurably comparable, and (b) **we can explain where
and why we differ from OpenPlay.** A model that loses on log loss but whose divergence
is explained is an acceptable outcome; a model that wins but whose behaviour we cannot
account for is not. "It came out worse, we skipped it" is explicitly not acceptable
(D-021).

Because the explanation is half the deliverable, the difference analysis (§7) is a
first-class output, not an appendix.

---

## 2. Goals

1. Train two model families on 2014/15–2024/25 shots and test on 2025/26: logistic
   regression (interpretable baseline) and LightGBM (gradient-boosted trees).
2. Report log loss and Brier score for both, on the same held-out test set, alongside
   OpenPlay's xG scored identically.
3. Plot a calibration curve **and** reduce calibration to a number (ECE) with per-bin
   observed vs expected goal counts.
4. Produce a comparison table against OpenPlay xG, and a breakdown of where the two
   models disagree.
5. Persist per-shot predictions to the database so that wiring the model into the
   product later is cheap.
6. One command: `make train-xg`. Zero LLM calls, therefore $0.

### 2.1 What closes the day

Every other day in this project carries a numeric gate (85%, 70%, 98%). This one does
not, by design — the owner's criterion is calibration quality plus an explanation, and
whether that is met is a judgement call made jointly at the end of the day. So the
*checkable* gate is `docs/PLAN.md`'s own Day 18 acceptance criteria, all four of which
are structural and verifiable:

1. log loss and Brier reported for both models,
2. calibration curve drawn,
3. comparison table against OpenPlay xG present,
4. if the model is not better than OpenPlay xG on 2025/26, **the reason is written down**.

**Builder-check addition, settled by me:** comparison claims get **bootstrap confidence
intervals**. On 28 100 test shots, a small log loss or ECE gap is not distinguishable
from noise, and §2 is allowed to conclude "comparable" — a word that is meaningless
without an interval. Point estimates alone would let us claim comparability we cannot
support, which is the same failure this project keeps catching in its own benchmarks.

## 3. Non-goals

- **Replacing OpenPlay xG anywhere in the product.** See §4 for why this is a hard
  constraint and not a preference.
- Changing `config/metrics.yaml`, `player_metrics`, percentiles, or similarity vectors.
- Touching the Day 6 (SQL), Day 16 (agent) or Day 17 (report) gold sets.
- Post-shot xG (PSxG). A model fed post-shot information is a different, legitimate
  model, but it is not comparable to OpenPlay xG and is not what the plan asks for.
- Neural networks, deep learning, or hyperparameter search beyond a small, declared grid.
- The 2026/27 season; live data; competitions outside `eng`/`esp`/`ita`.
- Wiring predictions into reports/`xg_analysis`. The door is left open (§8); walking
  through it is a separate decision, taken at the end of the day with the numbers in hand.

## 4. Anti-goals — what would make this a failure even if it technically works

- **A model that silently redefines xG.** Measured: `evals/sql/questions.yaml` has 15
  lines referencing xG, `evals/agent/tasks.yaml` has 23, `config/metrics.yaml` defines
  4 xG-based metrics (`npxg_per90`, `npxg_per_shot`, `goals_minus_npxg`,
  `npxg_xa_per90`), and Day 17's verifier emits dedicated xG cells (`_xg_cells`). Those
  4 metrics feed `player_metrics` → percentiles → similarity vectors. Swapping the xG
  source would shift every percentile, force `make build-vectors`, move Day 8's measured
  70.7%, rot 38 gold-set references, and re-open Day 17's 1 900 verified cells — with
  Days 19–24 (security, CI eval gate, observability, deploy) then calibrating thresholds
  against a different system. D-040 already refused exactly this move once: "Day 4's
  `npxg_per_shot` denominator was **not changed** — a retroactive change would have
  shifted Day 6's gold set for an unrelated reason." One name must not have two
  definitions.

- **A better number obtained by leakage.** Feeding post-shot columns would improve log
  loss dramatically and make the result meaningless. This must be enforced by a test,
  not by a comment (§6).

- **A calibration curve nobody can check.** An eyeballed plot is not a measurement. This
  project's standing discipline is "I measured it, here is the number."

- **Rebalancing that quietly destroys the thing we are optimising.** See §6.

- **A model whose second run differs from its first.** Day 8 established that stored
  vectors must be bit-identical across rebuilds (D-032); the same applies here.

## 5. Constraints

- **Data path is new and deliberately not Postgres.** The database holds only 2025/26
  (the project's frozen season). Training needs 12 seasons, so this day reads
  `openplay.shots()` parquet directly. Day 18 is therefore the only day whose training
  input does not come from `football.*`. Raw parquet never enters git (standing rule);
  the OpenPlay cache already holds `shots.parquet` locally.
- **Attribution:** every output carries "openplay (Noah Bair)" (CC-BY 4.0). Our
  predictions are a derived estimate and must be labelled as ours, never as OpenPlay's.
- **New dependency: `lightgbm` only.** `scikit-learn>=1.6.0` is already in
  `pyproject.toml` dependencies; `mlflow` is already in the dev group.
- **Latest migration is 010**, so this day's is `011`.
- Windows/PowerShell primary; any script that prints must call
  `football_ai.console.force_utf8()`.
- Log lines and exception text in English; text printed to screen or into a report in
  Turkish (Day 14 language rule).
- Budget: $0 for this day. No model calls anywhere in the pipeline.

---

## 6. The how — decisions already taken

### 6.1 Population

Measured from `openplay.shots()`:

| Slice | Shots | Goal rate |
|---|---|---|
| `eng`+`esp`+`ita`, all 12 seasons, raw | 343 825 | 10.81% |
| after excluding penalties and shootouts | 339 636 | 9.98% |
| **modelling population** (also excluding own goals) | **338 503** | **9.68%** |

Per-season goal rate on the modelling population: 9.26%–10.31%, no trend.

**Excluded rows and why:**

- **Penalties** (`is_penalty`) — fixed geometry, near-constant xG (~0.76), trivially
  learnable, and they would dominate the high-probability end of the calibration curve.
  Day 15 drew the same line.
- **Shootout attempts** (`is_shootout`) — not open play.
- **Own goals** (`is_own_goal`) — an own goal is not a shot the player took. D-040
  measured that all 86 own goals *in 2025/26* have NULL `xg`; across all 12 seasons the
  exclusion removes **1 133** rows. The count is reported, as D-040 required.
- **Rows with NULL `xg`** are excluded from *comparison* (we cannot score OpenPlay where
  it has no value) but **kept for training** — the target is `is_goal`, which is present.
  Measured: `xg` is NULL in ~0.5% of rows per season. The two populations differ, so both
  sizes are printed; comparison metrics state their own denominator.

### 6.2 Train / validation / test split — temporal, no leakage

| Split | Seasons | Shots (approx.) | Job |
|---|---|---|---|
| Train | 1415–2223 (9 seasons) | ~254 400 | fitting |
| Selection | 2324 | ~29 000 | hyperparameter grid + early stopping |
| Calibration | 2425 | ~27 700 | calibrator fit (§6.6) |
| Test | 2526 | ~28 100 | scored once, at the end |

**Builder-check finding, settled: selection and calibration are two seasons, not one
pooled validation set.** The first draft pooled 2324+2425 and used it for the grid, early
stopping *and* the calibrator. Fitting a calibrator on the same rows that chose the model
makes the post-correction ECE optimistic — and ECE is this day's headline number, so the
one metric we most need to trust would have been the compromised one. Splitting costs
nothing.

The split is by season, never random: a random split would put shots from the same match
on both sides. The test season is scored exactly once.

**Measured justification that the split is sound:** per-season goal rate ranges
9.26%–10.31% with no trend, and every planned feature is **100% populated in all 12
seasons**. We are not training on one game and testing on another.
Per-season coverage (`known_gaps()` reports 1 606 played matches with no event data
across the full OpenPlay scope) is printed per season so a thin season is visible rather
than silently averaged in.

### 6.3 Features

Pre-shot only. Three groups:

- **Geometry (numeric):** `distance_m`, `visible_angle`, `x`, `y`. A centre-line
  deviation term (`abs(y - 50)`) is derived, following Day 8's reasoning that raw `y`
  puts mirror-image positions at opposite extremes.
- **Categorical (one-hot; measured cardinalities):** `body_part` (4), `play_pattern` (6),
  `shot_zone` (16), `assist_type` (6 + explicit "none").
- **Boolean:** `is_header`, `is_set_piece`, `is_fast_break`, `is_volley`,
  `is_first_touch`, `is_one_on_one`, `is_assisted`, `is_individual_play`.

**`assist_type` NULL is a category, not missing data.** Measured on the modelling
population: of 84 478 NULL rows, 84 454 have `is_assisted = False` — NULL means "nobody
assisted it". It is encoded as an explicit `none` level. The 24 contradictory rows
(`is_assisted = True` with no type) are reported, not silently imputed.

**`is_header` is dropped as redundant.** Measured: `is_header` equals
`body_part == 'Head'` on all 338 503 rows, so it carries no information the one-hot
encoding does not already have. (This was listed as the builder's call; the measurement
settled it.)

**Forbidden columns**, enforced by a test that asserts the intersection of the feature
set and this list is empty:

`result`, `is_goal`, `is_on_target`, `is_blocked`, `is_disallowed`, `shot_target`,
`goal_mouth_y`, `goal_mouth_z`, `blocked_x`, `blocked_y`, `xg`, `xg_model`.

`xg` is on the list for a second reason beyond timing: it is the reference we are
measuring against. A model that reads it is not an independent estimate.

### 6.4 Two feature variants, both trained and reported

`is_big_chance` is the deliberate fork. It is not post-shot information — it is Opta's
human judgement that the chance was a good one. Including it makes part of the model a
wrapper around that judgement; excluding it may explain part of our gap to OpenPlay, if
OpenPlay's model uses it.

So each model family is fit twice: **without** `is_big_chance` (the honest geometric
model, and the headline variant) and **with** it. The delta between the two is reported
and is one of the explanations §7 is allowed to draw on.

### 6.5 Models and fits

| Fit | Purpose |
|---|---|
| Global goal rate | Trivial anchor — any model must beat this |
| Logistic regression, no `is_big_chance` | Interpretable baseline (headline) |
| Logistic regression, with `is_big_chance` | Variant delta |
| LightGBM, no `is_big_chance` | Strong model (headline) |
| LightGBM, with `is_big_chance` | Variant delta |
| LightGBM, `class_weight='balanced'` | **Diagnostic only** — see §6.7 |

Logistic regression gets standardised numeric features. LightGBM's hyperparameters come
from a small declared grid selected on the validation set; the grid is written into the
report, so "we tuned it" is checkable. Seeds are fixed everywhere.

### 6.6 Calibration — measured, then optionally corrected

Headline metric, because that is the owner's success criterion.

- **Calibration curve** plotted for every model and for OpenPlay xG, on the test set.
- **ECE** (expected calibration error) reported as a single number per model.
- **Per-bin table:** bin range, shot count, observed goals, expected goals. A curve you
  can only look at is replaced by a table you can check.
- If a model is miscalibrated, a calibrator (isotonic or Platt) is fit **on the
  validation set only** and before/after numbers are both reported. Correcting
  calibration is allowed; hiding that it was needed is not.

### 6.7 Class imbalance — deviates from the plan's apparent intent, deliberately

`docs/PLAN.md` lists "class imbalance" as a Day 18 learning topic. The measured goal
rate is **9.68%** on the modelling population, which is mild, and more importantly
**class weighting and resampling
(including SMOTE) damage calibration** by pulling predicted probabilities away from the
true base rate. Since calibration is this day's headline criterion, applying them would
degrade exactly what we are measuring.

Decision: **do not rebalance the production fits.** Keep the learning objective by
*measuring* the harm — one extra LightGBM fit with `class_weight='balanced'`, whose
Brier and ECE are reported next to the unweighted fit. The outcome is "we measured it,
it hurts", not "we skipped it".

### 6.8 The comparison is not privileged — it is the reference that drifts

**This section's original hypothesis was wrong and the measurement replaced it.** The
first draft reasoned that because all 343 825 rows carry a single `xg_model` value
(`openplay_xg_v1`), one model version covers every season including 2025/26, so
OpenPlay's test-season xG was plausibly **in-sample** for it while ours is out-of-sample
by construction — an unfairness tilted against us. It proposed a diagnostic to find out.

The diagnostic was run during plan review instead of being built. Scoring OpenPlay's own
`xg` per season on the modelling population (`xg` non-null):

| Season | n | log loss | Brier | Σxg / goals |
|---|---|---|---|---|
| 1415 | 28 610 | 0.2594 | 0.07296 | 0.960 |
| 1617 | 28 605 | 0.2768 | 0.07854 | 0.896 |
| 1819 | 29 046 | 0.2633 | 0.07349 | 1.039 |
| 2021 | 26 297 | 0.2828 | 0.08055 | 0.972 |
| 2324 | 29 095 | 0.2759 | 0.07796 | 1.002 |
| 2425 | 27 737 | 0.2783 | 0.07841 | 1.016 |
| **2526** | **27 960** | **0.2750** | **0.07683** | **1.082** |

**There is no in-sample advantage.** If 2025/26 were in-sample you would expect it to be
OpenPlay's *best* season; it is mid-pack (log loss 0.2750 in a 0.2594–0.2828 range).
What the measurement does show is the opposite problem: **OpenPlay over-predicts goals
by 8.2% on the test season**, the largest over-prediction of any of the twelve.

Therefore:

- The caveat is reframed, not deleted. It no longer says "the comparison may be unfair to
  us"; it says the reference drifts, and on this particular season it drifts high.
- **A cheap win needs an account too.** Because the reference over-predicts by 8.2%, any
  sanely calibrated model will beat it on ECE without that proving much. The report
  therefore requires a `Gerekçe` subsection both when we lose *and* when we win on ECE
  alone. The original design only demanded a reason for losing, which would have let the
  easiest possible result read as a success.
- `insample_diagnostic` is **not built as code**. The table above is its entire output and
  the question is settled; a function, a type and a test to regenerate it would be
  infrastructure for an answered question.

### 6.8a Covariate drift inside the training window

Also found during plan review, and not anticipated by this design. The claim that "every
feature is 100% populated in all 12 seasons" is true but measures the wrong thing —
nullness is not distribution. Measured:

| Season | `is_one_on_one` | `is_big_chance` |
|---|---|---|
| 1415 | 0.37% | 12.48% |
| 1617 | **0.00%** | 12.58% |
| 1819 | **0.00%** | 14.69% |
| 2122 | 1.00% | 14.70% |
| 2425 | 2.01% | 17.63% |
| 2526 | 1.76% | 17.46% |

In seven of the nine training seasons `is_one_on_one` is essentially never flagged, while
in the test season it applies to 1.76% of shots. `is_big_chance` climbs almost
monotonically from 12.5% to 17.5%. The nine training seasons are weighted equally.

So a **recency ablation** is added: LightGBM fitted on `1920–2223` only, scored on the
same test set, reported next to the full-window fit. "More data or more similar data?" is
the one ablation with a real chance of moving the headline metric, and it costs one extra
fit through the existing code path. The per-season drift table goes in the report and in
the limitations.

### 6.9 Reproducibility

Fixed seeds throughout. Determinism is checked **within a run**: the pipeline fits twice
and asserts the test-set prediction vectors are bit-identical, printing the digest in the
report (D-032's pattern).

**Scope settled against D-032, deliberately narrower:** the digest is *not* pinned into a
committed test. Day 8 could pin `78fc5d33…` because its inputs were in Postgres and the
computation was ours. Here a pinned digest would turn any LightGBM or numpy version bump
red for a reason unrelated to correctness, and could not run in CI at all because CI has
no parquet. Checking determinism where the data lives, and reporting the digest, gets the
guarantee without the false alarm.

**Correction from plan review:** this section originally also *rejected*
`deterministic=true`, `force_row_wise=true` and a fixed `num_threads` while claiming
bit-identical fits. Those two positions cannot both hold — LightGBM's histogram
construction is thread-sensitive, so without the flags the claim is "usually true", which
is the worst kind of guarantee. The flags are **on**, exported as `DETERMINISM_PARAMS`,
and printed in the report. The cost is a slower fit, which is affordable: plan review
measured the bootstrap at 8.11 ms per round (0.8 min for 1000 resamples × 6 models), so
the run's budget is not tight.

---

## 7. The difference analysis (half the deliverable)

Not an appendix. The owner's success condition is that the gap to OpenPlay is
*explainable*, so the report must answer "where do we differ?" with numbers:

- Disagreement broken down by `shot_zone`, `body_part`, `play_pattern`, and by decile of
  OpenPlay xG — which slices do we over- or under-estimate?
- The largest individual disagreements, listed with their shot attributes.
- Aggregate sanity: summed predicted goals vs summed OpenPlay xG vs actual goals on the
  test set. Any model whose season-level total is far off actual goals is miscalibrated
  in a way the per-bin table should already have shown.
- The `is_big_chance` delta (§6.4) and the weighted-fit delta (§6.7) as candidate
  explanations.
- Logistic regression coefficients, as the interpretable account of what the model thinks
  matters.

## 8. Persistence — leaving the door open

New table via migration `011`, holding per-shot predictions:

- Keyed like `football.shots`: `(match_id, event_id, event_id_sub)`, plus a model
  identifier so several models coexist and nothing is overwritten in place.
- Carries the model name and a version/run identifier, so a prediction can always be
  traced to the fit that produced it.
- **Only 2025/26 predictions are written.** The database contains only that season's
  matches and shots; writing rows for seasons with no parent rows would either break
  referential integrity or create orphans. 2025/26 is also the only season the product
  serves.
- Idempotent in the project's existing style: a rerun for the same model replaces that
  model's rows in one transaction.
- Writing predictions changes no existing view, metric or vector. Nothing reads this
  table yet — that is the point of "door open".

**Builder-check finding, settled: migration 011 must explicitly `REVOKE SELECT` on this
table from `football_ro`, with a test asserting it.** Verified in
`infra/migrations/001_schema.sql:426`: `alter default privileges in schema football grant
select on tables to football_ro`, whose own comment reads "tables added later inherit
SELECT automatically". So doing nothing grants the read-only role access by default.

Why that matters rather than being paranoia: D-022 established that **the role is the
primary defence and the sqlglot allowlist is only fast failure**. The allowlist is a
hand-written tuple (`src/football_ai/data/db.py:51`) that would not list this table, so
today the agent cannot reach it — but that is the weaker of the two layers, and §4's rule
is that one name must not have two definitions. If the agent could query a table
containing a different `xg`, it could produce numbers under the word "xG" that contradict
the canonical metric, and no later check would catch it. Deferring this also pushes the
decision onto Day 19 (security) and Day 20 (CI eval gate), which would then inherit it
silently.

Granting access becomes a deliberate act, taken only if the end-of-day decision is to
wire the model in.

## 9. Artifacts, commands, tracking

- Module: `src/football_ai/ml/xg/` — **builder's call**, flagged: `docs/PLAN.md` writes
  `ml/xg/`, but keeping it inside the package makes it importable and testable like every
  other subsystem, matching `src/football_ai/{data,metrics,scouting,rag,agents,...}`.
- `make train-xg` — load → split → fit → evaluate → plots → report. One command, $0.
  **Training and evaluation must not require a database.** Settled against the first
  draft, which folded the prediction write into the same command: training needs only
  parquet, while writing needs a running container and the `football_etl` role, so
  coupling them would make the day's acceptance run impossible to reproduce without
  Docker. Writing is a flag (or a second target) and the report **declares** whether
  predictions were persisted — three-valued, following Day 16's Langfuse discipline:
  `written` / `skipped` / `failed`. A run that believes it persisted and silently did not
  is the failure mode that discipline exists to prevent.
- Markdown report committed (`reports/xg_model.md`, matching how Day 15/16/17 reports
  live under `reports/`). Plots and serialised model binaries go to `reports/xg_model/`
  and are **not** committed, following the raw-data rule.
- MLflow logging, consistent with Days 11/16/17 (local sqlite `mlflow.db`, not `./mlruns`
  — MLflow 3.18 rejects the file backend).
- Tests: unit tests for the feature builder, the forbidden-column guard, split integrity
  (no match appears in two splits), the ECE computation, and the "assist_type NULL is a
  category" encoding; database tests for migration 011, the write/read round-trip, and
  the `football_ro` revoke (§8).

**Test fixtures, settled:** unit tests run on **synthetic DataFrames**, not on real
shots. CI runs `pytest` with no data and no ETL (D-028), and raw parquet never enters
git — so any test depending on real rows either cannot run in CI or would require
committing data the project forbids. Synthetic frames also let the split-integrity and
forbidden-column tests construct the exact adversarial cases that real data may not
contain. The migration 011 tests join CI's explicit `-m db` file list, since CI applies
migrations without loading data and that is sufficient to verify schema and grants.

## 10. Left to the builder

- Exact LightGBM grid values and early-stopping patience.
- Choice between isotonic and Platt calibration, decided on calibration-season ECE
  rather than preference.
- Number and edges of calibration bins (equal-width vs equal-count); state which, since
  ECE depends on it.
- Exact table and column names in migration 011, following existing naming conventions.
- Report layout, as long as §2's six items and §7's breakdown are all present.

## 11. Day 18 is also the `v0.3` release day

`docs/PLAN.md` line 3 lists buffer days as 6, 12, 18, 24, and the Week 3 heading ends in
`→ v0.3`. D-021 spent this buffer on the xG model, so the release work sits on top of a
full day of ML rather than in spare capacity. The owner chose to keep the ML scope intact
and do the release work as well.

Also found: **the repository has no git tags at all.** `v0.1` and `v0.2` were never cut,
despite `CLAUDE.md`'s "a Git tag at the end of every week". So the release work is:

1. README metric table brought up to date, including a Day 18 section.
2. `DECISIONS.md` gets D-043 (§12).
3. `v0.1` and `v0.2` tagged retroactively on the Day 6 and Day 12 commits, so the
   historical record matches the plan.
4. `v0.3` tagged on the Day 18 commit.
5. Tests green before any of it — Day 17 closed at 922 unit + 275 database tests, and
   that count must go up, not sideways.

Per standing instruction, tagging and pushing happen only when the owner asks.

## 12. Decision to record

`DECISIONS.md` gets **D-043** at the end of the day: context, decision, alternatives
considered, outcome/measurement, date. It must record the integration stance (additive,
not replacing — §4), the no-rebalancing finding with its numbers (§6.7), the asymmetric
comparison caveat and what the diagnostic showed (§6.8), and the final answer on whether
the model is wired into the product.

---

*Data: openplay (Noah Bair), CC-BY 4.0.*
