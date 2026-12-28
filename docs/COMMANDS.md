# Commands

Run `make help` for the short list.

| Command | Purpose |
| --- | --- |
| `make env` | create `.env` with random local passwords; never overwrites |
| `make data` | download the OpenPlay archive, sha256-checked, no account needed |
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
| `make build-vectors` | build the similarity vectors (needs a loaded database) |
| `make models` | download both retrieval models, about 4.5 GB once |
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
