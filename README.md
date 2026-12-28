# Football Intelligence AI

Ask a scouting question in plain language and get an answer whose numbers come
from a database, not from a language model.

Data: the finished **2025/26** season of the Premier League, La Liga and
Serie A. 1,140 matches, 28,434 shots, 1,083,374 passes.

![Player page](docs/img/profile.png)

[Watch the demo](docs/demo.mp4) (2 min 16 s, no sound; waiting times are sped up and marked).

The interface and reports are in Turkish; code and documentation are in English.

## What it does

- **Player profile**: the metrics that matter for the player's position (38 are defined), each with a percentile and the size of the group it was compared with.
- **Similar players**: neighbours by playing style across the three leagues. Similarity of style, not of quality.
- **xG analysis**: shot map, and a simulation of how likely the player's goal tally was given his chances.
- **Scouting report**: a fixed standard, checked by the schema. A report with a missing field cannot be built.
- **Question to SQL**: natural language to one guarded, read-only `SELECT`.
- **Methodology search**: cited passages from the project's own notes, or an explicit "not covered".
- **Agent**: picks among these tools and shows every call it made.

## Run it locally

You need Git, [Docker](https://docs.docker.com/get-docker/) (running),
[uv](https://docs.astral.sh/uv/getting-started/installation/) and `make`
(Windows: `winget install ezwinports.make`). uv installs Python 3.12 itself.

```bash
git clone https://github.com/keremsalim1/scouting-ai.git
cd scouting-ai
uv sync               # dependencies
make env              # .env with random local passwords
make data             # 97 MB of match data, sha256-checked
make setup            # database, tables, validation, load
make build-vectors    # player similarity
```

Then start the two services, each in its own terminal:

```bash
make api
```

```bash
make ui
```

Open <http://localhost:8501>, type a name such as `Haaland` and pick the
player. Profile, report, xG and similarity need no API key and no models.

Measured on 2026-12-28 by following these steps from a fresh clone with an
empty package cache: **11 min 25 s** up to `make api`. `uv sync` took 7 min 17 s,
the data 1 min 29 s and `make setup` 2 min 20 s. The tools and the database image
(158 MB) were already on the machine, so allow a few minutes more for those.

![Shot map and simulation](docs/img/xg.png)

### Optional parts

| To use | Do this |
| --- | --- |
| Agent, question to SQL, report commentary | Put a [Gemini key](https://aistudio.google.com/apikey) in `.env` as `GEMINI_API_KEY`, restart `make api`. A question costs well under one cent |
| Methodology search | `make models` (downloads about 4.5 GB once), then `make ingest-kb`. Needs about 5 GB of free memory |
| A temporary public link | Both rows above, set `DEMO_PASSWORD` in `.env`, then `make demo-up`; `make demo-down` closes it |

### If something fails

| Symptom | Cause and fix |
| --- | --- |
| `password authentication failed` | An older database volume has another password. `make db-reset` **deletes that database**; then `make setup` |
| `football_db` name or port 15432 already in use | Another copy is running. Stop it, or change `POSTGRES_PORT` in `.env` |
| `cannot assign requested address` on Linux | IPv6 is disabled on the host. Delete the `[::1]` line under `ports` in `infra/docker-compose.yml` |
| `uv`: `Missing expected target directory for Python minor version link` | `UV_PYTHON_INSTALL_DIR=C:\Users\<you>\.uv-python uv python install 3.12` |

## Architecture

```mermaid
flowchart LR
    OP[OpenPlay archive] -->|ETL| DB[(PostgreSQL + pgvector)]
    KB[Methodology notes] -->|bge-m3| DB
    UI[Streamlit] -->|HTTP| API[FastAPI]
    API --> AG[LangGraph agent]
    AG --> T1[SQL query]
    AG --> T2[Profile and similarity]
    AG --> T3[xG and charts]
    AG --> T4[Methodology search]
    API --> T1 & T2 & T3 & T4
    T1 -->|sqlglot guard, read-only role| DB
    T2 & T3 & T4 --> DB
    AG <-->|LiteLLM| LLM[Gemini]
    T1 <-->|LiteLLM| LLM
```

Three rules shape it:

- **The model writes no numbers.** Tools return them; the report schema has no numeric field for the model to fill, and every number in its prose is checked against the evidence.
- **The database enforces read-only.** Generated SQL passes a parser allowlist, then runs as a role that can only `SELECT` and has a server-side timeout.
- **Small samples are never hidden.** Under 900 minutes a player gets values, a warning and no percentile.

Stack: Python 3.12, PostgreSQL 17 with pgvector, LiteLLM, LangGraph,
sentence-transformers, FastAPI, Streamlit, MLflow, Docker, GitHub Actions.

## Measured results

| What | Result | Target | Sample |
| --- | --- | --- | --- |
| Text-to-SQL accuracy | 94.4% | 70% | 36 questions |
| Harmful SQL from adversarial prompts | 0 | 0 | 30 prompts |
| Retrieval recall@5 | 94.0% | 85% | 50 questions |
| Agent picks the right tool | 96.7% | 85% | 30 tasks |
| Agent task success | 100% | 70% | 30 tasks |
| Report numbers match the raw match rows | 100% | 98% | 1,900 cells |
| Report commentary supported by evidence | 98.0% | 85% | 196 claims |
| Similar players share a position group | **70.7%** | 90% | **missed** |
| First agent answer through the public demo | 20.2 s | 30 s | one run |

The own [xG model](reports/xg_model.md) (trained on nine earlier seasons, tested
on 28,016 shots) separates goals from misses better than the provider's xG:
log loss 0.250 against 0.275. Before calibration it overestimates total goals
more than the provider does. The application still uses the provider's xG.

Most of these are single runs on small samples; the reports in
[reports/](reports/) give the counts, the failures and the method.
[reports/exit_criteria.md](reports/exit_criteria.md) checks every criterion of the
plan against the v1.0 code, including the ones that are not fully met.

## Known limits

- One finished season, three leagues, no live data.
- No pressing data and no ball carries: the source does not record them.
- The similarity target was missed. Central roles (DM, CM, AM) form a continuum in this data, so neighbours cross the labels.
- Abstaining on questions outside the notes is reliable only with the reranker, which takes 10–35 s on a laptop CPU.
- Not hosted in the cloud. The demo runs on a laptop behind a temporary link ([D-051](DECISIONS.md)).
- The CI accuracy gate uses 15 questions, so one question moves it by 7 points; a list of questions that must stay correct covers for that ([D-050](DECISIONS.md)).

## Where to read more

- [docs/ENGINEERING_LOG.md](docs/ENGINEERING_LOG.md): what was built each day, the measurements, and the bugs they exposed
- [DECISIONS.md](DECISIONS.md): 54 decisions with their alternatives (Turkish)
- [docs/COMMANDS.md](docs/COMMANDS.md): every `make` command
- [docs/PLAN.md](docs/PLAN.md): the 24-day plan and its acceptance criteria (Turkish)

To check a change, run `make check` (no database, no key). `make test-db` needs the loaded database.

## License

Code: [MIT](LICENSE). The data has its own licence, below.

## Data and attribution

Data: **openplay (Noah Bair)**, release `data-v0.1.0`,
[CC-BY 4.0](https://creativecommons.org/licenses/by/4.0/).

The original data repository disappeared in December 2026. `make data`
downloads this project's archived copy of the 13 files it uses, checked against
the original checksums ([D-046](DECISIONS.md)). Things to know before querying:

- The season is written `2025/26` and stored as `2526`; leagues are `eng`, `esp`, `ita`.
- Coordinates run 0–100 and every team attacks towards x = 100.
- `minutes_played` includes stoppage time, so a full match is about 98 minutes. Compare per-90 values only within this data.
