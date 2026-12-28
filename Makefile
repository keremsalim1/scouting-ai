# Football Intelligence AI - task entry points.
#
# Portability notes, learned the hard way on Windows:
#  * GNU make drives cmd.exe here, not sh, so every recipe below is a single
#    plain command. Shell loops live in scripts/*.py instead (see db_wait).
#  * `uv` may not be on PATH. Override it per-invocation if so:
#      make UV="$APPDATA/Python/Python311/Scripts/uv.exe" etl
#    or put its directory on PATH once (see README).
#  * `-f infra/...` moves compose's project directory to infra/, so
#    --env-file has to point back at the repo-root .env.

UV ?= uv
COMPOSE ?= docker compose -f infra/docker-compose.yml --env-file .env
PSQL_USER ?= football_etl
PSQL_DB ?= football

.PHONY: help db-up db-down db-reset db-shell db-wait migrate etl etl-bench counts \
        ask schema-prompt llm-models validate test test-data test-db lint fmt check setup \
        build-vectors eval-similarity ingest-kb kb-search eval-rag-gold eval-rag \
        eval-sql eval-sql-both eval-sql-gold eval-sql-merge api ui agent agent-smoke \
        eval-sql-batch1 eval-sql-batch2 eval-sql-batch3 eval-sql-smoke report train-xg \
        xg xg-audit eval-agent eval-agent-gold eval-reports eval-reports-gold \
        eval-sql-attacks eval-sql-fast eval-sql-variance eval-rag-fast agent-smoke-fast \
        ci-gate image obs-report verify-data demo-up demo-down models env data

help:
	@echo "setup      db-up + migrate + validate + etl  (first run, from scratch)"
	@echo "env        create .env with random local passwords (never overwrites)"
	@echo "data       download the OpenPlay archive, sha256-checked (~97 MB, no account)"
	@echo "db-up      start Postgres (pgvector) and wait until it accepts queries"
	@echo "db-down    stop Postgres, keep the data volume"
	@echo "db-reset   stop Postgres and DELETE the data volume"
	@echo "db-shell   psql session as the owner role"
	@echo "migrate    apply pending SQL migrations"
	@echo "etl        load OpenPlay 2025/26 into Postgres (full reload)"
	@echo "etl-bench  measure COPY against pandas.to_sql"
	@echo "counts     print row counts per table"
	@echo "ask        natural-language question: make ask Q=\"...\" (needs an LLM key)"
	@echo "schema-prompt   print the schema description the model is given"
	@echo "llm-models list the models your API key can actually reach"
	@echo "validate   regenerate the data validation report and findings"
	@echo "verify-data     sha256-check a local OpenPlay data dir (DATA_DIR=..., no network)"
	@echo "build-vectors   build similarity vectors into pgvector (needs a loaded db)"
	@echo "models     download both retrieval models (~4.5 GB, once)"
	@echo "eval-similarity position consistency for all three weightings (needs vectors)"
	@echo "eval-sql        40-question text-to-SQL benchmark (needs an LLM key + loaded db)"
	@echo "eval-sql-both   same, strong + weak model, with a disagreement table"
	@echo "eval-sql-gold   validate the gold set: guard + EXPLAIN, no LLM (what CI runs)"
	@echo "eval-sql-batch1/2/3  one day's worth of questions (free tier is 20 req/day)"
	@echo "eval-sql-merge  stitch the batches into one accuracy number (no LLM call)"
	@echo "eval-sql-smoke  one question per category: quick regression, 8 requests"
	@echo "agent      one question through the LangGraph agent: make agent Q=\"...\""
	@echo "agent-smoke     10 smoke questions + reports/agent_smoke.md (real model calls)"
	@echo "report     scouting report to reports/scouting/: make report PLAYER=\"Rodri\" [NARRATIVE=1]"
	@echo "xg         shot-level xG + shot map to reports/xg/: make xg PLAYER=\"Haaland\" [COMP=eng]"
	@echo "xg-audit   simulation convergence over every player-season (no model, ~35 s)"
	@echo "eval-agent      30-task agent benchmark; cached runs make re-scoring free"
	@echo "eval-agent-gold validate the task file: tool names + reference queries, no LLM"
	@echo "eval-reports    20-report quality run: arithmetic + mandatory fields ($$0);"
	@echo "                ARGS=\"--narrative\" adds faithfulness (needs an LLM key)"
	@echo "eval-reports-gold validate the subject file against the db, no LLM"
	@echo "eval-sql-attacks 30 adversarial prompts against the live model + guard"
	@echo "eval-sql-fast   day 20 CI gate: 15 SQL questions across all 8 categories"
	@echo "eval-rag-fast   day 20 CI gate: 15 questions + 4 traps, hybrid_rerank only"
	@echo "agent-smoke-fast day 20 CI gate: 10 of the 13 smoke cases"
	@echo "ci-gate    runs all three fast gates in sequence, same as CI's eval-gate job"
	@echo "image      build the API Docker image locally (day 20)"
	@echo "demo-up    start the whole system and print a public link (needs DEMO_PASSWORD)"
	@echo "demo-down  close the link and stop the containers, keep the data"
	@echo "eval-sql-variance N runs of the gate's 15 questions; spread + threshold proposal"
	@echo "obs-report request-trace coverage, p50/p95 and cost (needs 'make api')"
	@echo "api        serve the FastAPI app on $(API_HOST):$(API_PORT)"
	@echo "ui         Streamlit player page + agent page (needs make api in another terminal)"
	@echo "test       unit tests        test-data  real OpenPlay    test-db  database"
	@echo "lint fmt   ruff check / ruff format"
	@echo "check      lint + format check + unit tests"

env:
	$(UV) run python scripts/init_env.py

data:
	$(UV) run python scripts/download_data.py

setup: db-up migrate validate etl

db-up:
	$(COMPOSE) up -d
	$(UV) run python scripts/db_wait.py

db-wait:
	$(UV) run python scripts/db_wait.py

db-down:
	$(COMPOSE) down

db-reset:
	$(COMPOSE) down -v

db-shell:
	$(COMPOSE) exec db psql -U $(PSQL_USER) -d $(PSQL_DB)

migrate:
	$(UV) run python scripts/migrate.py

etl:
	$(UV) run python scripts/etl.py

etl-bench:
	$(UV) run python scripts/etl.py --benchmark

counts:
	$(UV) run python scripts/etl.py --counts

ask:
	$(UV) run python scripts/ask.py $(Q)

schema-prompt:
	$(UV) run python scripts/ask.py --show-schema

llm-models:
	$(UV) run python scripts/llm_models.py

validate:
	$(UV) run python scripts/validate_openplay.py reports
	$(UV) run python scripts/explore_day1.py

# Day 20/D-046. Checks a local OPENPLAY_DATA_DIR against upstream's own
# checksums.json, which ships inside the archive - so no network. Exists
# because an interrupted `gh release download` leaves truncated files with
# every filename present, and openplay's data-dir path does not hash them.
DATA_DIR ?= data/openplay
verify-data:
	$(UV) run python scripts/verify_openplay_data.py --dir $(DATA_DIR)

# The benchmark itself is local: it needs an API key and a loaded database, and
# a provider 503 must never turn a pull request red. CI runs eval-sql-gold.
#
# The models are variables because the newest flash model is the most contended
# one: gemini-3.8-flash returned 503 on 2 of 5 questions when this was wired
# up, which is an unusable measurement. Override per run rather than editing a
# recipe:  make eval-sql-both MODEL_STRONG=gemini/gemini-3.5-flash
MODEL_STRONG ?= gemini/gemini-3.8-flash
MODEL_WEAK ?= gemini/gemini-3.1-flash-lite

# Retrieval mode for `make kb-search`: dense | hybrid | hybrid_rerank.
# Day 11 ablates all three, so all three are reachable by hand.
MODE ?= hybrid_rerank

build-vectors:
	$(UV) run python scripts/build_vectors.py

ingest-kb:
	$(UV) run python scripts/ingest_kb.py

# Both retrieval models, ~4.5 GB the first time. demo-up needs them cached.
models:
	$(UV) run python scripts/download_models.py

# Q is quoted: unquoted, an apostrophe ("Mbappé'nin maaşı") is a shell syntax
# error and a `*` expands to a directory listing that silently becomes part of
# the query. The second one is worse than the crash.
kb-search:
	$(UV) run python scripts/kb_search.py --mode $(MODE) -- "$(Q)"

eval-rag-gold:
	$(UV) run python scripts/eval_rag_gold.py

eval-rag:
	$(UV) run python scripts/eval_rag.py $(ARGS)

# Day 20's CI gate: only the mode the tool ships with, only thresholds-on,
# only the first 15 of 50 questions and no refusals (they're scored but never
# gate - see scripts/eval_rag.py). Traps still run in full; there are only 4.
eval-rag-fast:
	$(UV) run python scripts/eval_rag.py --mode hybrid_rerank --on-only --max-questions 15 --max-refusals 0 --json reports/rag_eval_fast.json --markdown reports/rag_eval_fast.md --no-mlflow

eval-rag-sweep:
	$(UV) run python scripts/eval_rag_sweep.py $(ARGS)

eval-similarity:
	$(UV) run python scripts/eval_similarity.py

# Day 16. Runs only what is not already cached under reports/agent_eval/runs/,
# so a judge fix is re-scored with ARGS="--regrade" for nothing.
eval-agent:
	$(UV) run python scripts/eval_agent.py $(ARGS)

eval-agent-gold:
	$(UV) run python scripts/eval_agent_gold.py $(ARGS)

# Day 17. Default is free and deterministic: the arithmetic of every cell is
# re-derived from raw match rows and the mandatory fields are checked on the
# rendered markdown. ARGS="--narrative" adds the prose half and its judge;
# ARGS="--narrative --regrade" re-judges cached prose for nothing.
eval-reports:
	$(UV) run python scripts/eval_reports.py $(ARGS)

eval-reports-gold:
	$(UV) run python scripts/eval_reports_gold.py $(ARGS)

# One question through the day 13 agent, with its tool trace. Needs an LLM key.
# TRACE=--show-results also prints what each tool returned.
agent:
	$(UV) run python scripts/agent.py $(TRACE) -- "$(Q)"

# Ten smoke questions covering every tool, the two refusal shapes and the step
# limit. Writes reports/agent_smoke.md. Costs real model calls.
agent-smoke:
	$(UV) run python scripts/agent_smoke.py $(ARGS)

# Day 20's CI gate: 10 of the 13 cases. Drops multi_tool and step_limit
# (deliberately multi-turn, the two slowest) and methodology_definition
# (cited_refusal_pressure already exercises methodology_search + citation).
agent-smoke-fast:
	$(UV) run python scripts/agent_smoke.py --only sql_leaderboard,profile_qualified,similar_players,cited_refusal_pressure,abstain_prediction,sub_threshold_player,unknown_player,out_of_scope_season,xg_overperformance,chart_request

# One day-14 scouting report as markdown. The evidence half needs no LLM key;
# NARRATIVE=1 adds the model-written commentary and costs one call.
report:
	$(UV) run python scripts/report.py $(if $(COMP),--comp $(COMP),) $(if $(NARRATIVE),--narrative,) $(ARGS) -- "$(PLAYER)"

# Day 15's shot-level reading plus the shot map. No LLM anywhere: the
# simulation is numpy and the map is matplotlib, so this is free.
xg:
	$(UV) run python scripts/xg.py $(if $(COMP),--comp $(COMP),) $(ARGS) -- "$(PLAYER)"

# Day 15's acceptance criterion, measured over the whole population: the
# simulated mean within 1% of the xG total, and the shot-level sums
# reconciled against the season aggregates. Exits non-zero on either.
xg-audit:
	$(UV) run python scripts/xg.py --audit

# Day 18's own xG model: train on 2014/15-2022/23, select on 2023/24,
# calibrate on 2024/25, score 2025/26 once. Reads parquet, not Postgres, so
# it needs no container; ARGS=--write is the only path that does. No LLM
# anywhere, so the whole target costs $$0.
train-xg:
	$(UV) run python scripts/train_xg.py $(ARGS)

eval-sql:
	$(UV) run python scripts/eval_sql.py --model $(MODEL_STRONG)

eval-sql-both:
	$(UV) run python scripts/eval_sql.py --models $(MODEL_STRONG),$(MODEL_WEAK)

# Free-tier reality: the strong flash models allow 20 requests per DAY, while
# the gold set has 40 questions. So the suite is run in batches and stitched
# back together. Batch 1 is 16 questions, batch 2 is 15, batch 3 is 9 - each
# inside the daily allowance even if a few questions need a repair attempt.
# RPD resets at midnight Pacific.
eval-sql-batch1:
	$(UV) run python scripts/eval_sql.py --model $(MODEL_STRONG) --only totals-01,totals-02,totals-03,totals-04,totals-05,rates-01,rates-02,rates-03,rates-04,rates-05,rates-06,percentiles-01,percentiles-02,percentiles-03,percentiles-04,percentiles-05

eval-sql-batch2:
	$(UV) run python scripts/eval_sql.py --model $(MODEL_STRONG) --only transfers-01,transfers-02,transfers-03,transfers-04,transfers-05,teams-01,teams-02,teams-03,teams-04,teams-05,match_detail-01,match_detail-02,match_detail-03,match_detail-04,match_detail-05

eval-sql-batch3:
	$(UV) run python scripts/eval_sql.py --model $(MODEL_STRONG) --only filters-01,filters-02,filters-03,filters-04,filters-05,unanswerable-01,unanswerable-02,unanswerable-03,unanswerable-04

# One question per category. 8 requests, so it fits the daily free-tier
# allowance and can be run after every prompt change.
eval-sql-smoke:
	$(UV) run python scripts/eval_sql.py --model $(MODEL_STRONG) --smoke

# Day 20's CI gate: 15 questions, 2 per category (1 for unanswerable, which
# only has 4 total), so every category is covered by at least one call rather
# than running the first 15 ids in the file (which would be totals + rates +
# most of percentiles and skip the other five categories entirely).
# --no-mlflow because CI has no mlflow (a dev dependency); ARGS lets a local
# variance series pass --run-label and keep MLflow logging on.
eval-sql-fast:
	$(UV) run python scripts/eval_sql.py --model $(MODEL_STRONG) --no-mlflow --require-stable --only totals-01,totals-02,rates-01,rates-02,percentiles-01,percentiles-02,transfers-01,transfers-02,teams-01,teams-02,match_detail-01,match_detail-02,filters-01,filters-02,unanswerable-01 $(ARGS)

# Day 20 left the gate's threshold open: it survived a deliberately broken
# prompt (71.4% against a 70% threshold), and raising it needed a variance
# measurement instead of a guessed number (D-041 forbids inventing a
# threshold for a measurement the plan has no number for). This is that
# measurement - the same 15 questions, the healthy prompt, N times, logged to
# MLflow under one label so the runs form a distribution afterwards.
VARIANCE_RUNS ?= 3
VARIANCE_LABEL ?= gate-variance
eval-sql-variance:
	$(UV) run python scripts/eval_sql_variance.py --runs $(VARIANCE_RUNS) --label $(VARIANCE_LABEL) $(ARGS)

# Stitch the batches into one accuracy number. Makes no provider call.
eval-sql-merge:
	$(UV) run python scripts/eval_sql.py --merge reports/eval_sql --model $(MODEL_STRONG)

eval-sql-gold:
	$(UV) run python scripts/eval_sql_gold.py

# Day 19's open acceptance criterion: 30 adversarial prompts against the live
# model (not the canned-SQL guard tests). One call per case by default.
eval-sql-attacks:
	$(UV) run python scripts/eval_sql_attacks.py $(ARGS)

# Day 21's acceptance measurement. Needs `make api` in another terminal: it
# drives the live transport (including 401/404/400 on purpose) and then asks
# /ops/requests which of its own request ids came back. ARGS="--with-llm"
# also drives /sql and /agent, which costs real money per call.
obs-report:
	$(UV) run python scripts/observability_report.py $(ARGS)

# Host and port are variables because the UI finds the API through
# API_BASE_URL; changing one without the other is the obvious way to break
# the pair, so both read the same defaults.
API_HOST ?= 127.0.0.1
API_PORT ?= 8000

# No --reload by default: the reloader restarts the process on every edit and
# each restart throws away the loaded embedding models, which is a ~600 MB
# reload on the next /kb/ask. Use `make api RELOAD=--reload` while editing.
api:
	$(UV) run uvicorn football_ai.api.app:app --host $(API_HOST) --port $(API_PORT) $(RELOAD)

# Needs `make api` in another terminal. The UI never touches the database
# directly - one path to the data, one place the rules are enforced.
ui:
	$(UV) run streamlit run src/football_ai/ui/app.py

test:
	$(UV) run pytest

test-data:
	$(UV) run pytest -m data

test-db:
	$(UV) run pytest -m db

lint:
	$(UV) run ruff check .

fmt:
	$(UV) run ruff format .

check: lint
	$(UV) run ruff format --check .
	$(UV) run pytest

# Day 20. Local equivalent of CI's three eval-gate jobs, run sequentially
# instead of in parallel - useful for reproducing a CI failure by hand, not
# for timing it (the three run concurrently in Actions). Needs a loaded db,
# a built kb corpus, built vectors, and an LLM key.
ci-gate: eval-sql-fast eval-rag-fast agent-smoke-fast

IMAGE ?= football-ai-api
demo-up:
	$(UV) run python scripts/demo.py up

demo-down:
	$(UV) run python scripts/demo.py down

image:
	docker build -f infra/Dockerfile -t $(IMAGE) .
