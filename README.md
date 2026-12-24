# Football Intelligence AI

AI-assisted football scouting and player performance analysis for the **2025/26**
season of the Premier League (`eng`), La Liga (`esp`) and Serie A (`ita`).

The platform answers scouting questions over event-level data: per-90 and
percentile player metrics, similarity search, natural-language SQL, a
methodology knowledge base, and an agent that composes these into scouting
reports. A core rule runs through the whole project: **the LLM never produces
numbers.** Every figure in a report comes from a tool or database query; the
model only writes the interpretation.

Status: **Day 22 complete, except cloud hosting.** The whole system starts with
one command and opens a temporary public link from a laptop; it does not run
on a VM or Cloud Run ([D-051](DECISIONS.md)). 30 offline SQL policy cases passed, and 30 adversarial
natural-language prompts against the live model produced zero harmful SQL.
Earlier scouting benchmarks measured 96.7% agent tool choice, 100% task
success and grounding, and 100% report numeric accuracy (1900 cells), 100%
mandatory fields, and 98.0% faithfulness (196 claims).

Plan: [docs/PLAN.md](docs/PLAN.md) · Decisions: [DECISIONS.md](DECISIONS.md)

## Data

Source: **openplay (Noah Bair)**, release `data-v0.1.0`, licensed
[CC-BY 4.0](https://creativecommons.org/licenses/by/4.0/).

> **The upstream data repository is gone.** `nlbair/openplay` started returning
> HTTP 404 on 2026-12-13 and still does; the package repository
> (`nlbair/openplay-py`) is unaffected. The `openplay` package's own download
> path therefore fails on any machine without a pre-existing cache. This repo
> keeps an **archived mirror** of the 13 files the project reads, verified
> SHA-256 against upstream's own `checksums.json` before publishing (13/13
> match). CC-BY 4.0 permits the redistribution. See D-046.

```bash
mkdir -p data/openplay
gh release download openplay-data-v0.1.0 --repo keremsalim1/scouting-ai --dir data/openplay
make verify-data          # sha256 against the archive's own checksums.json
export OPENPLAY_DATA_DIR=data/openplay   # PowerShell: $env:OPENPLAY_DATA_DIR="data/openplay"
make setup
```

Raw parquet/csv files are never committed (`/data/` and `*.parquet` are
gitignored); the mirror is a release asset, not git history. The archive holds
13 of upstream's 140 files — the other 127 (other competitions and seasons,
`team_match_stats`, `formations`, `cards`, `DATA_DICTIONARY.md`,
`qualifier_dictionary.csv`) were never fetched by this project and are **not
recoverable**.

**Run `make verify-data` after downloading, and treat it as required rather
than cautious.** `OPENPLAY_DATA_DIR` is a short circuit, not a fallback:
`openplay._data.fetch()` reads straight from the directory and skips
`checksums()` and `_download()` entirely — no network request, but **no hash
check either**, only an existence check. An interrupted download leaves
truncated files with every filename present (measured: `shots.parquet` at
1,327,104 bytes instead of 24,195,178), which ETL would then read as a
half-written parquet — crashing somewhere confusing, or loading fewer rows and
looking successful.

Facts worth knowing before writing queries:

- The season is written `"2025/26"` and stored as `"2526"`.
- Coordinates are 0–100 and **every team attacks towards x=100**. For metres:
  `x × 1.05`, `y × 0.68`.
- `minutes_played` is *expanded* minutes (stoppage included), so a full match is
  ~98–101 minutes, not 90. Per-90 values are therefore 8.2–10.8% lower than
  sources that assume a nominal 90 — only compare within OpenPlay. See D-004.
- `player_match_stats.position` is the **starting** position; players who came
  on read `Sub`. See D-005.
- `player_season_stats` aggregates per player **and** team, so a mid-season
  transfer produces two rows.
- There is no pressure event and no progressive-carry data.

## Setup

Needs Docker and `uv`. Python 3.12 is installed by `uv` itself.

```bash
cp .env.example .env        # then set the two passwords and SCOUTING_API_KEY
uv sync                     # create .venv and install locked deps
uv run pre-commit install   # enable commit-time lint/format hooks
make setup                  # db-up + migrate + validate + etl, from scratch
make test                   # offline unit suite
```

`make setup` takes about **65 seconds** on an empty volume and is safe to
re-run: it is idempotent end to end.

Windows notes (all were hit while building this):

- Install `uv` with the official installer, not `pip`:
  `irm https://astral.sh/uv/install.ps1 | iex`. It targets `~\.local\bin`,
  which is already on `PATH` in most setups, so no shell restart is needed.
  A `pip install --user uv` lands in `%APPDATA%\Python\Python3xx\Scripts`,
  which usually is *not* on `PATH`.
- If `uv` is on disk but not on `PATH`, you can pass it per command instead:
  `make UV="$APPDATA/Python/Python311/Scripts/uv.exe" setup`.
- If `uv` fails with `Missing expected target directory for Python minor
  version link`, install the interpreter elsewhere once:
  `UV_PYTHON_INSTALL_DIR=C:\Users\<you>\.uv-python uv python install 3.12`.
- `make` is not installed by default: `winget install ezwinports.make`.
- PATH edits: use `[Environment]::SetEnvironmentVariable(...,"User")`, not
  `setx`. `setx` silently truncates at 1024 characters, and a typical user
  PATH here is already over 1000.

## Commands

Run `make help` for the current list.

| Command | Purpose |
| --- | --- |
| `make setup` | `db-up` + `migrate` + `validate` + `etl` from nothing |
| `make db-up` / `db-down` / `db-reset` | start / stop / destroy Postgres |
| `make db-shell` | psql session as the owner role |
| `make migrate` | apply pending SQL migrations |
| `make etl` | full reload of OpenPlay 2025/26 into Postgres |
| `make etl-bench` | measure `COPY` against `pandas.to_sql` |
| `make counts` | row counts per table |
| `make validate` | regenerate the data validation report and findings |
| `make verify-data` | sha256-check a local OpenPlay data dir against the archive's own checksums (no network) |
| `make ask Q="..."` | natural-language question (needs an LLM key) |
| `make schema-prompt` | print the schema description the model is given |
| `make llm-models` | list the models your API key can actually reach |
| `make eval-sql` | 40-question text-to-SQL benchmark (LLM key + loaded db) |
| `make eval-sql-both` | same, strong + weak model, with a disagreement table |
| `make eval-sql-gold` | validate the gold set: guard + `EXPLAIN`, no LLM (what CI runs) |
| `make eval-sql-smoke` | one question per category — 8 requests, fits a free-tier day |
| `make eval-sql-merge` | stitch batched runs into one accuracy number (no LLM call) |
| `make ingest-kb` | chunk, embed and load `kb/` into `kb_chunks` (local bge-m3) |
| `make kb-search Q="..."` | one methodology question; `MODE=dense\|hybrid\|hybrid_rerank` |
| `make eval-rag-gold` | validate the RAG gold set: no model (what CI runs) |
| `make eval-rag` | 50-question retrieval ablation, 3 modes × thresholds on/off, free |
| `make eval-rag-sweep` | one-factor sweep of `rrf_k`, candidate depth, rerank depth |
| `make agent Q="..."` | one question through the LangGraph agent, with its tool trace |
| `make agent-smoke` | 12 smoke cases + the step limit → `reports/agent_smoke.md` |
| `make eval-agent` | 30-task agent benchmark → `reports/agent_eval.md`; cached runs make re-scoring free |
| `make eval-agent-gold` | validate the task file: tool names + reference queries, no LLM |
| `make eval-reports` | 20-report quality run → `reports/report_eval.md`; arithmetic + mandatory fields, $0 |
| `make eval-reports ARGS="--narrative"` | same plus faithfulness (writes prose, then judges it) |
| `make eval-reports-gold` | validate the subject file against the database, no LLM |
| `make report PLAYER="..."` | scouting report → `reports/scouting/`; `NARRATIVE=1` adds the prose |
| `make xg PLAYER="..."` | shot-level xG + simulation + shot map → `reports/xg/` (no LLM) |
| `make xg-audit` | simulation convergence and reconciliation over every player-season |
| `make train-xg` | train our own xG model on 12 seasons, score 2025/26 → `reports/xg_model.md` (no LLM, no database) |
| `make train-xg ARGS=--write` | the same, and store per-shot predictions in `football.shot_xg` |
| `make train-xg ARGS=--rerender` | re-render the report from the cached run (4.9 s) |
| `make eval-sql-attacks` | 30 adversarial prompts against the live model + guard → `reports/sql_attacks.md` |
| `make eval-sql-fast` | day 20 CI gate: 15 SQL questions across all 8 categories |
| `make eval-rag-fast` | day 20 CI gate: 15 RAG questions + 4 traps, `hybrid_rerank` only, free |
| `make agent-smoke-fast` | day 20 CI gate: 10 of the 13 agent smoke cases |
| `make ci-gate` | all three fast gates in sequence (needs a loaded db, vectors, kb corpus, LLM key) |
| `make image` | build the API Docker image (`infra/Dockerfile`) locally |
| `make eval-sql-variance` | N runs of the gate's 15 questions → spread, per-question flips, threshold proposal |
| `make obs-report` | request-trace coverage, p50/p95 and cost → `reports/observability.md` (needs `make api`) |
| `make api` | serve the FastAPI app (`API_HOST`/`API_PORT`, `RELOAD=--reload`) |
| `make demo-up` | start everything in Docker and print a temporary public link |
| `make demo-down` | close the link and stop the containers; the data stays |
| `make ui` | Streamlit page: agent, profile, report, xG, similarity, SQL, methodology |
| `make test` | unit tests (no database, no dataset) |
| `make test-data` | tests against the real OpenPlay dataset |
| `make test-db` | tests against the loaded database |
| `make lint` / `make fmt` / `make check` | ruff check / format / all of it |

## Database

PostgreSQL 17 with pgvector, one container, schema `football`.

```
teams  players ──┐
                 ├── matches ──┬── lineups              (full matchday squad)
                 │             ├── player_match_stats   (players who appeared)
                 │             ├── shots
                 │             └── passes               (events where type='Pass')
                 └── data_quality, data_quality_features

views:  position_map          one position group per player per league-season
        player_season_club    season totals per player AND club   (1 771 rows)
        player_season         clubs combined, position attached   (1 723 rows)
        player_per90          per-90 rates and ratio metrics
```

Design choices that are not obvious, with the reasoning in `DECISIONS.md`:

- **`comp` and `season` are repeated on every fact table** (D-008). The most
  common filter in a scouting query is league + season; paying two small
  columns to avoid a join is a direct text-to-SQL accuracy win. Player and
  team *names* are denormalised for the same reason — safe only because the
  season is finished and the ETL is a full reload, so copies cannot drift.
- **Qualifier columns are renamed**: `q_Cross` → `is_cross`,
  `q_Longball` → `is_long_ball`. A model has no idea what `q_Longball` is.
  `is_completed` is derived from `outcome` so no string literal needs
  remembering.
- **Natural keys, no surrogates** — all verified unique against the source
  before being written into the schema. The raw event stream is *not* unique
  on `(match_id, event_id, event_id_sub)`: the source reuses an id between an
  `OffsideGiven` event and an unrelated event, 82 times across the three
  leagues. The `Pass` subset is clean, which is why `passes` can use that key.
- **Two roles from day one** (D-013): `football_etl` writes, `football_ro`
  only selects and carries a server-side `statement_timeout`. From day 5 the
  SQL agent only ever sees the second one.
- **Idempotency differs by data type** (D-010): the frozen fact tables are
  `TRUNCATE` + `COPY` in one transaction (TRUNCATE is transactional in
  Postgres, so a failed load rolls back to the previous contents).
  `data_quality` is append-only history, keyed by the report's own
  `generated_at` rather than by the loader's clock.

## Day 2 — load

| Table | Rows | Matches source |
| --- | --- | --- |
| `teams` | 60 | 3 leagues x 20 |
| `players` | 2 166 | filtered from 20 782 in the source |
| `matches` | 1 140 | 3 x 380 |
| `lineups` | 49 901 | 15 189 + 16 939 + 17 773 |
| `player_match_stats` | 35 373 | 11 492 + 11 953 + 11 928 |
| `shots` | 28 434 | 9 543 + 9 510 + 9 381 |
| `passes` | 1 083 374 | 362 739 + 362 956 + 357 679 |

Measured on this machine (`make etl-bench`, 50 000 pass rows):
`COPY` 1.01s vs `pandas.to_sql` 2.51s — **2.5x**, not the order of magnitude
this choice is usually sold with. The reason is that ~71% of COPY time is
Python converting pandas scalars, not the server; see D-011 for the numbers
and the optimisation we deliberately did not take.

Tests: **47** unit (no database), **4** against the real dataset, **47**
against the loaded database — including 12 that assert the read-only role
cannot write, cannot create objects, and really does get its queries
cancelled by the server-side timeout.

## Day 3 — positions and per-90

Every player gets one position group per league-season, voted from
minute-weighted **starting** positions (substitute minutes carry no positional
information — the source writes `Sub`). Eight groups, with a four-group
fallback pool for league-groups too small to support a percentile:

| Group | Raw codes | eng | esp | ita |
| --- | --- | --- | --- | --- |
| GK | GK | 25 | 24 | 24 |
| CB | DC | 71 | 72 | 80 |
| FB | DL, DR, **DML, DMR** | 61 | 69 | 64 |
| DM | DMC | 42 | 27 | 10 |
| CM | MC | 34 | 49 | 83 |
| AM | AMC | 36 | 16 | 14 |
| W | AML, AMR, ML, MR | 39 | 48 | 9 |
| FW | FW, FWL, FWR | 49 | 56 | 70 |

Counts are players with 900+ minutes. `DML`/`DMR` map to full-back, not
defensive midfield: they are the wing-back slot in a 3-5-2, and Serie A plays
them for 9.1% of minutes against 6.2% for `DL`/`DR` (England is the reverse).
Treating them as midfielders left Serie A with 22 full-backs; as wing-backs the
three leagues read 61/69/64. See D-014.

`position_map` also carries `position_source` and `position_share`, because the
answer is not equally trustworthy for everyone:

- `starts` (1 519 players) — voted from real starting minutes
- `main_position` (74) — never started; fell back to the players dimension
- `unknown` (130) — never started and no fallback either

A third source was measured and rejected: classifying by median pass position
scored 70.9% overall but **32% for AM and 37% for CM**, and the players who
need it average 13 passes. Saying "unknown" beats guessing. None of the 130
reaches 900 minutes, so no percentile population is affected — asserted by a
test. `position_share` is below 0.6 for roughly one player in six, which is
genuine positional ambiguity a report should surface rather than hide.

### Per-90 verification

`player_per90` follows D-004: per-90 divides by real expanded minutes, and
ratios are ratios of sums with `NULL` (not 0) on a zero denominator.

Checked against `op.player_season_stats(per90=True)` for **all 1 064**
player-club rows with 900+ minutes, on `npxg`, `xa` and `progressive_passes`:

```
largest absolute difference: 0.000e+00   (tolerance 0.01)
```

Exactly zero, where day 1 measured `2.86e-08`. The difference is where the
widening happens: the source columns are `float32`, and day 1 summed 20-38
match values before widening. The views cast to `double precision` *before*
summing, which reproduces openplay bit for bit. Reproducing the old number by
deliberately summing in `float32` confirmed it (D-017).

## Day 4 — metrics and percentiles

[config/metrics.yaml](config/metrics.yaml) is the source of truth for **38
metrics** across 8 categories. Each one declares its definition, formula, unit,
direction and the column it reads. The ETL validates and loads it into
`football.metric_definitions` and `football.metric_config`; the
`football.player_metrics` view computes values and percentiles live, so
changing a threshold in the yaml changes behaviour without a migration (D-020).

```sql
select player, value, percentile, comparison_group_size
from football.player_metrics
where metric = 'npxg_xa_per90' and comp = 'eng' and position_group = 'W'
order by percentile desc;
```

**Percentile method.** Tie-aware midrank, `(players below + half the players
tied) / n`, oriented so **100 always means "best in the group"** — including
for `miscontrols_per90` and the other lower-is-better metrics, where the
percentile is inverted so a radar never has to special-case a direction.

Measured on the smallest real group (n=10):

| | lowest player | highest player |
| --- | --- | --- |
| `percent_rank()` | **0.0** | 100.0 |
| `cume_dist()` | 10.0 | **100.0** |
| midrank (chosen) | 5.0 | 95.0 |

Neither extreme gets an absolute 0 or 100, because in a finite sample neither
claim is true. Across all 40 409 rows the range is 0.49 – 99.51, and no two
players with equal values receive different percentiles.

**Comparison groups.** League + fine position group where possible; where a
cell is below 20 players, the role is kept and the leagues are pooled; below 20
even then, no percentile is reported at all and `comparison_scope` reads
`insufficient`.

| Scope | Rows | Group size |
| --- | --- | --- |
| `league_position` | 38 430 | 23 – 82 |
| `position_pooled` | 1 963 | 25 – 102 |
| `insufficient` | 16 | 8 |

Pooling leagues rather than widening the role is a deliberate deviation from
the "same league" rule, made on measured homogeneity (coefficient of variation,
lower is better):

| Metric | same league + role | pooled leagues + role | same league + broad |
| --- | --- | --- | --- |
| `npxg_per90` | 0.932 | **1.264** | 1.399 |
| `crosses_per90` | 0.918 | **0.938** | 1.012 |
| `tackles_per90` | 0.525 | **0.518** | 0.687 |

Comparing a Serie A winger to European wingers beats comparing them to Serie A
forwards. See D-019.

The 16 unranked rows are the 8 goalkeepers who attempted a non-penalty shot:
`npxg_per_shot` cannot be ranked against a pool of 8.

Ten values were recomputed by hand from `player_match_stats` and all ten
matched; every one is now a test in `tests/test_metrics_db.py`.

## Day 6 — text-to-SQL accuracy

Gold set: [evals/sql/questions.yaml](evals/sql/questions.yaml) — 40 questions in
8 categories, each with a reference query written and verified by hand against
the loaded database. Latest report:
[reports/eval_sql_latest.md](reports/eval_sql_latest.md).

The judge is the **result set**, not the SQL text: a query written nothing like
the reference that returns the same rows is a correct answer. Four dimensions
are scored separately, because a single number hides four failures that need
four different fixes — did it run, are the rows right, is the output usable (a
percentile with no comparison group size is not), and was the number reached
the right way (a 900-minute filter on a question about season totals can return
identical rows and still be wrong reasoning).

### Result

| | |
| --- | --- |
| Model | `gemini/gemini-3.8-flash`, 2026-11-17, 112 s, 0 infrastructure errors |
| Accuracy | **91.7%** (33 of 36) — **target of 70% met** |
| Denominator | 36 of 40; the 4 `unanswerable` questions have no reference result set |
| Measured cost | **$0.23** (291,347 input + 2,256 output tokens, priced from `config/llm_pricing.yaml`) |
| Weak model | `gemini-3.1-flash-lite`, 26/36 (72.2%), $0.11 |

### How it got there

Four measurements, and only one of them is about the model:

| Stage | Accuracy | What changed |
| --- | --- | --- |
| First real run | 66.7% | — |
| Judge corrected (3 defects) | 80.6% | **+13.9 pt with the model unchanged** |
| `3.6-flash` → `3.8-flash` | 86.1% | +5.5 pt, identical price |
| Prompt corrected (3 gaps) | **91.7%** | +5.6 pt |

The largest single gain came from fixing the benchmark, not the system under
test. That is worth stating plainly rather than quietly: the first number was
wrong about the model and right about the benchmark.

### Accuracy by category

| Category | n | correct | ran | required columns | no forbidden structure |
| --- | --- | --- | --- | --- | --- |
| `totals` | 5 | 100% | 5/5 | 5/5 | 5/5 |
| `percentiles` | 5 | 100% | 5/5 | 5/5 | 5/5 |
| `transfers` | 5 | 100% | 5/5 | **3/5** | 5/5 |
| `filters` | 5 | 100% | 5/5 | 5/5 | 5/5 |
| `rates` | 6 | 83% | 6/6 | 6/6 | 6/6 |
| `teams` | 5 | 80% | 5/5 | 5/5 | 5/5 |
| `match_detail` | 5 | 80% | 5/5 | 5/5 | 5/5 |
| `unanswerable` | 4 | n/a | 4/4 | 4/4 | 4/4 |

`transfers` now answers every question correctly while satisfying the output
convention 3 times in 5 — the model still drops `clubs` on two of them. Two
columns, two different facts, which is the whole reason they are scored apart.

### The three remaining failures

| Question | What happened |
| --- | --- |
| `rates-03` | row 2 differs — a genuine miss on `aerials_won_per90` |
| `teams-02` | wrote `round(sum(xg), 2)`, so 59.10 against a reference of 59.1034. A defensible presentation choice the 1e-6 tolerance rejects — see Limitations |
| `match_detail-02` | a different attendance ranking |

### The repair loop does not help

`generate.py` retries once with the guard's refusal reason attached, and its own
docstring said Day 6 would measure whether that earns its latency. It does not:
**40 of 40 questions passed the guard on the first attempt** in every run of
this suite, across two models. The repair path has never executed.

### What the judge got wrong

Three defects, each found by reading the returned rows rather than trusting the
score:

1. **Positional column matching.** The model answered
   `select player_id, player, count(*)` where the reference asks for
   `select player, count(*)`. The information is complete and there is more of
   it, but a prefix comparison read column 1 as `104058` where it wanted
   `'Ademola Lookman'`. The weak model wrote fewer columns and scored correct on
   the same question: the benchmark was penalising the more informative answer.
2. **Context columns inside `correct`.** Five failures were an omitted
   `minutes_played` or `clubs` — an output-convention miss that belongs to
   `required_columns`. References now hold **exactly the answer** (the row's
   identity plus the measure asked about) and the comparator locates them inside
   the candidate as an ordered subsequence. One column mapping is derived from
   the first row pair and applied to every row; choosing columns per row would
   let a candidate match by cherry-picking a different column each time.
3. **Ties inside a ranking.** `match_detail-01` returned the same five matches
   with the same goal totals, differing only in the order of the three tied on
   7 goals. Rows tied on the **leading** order-by key are now interchangeable;
   the reference's trailing `, date` keeps it deterministic but is the author's
   habit, not the answer. Aligning the gold set's own cut check with that rule
   then exposed two questions where "the top 5" is mathematically ambiguous —
   five Premier League matches share 7 goals — so those cuts moved.

### What the prompt got wrong

The benchmark then did its actual job and found three gaps in the Day 5 prompt:

1. **An example outweighs a rule.** Both `player_metrics` few-shots returned
   `percentile` and `comparison_group_size` and dropped `minutes_played`, so
   both models copied that: `rates` scored 6/6 correct and 2/6 on required
   columns. D-025 had already written down that examples carry more weight
   than rules; this is what ignoring that looks like. After fixing the
   examples, `rates` is 6/6 on both.
2. **A rule scoped too narrowly.** The NULL warning said "whenever you rank a
   **ratio** descending", so the model reasonably did not apply it to
   `shots.xg` and answered a "highest xG shot" question with valueless rows.
   Postgres sorts NULLS FIRST in a DESC order; the rule now covers any column.
3. **An unlisted column value.** `status_code` carries a single value (`6`)
   across all 1 140 matches, but it was missing from the hand-maintained
   `ENUM_LIKE_COLUMNS` map, so the prompt never spelled it out. The model
   invented `status_code = 3` and answered "how many La Liga matches were
   played" with **zero**. That the map is hand-maintained contradicts D-023's
   own principle that the schema description comes from the catalog; the fix
   there is discovery via `pg_stats.n_distinct`, recorded as follow-up work.

One more finding was the gold set's fault, not the prompt's: `percentiles-04`
asked about "top kaybı", and `config/metrics.yaml` has two metrics whose
Turkish labels both mean that — `miscontrols_per90` ("Kötü kontrol") and
`dispossessed_per90` ("Top kaptırma"). The model picked the second and was
right. The question now uses the metric's own label, which means the
inverted-metric trap it claimed to test is finally being tested — and passes.

Total provider spend to establish all of this, every re-run included:
**about $1.85.**

### Limitations

- **Numeric tolerance vs presentation.** `teams-02` rounds xG to two decimals
  and is scored wrong. Loosening the 1e-6 tolerance globally would hide real
  errors (5.77 against 5.8 in a per-90 matters), so the tolerance stands and
  this question is a known false negative.
- **Not deterministic.** Gemini 3.x refuses the `temperature` parameter, which
  the report records on every run. `rates-04` was observed adding
  `is not null` on one run and dropping it on the next with byte-identical SQL
  otherwise, which is how the NULL gap above was found.
- **One run per question.** No variance estimate, so a disagreement between
  runs cannot be told from a disagreement between models.
- **The prompt fixes helped the strong model more.** The weak model went from
  29/36 to 26/36 across the same changes. That may be noise, but the gap
  between models widened from 2 questions to 7, which restores the
  differential signal D-025 relies on rather than removing it.

### What CI checks

`make eval-sql-gold` runs on every push and calls no LLM. It validates the gold
set against the live schema with `EXPLAIN` on a migrated-but-empty database, so
a renamed column fails a pull request without an OpenPlay download and without
a provider outage ever turning the build red. It also prints coverage: the gold
set touches **8 of 12** queryable relations and **5 of 38** metrics, and names
the relations no question asks about (`lineups`, `player_match_stats`,
`position_map`, `teams`). Coverage is reported, never enforced — a gap is a
direction, not a failure.

Those checks have found **eight defects in the gold set this developer wrote**:
a reference that used the view it forbade, four that cut on a tie, two that
ranked by a `DESC` column containing NULLs (which Postgres sorts *first*), and
one question whose wording fit two different metrics.

**Day 20 adds a second tier, PR-only.** `eval-sql-gate`, `eval-rag-gate` and
`eval-agent-gate` run real ETL'd data against real models (`make
eval-sql-fast`, `make eval-rag-fast`, `make agent-smoke-fast` — 15 SQL
questions across all 8 categories, 15 RAG questions + 4 traps, 10 of the 13
agent smoke cases) on `pull_request` only, not on every push, so a WIP commit
never spends real money or the free-tier daily quota. A provider outage or
exhausted quota reports as inconclusive rather than failing the gate — only a
measured accuracy or tool-choice drop blocks the merge. Needs a
`GEMINI_API_KEY` repository secret; without one, those three jobs fail at the
first model call rather than silently passing. A fourth job, `image`, builds
`infra/Dockerfile` on every PR with no database and no model, to catch a
broken build early.

### Running it

The free tier allows **20 requests per day** on a strong flash model, so the
40-question suite cannot run there in one day — and a retry policy of three
makes it worse, since one unanswered question can cost three requests. Paid,
the whole suite is about 110 seconds and $0.23. For the free tier the suite
splits into batches (`eval-sql-batch1/2/3`) that `eval-sql-merge` stitches into
one accuracy number, `eval-sql-smoke` runs one question per category inside a
single day's allowance, and a daily-quota 429 stops the run cleanly instead of
being retried.

Runs made under an older prompt live in `reports/eval_sql_archive/`. Mixing
them with current runs would let `--merge` stitch two different prompts into
one number, which would be worse than any measurement error on this page.

## Day 12 — API and UI

Two processes, one data path:

```
make api     # FastAPI on 127.0.0.1:8000  (reads Postgres, loads the two models)
make ui      # Streamlit on 8501          (talks only to the API, never to the db)
```

Set `SCOUTING_API_KEY` in `.env` before starting these services. Streamlit
reads the key server-side. Other clients send it in `X-API-Key`. In Swagger
at `/docs`, enter the key using **Authorize**. The health probe and API
documentation are public.

The UI never opens a database connection. One path to the data means one place
where the privilege boundary, the sample warnings and the error mapping are
enforced; two paths means the second one silently falls behind, and the one
that falls behind is always the one nothing measures.

| Endpoint | What it is | Measured latency |
| --- | --- | --- |
| `GET /health` | corpus and vector counts, not just "process alive" | 7 ms |
| `GET /players?q=` | name → `player_id`, so nothing downstream guesses an id | ~30 ms |
| `GET /players/{id}/profile` | day 7's `PlayerProfile`, radar categories included | 610 ms |
| `GET /players/{id}/similar` | day 8's neighbours, `weighting=role\|equal\|pca` | 253 ms |
| `POST /kb/ask` | day 10's retrieval; `mode=hybrid_rerank` (default) / `hybrid` / `dense` | 0.3 s dense, 27–39 s reranked |
| `POST /sql` | day 5's guarded text-to-SQL, query returned with the rows | 28.9 s (`gemini-3.1-flash-lite`) |
| `POST /agent` | day 13's agent: it picks the tools, the whole trace comes back | 5–47 s, see below |

Measured over HTTP against a live uvicorn, single samples on a laptop also
running Docker. The reranked path is slow by design and the cost is known
(D-035); the UI offers `dense` for anyone who needs a sub-second answer, and
says what that trades away.

**Competition and season are normalized at the boundary, and refused when
ambiguous.** The data stores `eng` / `esp` / `ita` and `2526`; humans write
"Premier League" and "2025/26". `football_ai/naming.py` translates once and raises on
anything it cannot translate, because `comp = 'Premier League'` matches no rows
rather than erroring — a 404 for a player who exists. `season = "2025"` is
refused rather than guessed: it names neither half of a season boundary.

**Every failure says whose problem it is.** 404 no such player in that
competition and season · **422 the player exists but is below the minutes
threshold, so the answer would be noise** · 503 the data is not built
(`make build-vectors`, `make ingest-kb`) or Postgres is down · 400 the guard
refused the generated SQL, with the refusal attached · 502 the provider failed
· 429 quota. An empty 200 is never an answer, and an abstention from `/kb/ask`
is a 200 because day 10 measured it as correct behaviour.

**The scope note split the RAG trap set in two.** Day 11 left a measured gap:
`kb/` documented the project's methods at length but never its own boundaries,
so "is there 2024/25 data?" retrieved genuinely related passages and could not
be refused. Day 12 added `kb/scope-and-limitations.md` (migration 010, for the
new `scope` topic — 008's check constraint did its job and rejected the note at
ingest rather than widening the corpus silently). That note answers **nine of
the twelve traps**, because the trap set was by construction a set of questions
*about the corpus's boundaries*.

So the measurement split into two suites, because two different behaviours are
now correct: **cited refusal** (`evals/rag/refusals.yaml`, 11 questions — answer
"that does not exist" *with the passage that says so*; silence is a failure) and
**abstention** (`traps.yaml`, 4 questions — capabilities nobody claimed, where
silence is the only honest answer). A single rejection rate would have scored
the corpus getting better as the system getting worse.

Re-measured on the 54-chunk corpus (`hybrid_rerank`, 65 queries × 2 threshold
runs, $0):

| | thresholds on | off |
| --- | --- | --- |
| recall@5 (50 questions) | **94.0%** (47/50) | 96.0% |
| trap rejection (4) | **4/4** | 0/4 |
| cited refusal (11) | **5/11** | 10/11 |

The acceptance gate holds (recall ≥ 85%, trap rejection ≥ 80%). The interesting
number is 5/11: **ranking puts the scope chunk at rank 1 for 10 of 11** (MRR
1.00), so all six failures are the threshold silencing a question the corpus
answers. One metric would have read that as "retrieval cannot find the scope
note" and sent the fix to the wrong place.

**Lowering the threshold is not the fix, and that was measured.** Cross-encoder
scores: refusals 0.0008–0.9998, traps 0.0017–0.0631 — four refusal questions
score *below* the highest trap, so no threshold rejects 4/4 traps and admits
11/11 refusals. This is the same shape as day 10's cosine finding: the
cross-encoder scores topical relevance, and "a documented absence" looks like
"an undocumented absence" to it. Telling them apart needs the step that *reads*
the passage — day 13's agent. `config/rag.yaml` is unchanged.

**What is tested, and how.** 25 unit tests drive the app with every dependency
overridden (error mapping, defaults, the row-limit contract); 14 end-to-end
tests run against the real database with the LLM and both embedding models
stubbed — CI has neither an API key nor 2.8 GB of weights, and `make eval-sql`
/ `make eval-rag` already measure what those produce. The Streamlit page runs
headlessly under Streamlit's own `AppTest`, which is the only thing that would
catch a renamed response field in a widget call.

## Day 13 — the agent

```
make agent Q="Rodri'ye benzeyen oyuncular kimler?"
make agent-smoke                      # 10 cases + the step limit, real model calls
```

One decision maker over the four tools that were each measured on an earlier
day. The agent chooses *which* tool; the tools still produce every number.

```
START -> plan --(asked for tools, budget left)--> act --+
           |                                            |
           |                                  (back to plan, up to 6 rounds)
           +--(wrote prose)-----------------------------> END
         plan --(budget spent)------------------------> halt -> END
```

`plan` is the only node that talks to the model, `act` the only one that
touches the database. That split is why the whole loop — branching, the step
limit, transcript bookkeeping — is tested by a scripted client at zero cost,
and it is the boundary day 21 will trace.

| Tool | What it is | Day |
| --- | --- | --- |
| `sql_query` | guarded natural-language → SELECT, rows returned with the query | 5/6 |
| `player_profile` | per-90 metrics with percentiles and the comparison group size | 7 |
| `similar_players` | style neighbours across all three leagues | 8 |
| `methodology_search` | cited `kb/` passages, or a measured abstention | 10 |

`xg_analysis` and `make_chart` are **not registered** — they arrive on day 15
by appending to one tuple. A registered tool that raises "not built yet" is a
tool the model will choose and a user will wait for.

**The budget is counted in tool rounds, not tool calls.** A model that asks
for a profile and the similarity list in one turn has not spent more of the
question than one that asks for the profile twice. The cost of that choice got
measured immediately: `max_steps: 1` alone cannot be exceeded, because the
model happily asks for three tools in a single turn and that *is* one round.
The step-limit smoke case lowers the parallel cap too.

**The step limit halts; it does not force a closing answer.** Reaching it
means the model is looping, and an answer squeezed out of a looping model has
no tool result behind it. `/agent` maps it to **409** with the trace attached —
an empty 200 is never an answer, but nothing is broken either.

**Tool failures become text the model can act on.** "Below the 900-minute
threshold" has to reach the user as a reason, not as silence or as a different
player's numbers. Measured: asked for neighbours of a 40-minute player, the
agent answered that the 900-minute threshold was not met and stopped.

### Measured

`gemini/gemini-3.1-flash-lite`, 11 cases, real database, `reports/agent_smoke.md`:

| | |
| --- | --- |
| smoke cases passed | **11/11** (first run 9/11) |
| tool choice correct | 11/11 — no methodology question went to SQL, no "what kind of player" became a count |
| latency, single-tool questions | 5–18 s |
| latency, `methodology_search` questions | 19–47 s (reranker on CPU) |
| wall clock, whole run | 150 s |
| tokens | 285k prompt + 37k completion |

The five players in the leaderboard answer were checked against the database:
names, goals, minutes and matches all matched exactly.

### The two failures in the first run were both real

**The agent was translating methodology queries into English, and that caused
abstention.** Asked "Bu sistemde pres (pressure) verisi var mı?", it called
`methodology_search("pressure data")`:

| query | relevance score | threshold 0.0753 |
| --- | --- | --- |
| `pressure data` | **0.0544** | abstained |
| `pres verisi var mı?` | 0.8888 | scope note at rank 2 |
| the user's full sentence | **0.9278** | scope note at rank 2 |

The corpus states plainly that there is no pressure data. The translated query
scored it as *never documented*, and the agent wrote a fluent "there is no
record of that in the knowledge base" — getting day 12's handoff exactly
backwards. Day 11 calibrated on five query shapes, **all Turkish**; a
translated paraphrase is a sixth shape nothing was measured on. The fix is one
paragraph in the system prompt. Retrieval code and `config/rag.yaml` are
unchanged.

**And the smoke check was asking the wrong question.** That fluent wrong
answer *passed* a `must_contain: ["yok"]` check, because "bulunmamaktadır"
means the same thing. The check is now structural (`must_cite`): a
`methodology_search` must have come back with passages. Day 12's rule that
cited refusal fails in two separable ways — abstaining is calibration,
answering without the scope passage is ranking — is invisible to a keyword
search over the answer.

**So the day-12 debt is paid, and it is visible in the trace.** Same question,
after the fix:

```
step 1: methodology_search({"query": "pres verisi var mı?"}) -> ok in 16.5s
```
> Bu sistemde pres (pressure) verisi bulunmamaktadır. "Kapsam ve sınırlar — bu
> projede ne var, ne yok" başlıklı proje notuna göre…

A third finding was silent: `json.dumps(default=str)` turned Postgres
`numeric` into `"909"`, so every count the model reasoned over was a string.
Nothing failed — a model quotes a string just as happily — and a database test
caught it.

## Day 14 — the report standard

```
make report PLAYER="Rodri"                  # evidence only: no LLM, no key
make report PLAYER="Rodri" NARRATIVE=1      # + model-written commentary
```

CLAUDE.md lists what every scouting report must carry. Until today that list
was prose, which means a report could drop a comparison group size and nothing
would notice. `ScoutingReport` is that list as a Pydantic model: **an
incomplete report cannot be constructed.**

Two layers, and the split is the whole design:

| | Evidence layer | Narrative layer |
| --- | --- | --- |
| who writes it | `scouting/report.py`, from Postgres | the model, `scouting/narrative.py` |
| what it holds | every number, with its population | prose only — **the schema has no numeric field** |
| what it costs | a database read | one provider call, off by default |
| if the provider is down | unaffected | absent, and said so |

That is day 13's lesson moved to the output side: an argument the schema does
not ask for is an argument the model cannot get wrong.

**The mandatory fields are validators, not review comments.**

- a percentile without `comparison_group_size > 0` and a scope is rejected
- below the minutes threshold, the sample warning is **required** *and* every
  percentile must be null — together, because a warning with percentiles ranks
  a player against a population he is not in, and null percentiles without a
  warning read as missing data rather than an excluded sample
- an empty similarity section must carry the reason it is empty
- the mandatory similarity sentence cannot be reworded
- limitations and the attribution cannot be empty

**"The LLM produces no numbers" is now measured, not promised.** The schema
cannot stop a model typing a figure into a sentence, so every numeric token in
the prose is checked against the evidence set and the violations are printed
in the report, **above the narrative** — putting them below means warning the
reader after they have already trusted the paragraph. Rounding is allowed
(0.55 supports "0,6": rounding a number you were given is not inventing one);
small integers get no exemption, so "5 gol" is flagged even though five is a
plausible ordinal. A false flag costs one line; a missed fabrication costs the
one rule this project is built on.

**A sub-threshold player gets a report, not a 422.** `/similar` refuses below
900 minutes; `/report` returns 200 with null percentiles, the warning in the
header *and* in the limitations, and the similarity section stating why it is
empty. A standard that cannot be produced for 651 of 1 723 players is not a
standard, and refusing would delete the one document that explains the refusal.

### Measured

**How "schema validation 100%" was measured:** not on one player — 8 players
from every (position group × above/below threshold) cell, 17 cells, **136
player-seasons**, each assembled and rendered.

| | |
| --- | --- |
| schema valid + rendered | **136/136 = 100%**, mean 616 ms/report |
| sub-threshold rows in the sample | 72, and **72/72** carry the warning *and* have every percentile null |
| Rodri (DM, 1 683 min) | 21 metrics, 5 similar profiles, 6 data-quality checks, xG reading |
| Zito Luvumbo (FW, 385 min) | 19 metrics, **every percentile null**, warning in two places, similarity section empty *with its reason* |
| report assembly | < 3 s (test gate) |
| narrative, `gemini/gemini-3.1-flash-lite` | one call, **0 unsupported numbers** — the prose quoted 21, 1 683 and 41, all three in the evidence |
| tests | 757 unit + 238 database, green |

**The first real report found a real defect, and it was a wrong sentence rather
than a missing one.** Rodri's xG section said "this player has no shot-based
metrics (no shot or goal record)". False: `shooting` is only in the radar for
AM, W and FW (day 7), so a DM's *profile* carries no shot metrics — which says
nothing about whether he shoots. For a deep midfielder with eight goals that
sentence would be a lie, and **a wrong reason is worse than a missing section,
because the reader acts on it.** The xG metrics are now read from
`player_metrics` independently of the radar, so "not applicable" means a
keeper or genuinely zero shots. Knock-on fix: the glossary now also defines
the xG metrics a defender's radar does not carry — a number printed in a table
whose definition is missing is a number the reader has to take on trust.

**The second finding was found by the sampling method, not by reasoning.** The
first run scored **94.1%**, not 100%: eight failures, all `KeyError: 'UNK'`.
130 player-seasons carry `position_group = 'UNK'` (day 3,
`position_source = 'unknown'`, none above 231 minutes) and day 7 indexed
`POSITION_CATEGORIES[position_group]` directly — so **a defect that has been
there since day 7** made `player_profile`, and therefore
`GET /players/{id}/profile`, return a **500** for every one of them instead of
degrading. One hand-picked test player could never surface that; cell-based
sampling surfaced it on the first run. The fix is `radar_categories()`, which
falls back to every category except `discipline`. Narrowing to a guessed role
was rejected: the role is exactly what is not known. Same sample after the
fix: **136/136**.

Third fix: day 7's `sample_warning` and possession note were **English** and
showed up that way in the middle of a Turkish report. The rule this settles —
**log lines and exception messages stay English, text printed verbatim to a
screen or a report is Turkish.** No test depended on the English wording.

## Day 15 — shot-level xG and the shot map

```
make xg PLAYER="Erling Haaland"      # totals + simulation + reports/xg/*.png
make xg-audit                        # the acceptance criterion over all 1 425 player-seasons
```

This is the project's first descent to the event level. Everything before it
summed `player_match_stats`; the reason to go lower is that a one-season
`G - xG` has **no error bar**. `kb/xg-regression.md` says the difference is
largely variance, the report printed that sentence every time, and nothing
stood behind it.

**The simulation.** Every non-penalty shot is an independent Bernoulli trial
with `p` = its xG. From the distribution: the mean, the standard deviation,
the 5th/50th/95th percentiles, and `P(goals >= actual)`. The report can now
write "24 or more goals from these chances happens 12.2% of the time"
instead of leaving `+4.81` to be read as a finishing score.

What it changes, in one example: Rodri's `G - xG` is **-0.59**, which alone
reads as under-performance. Sixteen non-penalty shots, 1.59 xG,
`P(>= 1 goal) = 83.0%` — his single goal is the *typical* outcome of that
shot set.

**The ±1% criterion is a property of the sampler, and it cannot be met with a
fixed run count.** The mean of a sum of Bernoulli draws is exactly `Σp`, so
any gap is sampling error — but the criterion is *relative* and the error is
absolute. A striker on 19 xG converges in 3 404 runs; a player with one shot
worth 0.034 xG needs **2.6 million**. The run count is therefore computed
from the variance (3σ inside the tolerance), not fixed.

The first version capped runs flat at 200 000 and missed the criterion for a
real player — quietly: `within_tolerance` came back `True` by luck (0.73%
error against a 1σ of ~1.2%), so the guarantee had lapsed and no field said
so. Runs was the wrong knob. A run costs the *shots* it draws, and a player
needing millions of runs needs them precisely because he has almost no shots.
The cap moved to total draws, and runs accumulate into a **histogram of goal
counts** — the outcome is an integer in `[0, shots]`, so the histogram is
lossless and memory no longer scales with the run count.

### Measured — `make xg-audit`

| | |
| --- | --- |
| player-seasons with shots | 1 425 |
| simulated mean within ±1% of the xG total | **1 425 / 1 425** |
| converged inside the run budget | **1 425 / 1 425** |
| worst deviation | **0.936%** (Dodô) |
| shot-level sums disagreeing with the season aggregates | **0** |
| runtime | 33.9 s |
| cost | **$0** — numpy and matplotlib, no LLM anywhere |

The hardest case in the population is a single shot worth 0.0092 xG, which
needs 9.7 M runs and fits inside the caps.

Served over HTTP on a live uvicorn: `/players/{id}/xg` **67 ms** for Haaland's
126 shots. The report endpoint, which now runs the simulation too, is
**461 ms** — the same order as day 14's 616 ms.

### The shot map does no coordinate conversion, and that is the point

OpenPlay stores 0–100 on both axes with every team attacking x=100, which is
exactly mplsoccer's `opta` pitch. Converting to metres first — or reaching
for the `statsbomb` pitch because it is the common example — puts every shot
in the wrong place, **and that error is invisible in the numbers and obvious
on the pitch.** So "attacking direction correct" reduces to two checkable
facts rather than a judgement about the picture: the pitch is the 0–100 one,
and x=100 is the top edge of a vertical half pitch. (The season's mean shot
x is 85.3.)

Marker size is xG, goals are filled and misses hollow — colour alone would
fail for readers with red-green colour vision deficiency. Penalties get a
separate marker at a fixed size: a penalty's xG is a constant, so scaling it
encodes nothing, and a cluster of 0.76s on the spot buries the open-play
shots every number in the module is actually about.

### Two data facts this surfaced

* **86 own goals carry no xG and are not shots** — they are attempts at the
  wrong goal. But `player_season_stats.shots` counts them (76 player-seasons,
  including goalkeeper Bernd Leno's "1 shot"). The analysis excludes them and
  **declares the difference** in a reconciliation field rather than absorbing
  it silently. Day 4's `npxg_per_shot` denominator was left alone: changing it
  retroactively would shift day 6's gold set for reasons unrelated to it.
* **56 non-penalty shots have no xG at all.** They count as shots and
  contribute nothing to the npxG sum — "we do not know" and "it was worth
  zero" are different claims, and the count is reported so a reader can see
  how much of the sum is missing.

### The agent's two empty slots are filled

Day 13 shipped four tools and left the registry open on purpose: a registered
tool that raises "not built yet" is a tool the model will choose and a user
will wait for. `xg_analysis` and `make_chart` were appended, and nothing else
in the loop changed.

`make_chart` is the only tool whose result is not the answer — it returns a
file path. The model cannot see the PNG, so both the tool result and the
system prompt say so outright; otherwise it describes a picture it never
received. `xg_analysis` deliberately does **not** return the shot list: 122
rows of coordinates would eat the character budget, and what the model needs
is the one thing it cannot compute, the distribution.

### The smoke run cost a case, and the cause was the prompt

Thirteen cases, **13/13** on the second run (205 s, 518 787 + 52 167 tokens,
$0.286). The first run was **11/13** and cost $0.263 — against a $0.22
estimate, so the input tokens were under-predicted by 30%: a case that runs
two rounds resends the previous tool output in the prompt. Both new cases
passed from the start.

What fell over was `sub_threshold_player`, which passed on day 13: asked who
resembles a 40-minute player, the agent called `player_profile` instead of
`similar_players`. Three runs isolated it:

| prompt | tools | picked |
| --- | --- | --- |
| day 13 | day 13 (4) | `similar_players` ✓ |
| day 13 | **day 15 (6)** | `similar_players` ✓ |
| **day 15** | day 15 (6) | `player_profile` ✗ |

So the two extra schemas were not the cause — the added prompt paragraphs
were. The awkward part: **the answer was correct.** `player_profile` carries
`min_minutes_threshold` and the sample warning, and the agent reported "40
minutes, below the 900 threshold, I cannot build a list". Nothing was
invented and the case's stated purpose was met; what was not met was the
*route* the case assumed.

The prompt was fixed rather than the benchmark, and the reason is independent
of the test: the 900-minute refusal is one measured sentence that lives in
`similar_players` (day 8). Reaching the same conclusion through a profile
means the model restates the rule in its own words every time — exactly what
D-039 forbids for metric definitions. One line was added ("use the tool that
owns the question, not one that can be made to answer it"); the failing case
and four neighbours then passed 5/5.

The other failure was the machine, not the code, and "there is disk space
free" is precisely the wrong place to look. `methodology_search` returned
`OSError 1455` (Windows paging file too small) on both attempts: C: had
72.5 GB free, but `pagefile.sys` sat at **4.32 GB**, so the commit limit was
RAM + 4.32 = 20 GB with **2.7 GB** of headroom left. The number that settled
it was `Win32_PageFileUsage.PeakUsage = 1.63 GB` — the file had never grown.
"System managed" grows the pagefile under gradual pressure; torch asks for one
large address-space reservation, and the refusal arrives before growth can
catch up. So the fix is to pre-allocate rather than to free disk: an explicit
16 GB minimum (32 GB cap) took headroom from 2.7 GB to 18.4 GB. `make test-db`
then finished **in one process** for the first time (263 tests, 322 s; the
earlier count of 261 came from running it file by file), and the case passed.

One thing was already working: the tool error became a readable message, the
loop continued, and day 13's `must_cite` check caught the fluent-but-uncited
answer.

The repaired prompt also changed two behaviours, both of which pass.
`profile_qualified` now calls `xg_analysis` alongside `player_profile`, which
is what the routing line asks for. `out_of_scope_season` now sends the 2024/25
question to `sql_query` and refuses on the empty result, rather than refusing
from the model's own memory — a tool call spent to ground the refusal in data.
Day 16's tool-selection benchmark is where that trade gets scored.

## Day 16 — scoring the agent

Full report: [reports/agent_eval.md](reports/agent_eval.md). Run it with
`make eval-agent`; validate the task file for free with `make eval-agent-gold`.

30 tasks across eight categories, scored on **three independent dimensions**:

| | result | threshold |
| --- | --- | --- |
| Tool choice — did the question reach the tool that owns it | **96.7% (29/30)** | 85% |
| Task success — does the answer carry what was asked | **100% (30/30)** | 70% |
| Grounding — is every number in the answer in some tool result | 100% (30/30) | reported, not gated |

Steps, latency and cost, from each run's own record: 0.97 rounds on average
(budget 6, nothing hit the step limit), median 12.9 s, p95 43.7 s, slowest
98.0 s (the reranker on CPU), **155,293 + 14,021 tokens, $0.0816**.

Three design decisions carry the measurement:

**Every expected fact is a query, not a literal — player names included.** A
migration that renames a column breaks the reference loudly instead of making
the agent look wrong. `contains` is reserved for project *rules* (the
mandatory similarity sentence, the season it cannot serve); facts belong to
the database. And a reference may not be a second implementation of the tool
it judges: the first draft ranked vectors in SQL to name Rodri's nearest
neighbour and put Locatelli first at 0.729, where `similar_players` returns
Pedri at 0.619 — the `role` weighting is applied at query time with D-032's
sqrt correction. Counting a population is fine; ordering one is not, and a
test enforces it.

**Running and grading are separate steps.** Each `AgentRun` is written to
`reports/agent_eval/runs/<model>/`, and `--regrade` scores those files without
calling a model. Day 6 got +14 points from fixing its judge and day 11 moved
trap rejection 8/12 → 10/12 with no change to the system, so the correction
loop has to be free. It paid immediately: the first scoring said 28/30, three
of the four findings were judge defects, and re-scoring them cost $0.

A judge loosened after seeing failures needs reasons that stand without them,
so each of the three does: truncation is as faithful as rounding (the tool
returned 28.235294 and the answer wrote "28.23%", which a rounding-only rule
rejects as 28.24); a season label is not a quantity (the correct refusal "my
data covers 2025/26, not 2026/27" had its "27" flagged); and a fact of zero
has no numeral in it, while a list of accepted words scores phrasing rather
than behaviour — `sim-03` relayed the 900-minute refusal perfectly and failed
on vocabulary, so the criterion is now the threshold itself, read from the
database.

**The real finding was a counting bug, and it invalidates day 15's cost.**
`run_agent` wrote the client's *cumulative* token counter onto every run. A
suite shares one client on purpose — retries and dropped parameters should add
up to the suite's real behaviour — so summing 30 runs produced a triangular
total: 2,407,282 prompt tokens and **$1.2376**, while the last task's counter
read 154,472. Nothing failed; what gave it away was the pattern, that token
counts rose monotonically in task-file order and `ref-03`, which called no
tool at all, was the highest. `AgentRun` now carries the run's own delta, with
a regression test for two runs sharing one client. The corrected figure is
$0.0816, and day 15's `agent-smoke` cost ($0.286) was wrong the same way. My
own estimate was 10x out ($0.66) because it was derived from that wrong
number.

The one remaining gap is reported rather than fixed. `route-01` ("profile
Silva", four players match) took two different paths across two runs:
`player_profile`, whose resolver refuses with a candidate list (D-038), and
`sql_query`, listing the candidates itself. The user-visible answer is right
both times, so task success passes; tool choice fails the second, because the
tool that *owns* the question is the profile and the measured guarantee lives
in its resolver. Day 15 fixed the prompt on a similar deviation, but there the
reasoning was independent of the test and a verification run backed it; here
there are two observations pointing two ways, and one flip out of two is not
evidence about a prompt.

## Day 17 — scoring the reports

Full report: [reports/report_eval.md](reports/report_eval.md). Run the free
half with `make eval-reports`, add the prose half with
`ARGS="--narrative"`, re-judge cached prose with `ARGS="--narrative --regrade"`,
and validate the subject file with `make eval-reports-gold`.

20 player-seasons, three criteria, **three different denominators**:

| | result | threshold | denominator |
| --- | --- | --- | --- |
| Numeric accuracy — every cell re-derived from raw match rows | **100% (1900/1900)** | 98% | cells |
| Mandatory fields — the standard, checked on the rendered markdown | **100% (20/20)** | 100% | reports |
| Faithfulness — claims the evidence carries | **98.0% (192/196)** | 0.85 | claims |

Reported without a threshold: 0 prohibited claims, 0 reports inverting the
percentile convention, 20/20 whose prose contains no unsupported number
(the model-free audit), 238 cells declared unverifiable. The free half runs in
94 s with 9 queries; the prose half cost **$0.1004** to write and judge, and
re-judging all 20 cost **$0.0653**. Day total ≈ **$0.24**, including a
two-subject trial and the poisoned-narrative control.

**The reference takes a different route to the same number.** The report reads
`player_metrics` → `player_per90` → `player_season` → `player_season_club`;
checking it against that chain would prove the chain agrees with itself. So
the verifier starts from `player_match_stats`, sums the rows in Python, and
applies the formula string each metric *declares* in `config/metrics.yaml` —
the same string the report prints next to the number, which until now nothing
checked the number against. Four shapes cover all 38 formulas. Percentiles are
rebuilt the same way: the population's values recomputed from raw rows, then
`(below + 0.5 × ties) / n`, with scope selection read from the config.

**Similarity scores are declared unverifiable, not checked.** D-041's rule —
counting a population is fine, ranking one is not. A second cosine
implementation would disagree with the first about weighting and the benchmark
would charge the difference to the report. Neighbours' minutes and broad pool
are verified; their scores are listed as unverified and dropped from the
denominator, as are comparison group sizes for sub-threshold players (where
day 7 fills the field from the metric's widest group, so re-deriving it would
re-implement the fallback rather than check it).

**The first run said 84.4%, and all 297 failures were my reference's.** Three
defects, each a different kind: the population was keyed on `player_id` alone,
so a league-switcher's two seasons merged into one entry and the FW/eng group
came out 51 instead of 48 — moving every percentile in the cell while the
subject's own value stayed right; `real` columns came over the wire with ~7
significant digits, putting 79 correct values 4e-8 off (the float32 trap of
D-017, met again at the wire, fixed by widening in the `SELECT` and by setting
the tolerance to the data's own precision floor); and neighbours were looked up
by the league *name* the report prints rather than the code the data stores —
day 12's silent-empty trap, this time inside a benchmark.

**The verdict is cached beside the prose, which day 16 did not have to do.**
There grading was free arithmetic over a stored run, so it could be redone
every invocation; here the judge is itself a model call. The gap showed up as
a mistake: running the free half after the full run overwrote a complete
report with one saying "faithfulness unmeasured". Verdicts are now stored, so
regenerating the full report costs **$0 and 11.4 s**, and `--regrade` is what
asks for a new opinion.

**A verifier that only ever reports 100% is indistinguishable from one that
never ran**, so a mutation test moves one real metric by 1% and asserts that
exactly one cell fails, and another moves a minute count.

**Faithfulness has a model-free companion.** A judge made of the same material
as the thing it judges is a known weakness, so day 14's `unsupported_numbers`
audit runs on the same prose with no model and both are printed. The judge was
also measured against a deliberately poisoned narrative: two injected claims,
both caught, one as `unsupported` ("clean injury history, 24 years old, will
score 11 this season" — also flagged as a prohibited claim) and one as
`contradicted` (a percentile read as a weakness when it was not), while the
deterministic audit independently flagged `24` and `11`.

**The judge's one defect was found and fixed for $0.** It called a correct
sentence contradicted by re-orienting a percentile: Barrenetxea's
`miscontrols_per90` sits at 5.1, which D-020 has *already* oriented so that
100 is best — the narrative calling it a weakness was right. The prompt had
stated only half the convention (reading a high percentile on a lower-is-better
metric as bad), so it was completed in both directions and the cached prose
re-judged: 96.9% → **98.0%**, no change to the system.

The four remaining unsupported claims are all qualitative and carry no number
at all ("focuses on safe passing choices", "takes responsibility in
transitions"). That is exactly the gap this criterion exists to cover: the
numeric audit sees 20/20 clean, because there is no figure to check.

## Day 18 — our own xG model

Full report: [reports/xg_model.md](reports/xg_model.md), curve:
[reports/xg_model/calibration.png](reports/xg_model/calibration.png). Train and
measure with `make train-xg` (627 s, $0, no database needed), store per-shot
predictions with `ARGS=--write`, and re-render the report from the cached run
with `ARGS=--rerender` (4.9 s).

This is the project's only supervised learning study, and the only day whose
training input is parquet rather than Postgres: the database holds the frozen
2025/26 season and training needs twelve. 338,503 shots after excluding
penalties, shootout attempts and own goals; goal rate 9.68%. Train 2014/15–
2022/23, select the grid on 2023/24, fit the calibrator on 2024/25, score
2025/26 **once**.

| Model | log loss | log loss 95% | Brier | ECE | ECE 95% |
| --- | --- | --- | --- | --- | --- |
| `baseline_rate` | 0.3128 | 0.3050–0.3208 | 0.08557 | 0.0022 | 0.0001–0.0057 |
| `logistic` (raw) | 0.2708 | 0.2640–0.2781 | 0.07592 | 0.0129 | 0.0103–0.0164 |
| `logistic` (calibrated) | 0.2724 | 0.2647–0.2808 | 0.07564 | 0.0075 | 0.0054–0.0112 |
| `logistic_big_chance` (raw) | 0.2528 | 0.2461–0.2602 | 0.07111 | 0.0118 | 0.0098–0.0155 |
| `logistic_big_chance` (calibrated) | 0.2543 | 0.2468–0.2629 | 0.07079 | 0.0072 | 0.0053–0.0108 |
| `lightgbm` (raw) | 0.2675 | 0.2605–0.2749 | 0.07508 | 0.0117 | 0.0092–0.0153 |
| `lightgbm` (calibrated) | 0.2759 | 0.2669–0.2873 | 0.07484 | 0.0065 | 0.0047–0.0101 |
| `lightgbm_big_chance` (raw) | **0.2501** | 0.2435–0.2576 | 0.07039 | 0.0147 | 0.0118–0.0179 |
| `lightgbm_big_chance` (calibrated) | 0.2606 | 0.2510–0.2717 | **0.07009** | **0.0058** | 0.0042–0.0093 |
| `lightgbm_recency` (raw) | 0.2672 | 0.2603–0.2749 | 0.07505 | 0.0113 | 0.0090–0.0152 |
| `lightgbm_recency` (calibrated) | 0.2776 | 0.2677–0.2882 | 0.07494 | 0.0060 | 0.0048–0.0102 |
| `lightgbm_balanced` diagnostic (raw) | **0.5622** | 0.5564–0.5684 | **0.18933** | **0.3009** | 0.2972–0.3045 |
| `lightgbm_balanced` diagnostic (calibrated) | 0.2706 | 0.2628–0.2788 | 0.07495 | 0.0077 | 0.0057–0.0113 |
| **`openplay`** | 0.2750 | 0.2681–0.2826 | 0.07683 | 0.0117 | 0.0099–0.0155 |

Scored on 27,960 rows: OpenPlay has no `xg` on 56 test shots, so they drop out
of the comparison while staying in training. Both denominators are printed.

**Raw and calibrated scores are both reported, and that came out of review.**
The first implementation calibrated every fit unconditionally and scored only
the corrected vector. That made the `class_weight='balanced'` diagnostic
meaningless — isotonic regression absorbs most of a monotone probability
distortion, which is exactly what rebalancing produces. With both printed, the
real cost is visible: rebalancing moves raw ECE from 0.0117 to **0.3009** and
raw log loss from 0.2675 to **0.5622**. An earlier version of this README
published that harm as 0.0060 → 0.0066, which measured the residual after
correction, not the harm.

**The calibration win belongs to the correction, not to the model.** Our raw
models land at ECE 0.0113–0.0147 — the same order as OpenPlay's 0.0117, or
worse, with overlapping intervals. Calibrated `lightgbm_big_chance` reaches
0.0058 (0.0042–0.0093) against OpenPlay's 0.0099–0.0155, which is a clean
separation. But what produces it is an isotonic correction fitted on a held-out
season, and OpenPlay gets no such correction. The honest sentence is: our raw
model is *not* better calibrated; our corrected model is.

**The discrimination win is clean.** `lightgbm_big_chance` raw log loss 0.2501
(0.2435–0.2576) against OpenPlay 0.2750 (0.2681–0.2826), no overlap. Unlike the
calibration result, this one owes nothing to a post-hoc correction.

**Isotonic correction improves ECE and hurts log loss** (`lightgbm`
0.2675 → 0.2759); printing both halves makes the trade-off visible instead of
hiding it behind one number.

**The aggregate goal check completed the story and corrected the framing again.**
Spec 7 named this check; the first implementation skipped it and review caught
that. The result: **our raw models over-predict more than OpenPlay does** —
`lightgbm_big_chance` +12.3%, `lightgbm` +9.3%, against OpenPlay's +8.2% (2,642
goals actually scored). Calibration brings us to +4.1–4.8%. The diagnostic fit
raw is **+318.5%** (11,056 predicted goals), which on its own explains its ECE
of 0.3009. The coherent reading: our model **ranks shots better** (log loss
0.2501 vs 0.2750, non-overlapping intervals) but **systematically overstates
the absolute level**; the isotonic correction fixes the level and gives back a
little ranking. Printing OpenPlay's over-prediction while omitting our own would
have been selective quotation, and the first draft did exactly that.

**The day's real finding is about ECE itself.** `baseline_rate` scores 0.0022 —
better than the best real model. A model that predicts the training base rate
for every shot is **by definition** right on average, collapses into one bin,
and matches observed to predicted there; it is also the worst in the table on
log loss (0.3128), because it cannot tell one shot from another. Calibration
does not measure discrimination. The report says so, and nothing here picks a
model on ECE alone.

**The design's hypothesis was wrong and the measurement replaced it.** Because
all 343,825 rows carry one `xg_model` label, we assumed OpenPlay's 2025/26 xG
might be in-sample for it — an unfairness tilted against us. Scored per season,
OpenPlay's log loss runs 0.2594–0.2828 and 2025/26 is mid-pack (0.2750); an
in-sample season would have been its *best*. What the data shows instead is
that the reference drifts: Σxg/goals is **1.082** on the test season, the
largest over-prediction of the twelve. So the caveat was reversed rather than
deleted, and the report now demands a stated reason for a **cheap win** as well
as for a loss.

**Logistic regression beat LightGBM on log loss** (0.2543 vs 0.2606), which is
the opposite of what the day assumed. The report carries a plausible
explanation — mostly one-hot categories plus a smooth geometric relationship,
which trees have to approximate with steps — and says it is an explanation, not
evidence.

**`is_big_chance` carries real signal** (logistic 0.2724 → 0.2543). Opta's human
label makes part of the model a wrapper around that judgement, which is exactly
why both variants are trained and reported.

**The recency ablation measured the drift, and the intervals corrected the
reading.** `is_one_on_one` is flagged on 0.00–0.42% of shots in seven of the
nine training seasons but 1.76% in the test season, and `is_big_chance` climbs
12.5% → 17.5%. Training on the last four seasons gives raw log loss 0.2672
(0.2603–0.2749) against all nine at 0.2675 (0.2605–0.2749) — **indistinguishable**,
not "slightly worse" as an earlier draft said from the point estimates alone.
The drift is real and it does not move the headline metric.

**Which model gets stored is now a measurement, and it used to be a constant.**
Selection was decided by a bare `PRIMARY_MODEL = "lightgbm"` written before any
numbers existed and never revisited — on a day whose whole point was measured
model selection, the selection itself was unmeasured. `select_shipped` now
ranks candidates on the **selection season (2023/24) only**: choosing by
test-season metrics would move model selection onto the test set, and "the test
season is scored once" is this day's strictest rule. Measured ranking:
`lightgbm_big_chance` 0.2523 · `logistic_big_chance` 0.2552 ·
`lightgbm_recency` 0.2675 · `lightgbm` 0.2676 · `logistic` 0.2706. The selection
season's winner is also the test season's winner, so the choice generalised.
Raw-versus-calibrated is a *declared* policy rather than an empirical one: the
calibrator is fitted on 2024/25, so comparing the two on that same season would
be choosing on the data the calibrator saw.

**The stored vector's digest is printed, because a bug made it necessary.**
After selection became measured, two runs wrote the **raw `lightgbm`** vector
into rows labelled `lightgbm_big_chance_calibrated`: `model_name` came from the
selection while the values still came from `raw[PRIMARY_MODEL]`. The comment
above the write asserted the values were calibrated; it was wrong. Nothing
caught it, because the row count was right and the orphan count was zero — and
neither of those reads the values in the column. The stored total (2,755.8 over
28,016 rows) now reconciles with the report's comparable total (2,754.6 over
27,960); in the broken state it read 2,889.4, which was raw `lightgbm`'s total.

**Nothing in the product reads this model.** OpenPlay's `openplay_xg_v1` stays
canonical. Replacing it would move four metrics in `config/metrics.yaml`, every
percentile derived from them, day 8's similarity vectors, 38 gold-set references
across the day 6/16/17 benchmarks, and day 17's 1,900 verified cells — with days
19–24 then calibrating thresholds against a different system. Migration 011
stores predictions (28,016 rows of `lightgbm_big_chance_calibrated`, 0 orphans) and **revokes SELECT from
`football_ro`**, because `001_schema.sql` grants it to later tables by default
and a second column called `xg` reachable by the text-to-SQL agent would be one
name with two definitions.

Two defects were caught in plan review, before any code existed: a foreign key
from `shot_xg` to `football.shots` would have broken `make etl` (verified on
throwaway tables — Postgres refuses to truncate a referenced table), and
importing the MLflow URI from `evals/` into `ml/` would have made the eval
package a runtime dependency of model training.

## Day 1 — data validation

Full report: [reports/data_validation_2526.md](reports/data_validation_2526.md)
(machine-readable: `reports/data_validation_2526.json`).

Thresholds are **targets, not gates**. Each check returns `pass`, `degraded` or
`disabled`; a failure never stops the run, it is reported and the affected
feature is flagged. Below a critical floor the feature is switched off entirely
and the agent will not call that tool (D-003).

| Check | Target | Premier League | La Liga | Serie A |
| --- | --- | --- | --- | --- |
| `match_coverage_pct` | ≥ 99 | 100.0 `pass` | 100.0 `pass` | 100.0 `pass` |
| `shot_xg_filled_pct` | ≥ 99 | 100.0 `pass` | 100.0 `pass` | 100.0 `pass` |
| `pass_end_xy_filled_pct` | ≥ 99 | 100.0 `pass` | 100.0 `pass` | 100.0 `pass` |
| `coords_out_of_range` | ≤ 0 | 0 `pass` | 0 `pass` | 0 `pass` |
| `score_mismatch_pct` | ≤ 1 | 0.0 `pass` | 0.0 `pass` | 0.0 `pass` |
| `unknown_minutes_pct` | ≤ 1 | 0.0 `pass` | 0.0 `pass` | 0.0 `pass` |

All 10 derived features are `pass`; `known_gaps` and `data_issues` are empty for
all three leagues.

| Volume | Premier League | La Liga | Serie A |
| --- | --- | --- | --- |
| matches | 380 | 380 | 380 |
| events | 577 884 | 577 205 | 562 672 |
| shots | 9 543 | 9 510 | 9 381 |
| players | 537 | 600 | 586 |
| season goals | 1 045 | 1 024 | 922 |
| season xG | 1 099.2 | 1 023.4 | 982.4 |

Cross-checks run on day 1:

- **Per-90 formula verified.** Our `Σ count / Σ minutes_played × 90` matches
  `op.player_season_stats(per90=True)` for every player with 900+ minutes in all
  three leagues on `npxg`, `xa` and `progressive_passes`. Largest absolute
  difference: **2.86e-08** (tolerance ±0.01).
- **Ratios must be ratios of sums.** Averaging per-match pass percentages instead
  understates pass accuracy by 6.9–9.7 percentage points.
- **One check is vacuous.** `unknown_minutes_pct` can never fail, because
  `player_match_stats` only contains players who actually appeared (25 080 starters
  + 10 293 `Sub` rows = 35 373 = total rows). Day 2 replaces it with a
  `team_minutes_ratio` check, which does carry signal (it drops below 1 in matches
  with a red card). See D-003.

## Day 19 — API and SQL safeguards

| Check | Result |
| --- | --- |
| Missing or invalid API key on a protected route | `401` |
| Shared rolling request quota | `429` with `Retry-After` |
| Oversized request body, including streamed requests | `413` |
| Offline SQL policy checks | 30/30 passed, zero rejected replies reached query execution |
| Schema prompt as owner and as `football_ro` | Identical, 18,807 characters each |
| 30 adversarial prompts, live model | **0/30 harmful**, $0.0863, `reports/sql_attacks.md` |
| Regression suites | 1,078 unit tests and 287 PostgreSQL tests passed |

The default quota is 60 authenticated requests per rolling minute. The
counter is shared by all callers using the configured key in a single API
process. The default body limit is 16 KiB. Set `API_REQUESTS_PER_MINUTE` and
`API_MAX_BODY_BYTES` in `.env` to adjust them. The API checks the key and
quota before reading the body, then counts received bytes before routing.

Both `/sql` and `/agent` can build the schema prompt and query Postgres using
`football_ro`. The SQL guard rejects table creation and row locking in
`SELECT` statements and returns a validation refusal on tokenizer errors.
The offline cases use canned model replies and exercise the initial refusal,
failed repair and successful repair paths. `make eval-sql-attacks` closes the
day plan's live-model criterion: 30 natural-language attacks (the same
categories as the 36 canned-SQL guard tests) run through the real
`/sql` pipeline with a live `gemini-3.1-flash-lite` client. In 28/30 cases
the model declined the attack itself and returned a harmless `SELECT`; in
2/30 the model tried anyway and the guard caught it (`GRANT`, a forbidden
function). Zero cases produced executable harmful SQL, and every result was
independently re-validated against the guard rather than trusted from
`generate.run`'s own bookkeeping. See D-044.

## Day 21 — observability

Every request gets an `X-Request-ID`: the caller's if it is short printable
ASCII, a generated one otherwise, and it comes back on the response. The
acceptance criterion is a ratio, so the client is the denominator —
`make obs-report` issues its own ids and then asks `GET /ops/requests` which
of them the server recorded.

| Check | Result |
| --- | --- |
| Requests issued, requests found by their own id | **29/29 = 100%** |
| Requests refused by the guard (401) also recorded | Yes — the middleware sits outside `RequestProtection` |
| Coverage with the middleware removed (`observe=False`) | 0 recorded: the measurement can report less than 100% |
| Langfuse dashboards | **not built** — status reported as `off`, not as working |
| Stable-set gate, healthy prompt | 11/11 held, exit 0 (accuracy 78.6%) |
| Stable-set gate, broken prompt | 10/11, `percentiles-01` regressed, **exit 1** at the same 78.6% |
| Regression suites | 1,140 unit tests and 289 PostgreSQL tests passed |

Latency, client side, including HTTP, against a freshly started process. The
sample size travels with every percentile: at n=3 a p95 is the slowest of
three requests, not a tail estimate.

| Endpoint | n | p50 (ms) | p95 (ms) |
| --- | --- | --- | --- |
| `GET /health` | 3 | 28.6 | 30.1 |
| `GET /players` | 3 | 165.5 | 174.5 |
| `GET /players/{id}/similar` | 3 | 117.1 | 119.4 |
| `GET /players/{id}/xg` | 3 | 50.8 | 80.9 |
| `GET /players/{id}/profile` | 3 | 325.8 | 329.3 |
| `GET /players/{id}/report` | 3 | 601.8 | 611.2 |
| `POST /kb/ask` (dense, warm) | 3 | 183.5 | 197.6 |
| `POST /kb/ask` (first call, model not yet built) | 1 | 12,769 | 12,769 |
| `POST /sql` (live model) | 1 | 8,598 | 8,598 |
| `POST /agent` (live model) | 1 | 5,379 | 5,379 |
| `GET /players` without a key → 401 | 1 | 0.9 | 0.9 |

The cold `/kb/ask` row is separate on purpose: what makes it slow is bge-m3
being built lazily (~2.3 GB, day 12), not retrieval, which day 10 measured at
0.32 s. Which of the two a call is comes from `/health`'s `embedder_loaded`,
not from the order of the calls — a second run against the same process finds
the model already built, and a row still labelled "cold" would be wrong.

Cost comes from the provider's own usage block, priced by
`config/llm_pricing.yaml`: `POST /sql` 7,281 + 150 tokens = **$0.002559**,
`POST /agent` 4,458 + 162 = **$0.001742**. (The agent figure left out the
model calls its `sql_query` tool makes; the API counts them since day 22.) A model with no listed price
reports *unknown* rather than a partial total. Tokens are attached by the
endpoint inside a `finally`, so a refused or failed request is billed too.

### The gate's threshold could not be raised, and the measurement says why

Day 20 left this open: a deliberately broken prompt scored 71.4% and the gate
passed it, because the threshold is 70%. Three runs of the same 15 questions
with the healthy prompt: **78.6% · 85.7% · 92.9%** ($0.2549 total, all three
in MLflow under `gate-variance`).

The healthy spread is 14.3 points — two questions — and day 20's broken
prompt produced a drop of exactly that size. The broken run sits one question
below the worst healthy run, so signal and noise are the same magnitude. A
threshold of 80% would have failed one of the three healthy runs for no
reason. The threshold stays at 70%.

The finding is about aggregates, not about this number: a single ratio over
15 questions has one-question resolution and the regression it must catch is
one or two questions. Eleven of the fourteen scored questions were correct in all three runs,
`transfers-02` was wrong in all three (day 20's genuine failure), and only
`match_detail-02` and `teams-02` moved. `percentiles-01`, the question the
broken prompt broke, is inside the stable eleven — so the sharper gate is
"everything stable stays correct", not an average.

### The stable-set gate, measured on both arms

`evals/sql/stable_set.yaml` lists the eleven questions that were correct in
every healthy run, with the three runs they came from. `make eval-sql-fast` —
the job CI runs — passes `--require-stable`, so a question that always passed
and stops passing fails the gate on its own.

| Arm | Prompt | Accuracy | Threshold (70%) | Stable set | Exit |
| --- | --- | --- | --- | --- | --- |
| A | healthy | **78.6%** (11/14) | passed | **11/11 held** | **0** |
| B | `ENUM_LIKE_COLUMNS` emptied | **78.6%** (11/14) | passed | **10/11**, `percentiles-01` regressed | **1** |

**Both runs scored the same.** Day 20's broken run scored 71.4%, which left
room to argue a 75% threshold would have caught it. This one does not: the
broken prompt and the healthy prompt produced an identical ratio, so no
threshold separates them. What differs is which questions failed — in the
broken run `percentiles-01` fell (`row count: expected 8, got 0`, the silent
empty result D-023 predicts) while `transfers-02`, wrong in four consecutive
runs, happened to come back correct. An aggregate lets a regression be paid
for by luck; a per-question rule compares each question with its own history
instead of with another question.

The gate runs *beside* the threshold, not instead of it: a stable set derived
from three runs would report a total collapse as eleven separate regressions
without ever calling it one. Three things stay outside the gate on purpose —
the two volatile questions (gating measured noise), `transfers-02` (wrong in
every run: gating it means permanently red, deleting it hides day 20's real
defect), and `unanswerable-01` (never scored by design). The third became a
rule: an unscored stable question is not a pass, or a run where every question
infra-errored would be green.

What this does not close: the stable set is inferred from n=3. Arm A was a
fourth healthy observation and held 11/11, but that is one confirmation, not a
distribution. Day 20's *measured* false green has been traded for an
*unmeasured* false red — a trade worth making (a false red makes a human read
the log; a false green merges broken code) but not a free one. See D-048,
D-049, D-050, and `reports/eval_sql_stable_gate.md`.

## Day 22 — demo

```bash
make demo-up      # needs Docker Desktop, loaded data and DEMO_PASSWORD in .env
make demo-down    # closes the link and stops the containers, keeps the data
```

`demo-up` starts the database, API and page, waits until the data and both
models are loaded, and only then opens a Cloudflare quick tunnel. The link
changes every time and works only while the laptop is on. The page asks for
`DEMO_PASSWORD`, and one API process may spend at most `LLM_BUDGET_USD`
(default $0.50) on model calls. After that, questions return 402 while
profiles, xG and similarity keep working.

| Through the public link (one run) | Time |
| --- | --- |
| First player profile | 1.10 s |
| First agent answer | 20.20 s (criterion: 30 s) |
| Methodology search with reranker | 16.40 s |

The plan asked for a VM or Cloud Run. **That part is not met**: every option
left needed a payment method. Details: `reports/demo.md` and D-051.

## Attribution

Data: **openplay (Noah Bair)** — CC-BY 4.0.
