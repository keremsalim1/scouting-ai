# Day 22 — An on-demand demo from the laptop, at no hosting cost

**Date:** 2026-12-24
**Status:** direction approved by the owner; revised from the Azure VM draft
**Plan row:** `docs/PLAN.md` Day 22 · **New decision to record:** D-051

Items marked **[call]** were chosen while writing this document, not by the project
owner.

---

## 1. Intent

Let someone else open the finished system in a browser during an interview or demo,
without the owner paying for a server or adding a payment method. The owner runs one
command, sends a link and a password, and shuts everything down afterwards. The Day 23
README and video are the permanent showcase.

## 2. Goals

1. The API and UI run in Docker next to the existing database.
2. `make demo-up` prints a public HTTPS link once the system is ready.
   `make demo-down` closes the link and frees the containers' memory.
3. A visitor needs a password, and cannot spend the LLM budget without bound.
4. LLM spend is counted completely, or the limit in goal 3 means nothing.
5. The 30-second criterion is measured through the public link.

### Acceptance criteria

| Measured | Gate |
| --- | --- |
| First player profile through the public link, after ready | < 30 s |
| First agent question that needs no methodology search, through the link, after ready | < 30 s |
| `/health` on the laptop returns 200 with `status: ok` | yes |
| UI shows "openplay (Noah Bair), CC-BY 4.0" | yes |
| After `demo-down`, the link no longer works | yes |
| `hybrid_rerank` methodology question | reported, no gate |
| `demo-up` to ready, and peak container memory | reported, no gate |

**The plan row's "VM veya Cloud Run" is not met, and will be recorded as not met.** It is
a budget decision (D-051), not a completed deployment.

### Non-goals

Always-on hosting, a stable address, automated server provisioning, HTTPS certificates of
our own, user accounts, and Langfuse dashboards.

### Anti-goals

- A public page that lets strangers use the owner's LLM key.
- A link that comes back by itself when Docker or the laptop restarts.
- Changing retrieval models, precision or thresholds to save memory. The thresholds are
  calibrated (D-035).

## 3. What was found

| Finding | Consequence |
| --- | --- |
| The laptop has 15.7 GB RAM. There is no `.wslconfig`, so Docker is expected to get its default of about half. | Tight against the two models' 4.5 GB plus Postgres, API and UI. Measure; raise the limit only if needed. |
| `bge-m3` and the reranker are 2.27 GB of weights each. Comments in the code say "~600 MB". | Correct the comments. |
| Both models are already in the laptop's Hugging Face cache. | Mount that folder read-only and run offline. No second download. |
| On Linux, the locked torch pulls about 2.5 GB of GPU libraries. The CPU build `torch 2.15.0+cpu` exists; the remaining wheels total about 350 MB. | Install the CPU build in the image, leaving `uv.lock` alone. The earlier local build failed downloading the GPU version (D-045). |
| `ModelCache` holds its lock only while creating wrappers; weights load on first use. | `/health` says "loaded" too early, and two first requests can both load. |
| The UI attaches the API key for every visitor. | At 60 requests/min and $0.002559 per `/sql` call, the theoretical ceiling is about $9.21/hour. |
| **The agent's `sql_query` tool creates its own LLM client, and nobody reads its token counts.** | Every published agent cost leaves those tokens out, including Day 16's $0.0816 and Day 21's `/agent` figure wherever that tool ran. |
| `/agent` records nothing when it ends in `QuotaExhausted`. | Same gap, on the failure path. |
| Gemini Flash prices double on 2027-01-01, and `llm_pricing.yaml` has no dated prices. | Costs would be reported at half the real value. |
| Compose publishes Postgres on all interfaces. | Bind it to `127.0.0.1`. |
| There is no `.dockerignore`. | `data/`, `.env` and `mlflow.db` are sent as build context. |

## 4. Approaches considered

| Approach | Trade-off | Outcome |
| --- | --- | --- |
| Azure for Students VM | No cash cost, but the owner's student account was not recognised | Dropped |
| Hetzner, created and deleted per demo | Roughly €0.55/day before VAT; needs a payment method, and a forgotten server keeps billing | Declined by the owner |
| **Laptop plus Cloudflare quick tunnel** | €0, no account; the laptop must stay on, the link changes every time, and Cloudflare describes quick tunnels as for testing | **Chosen** |
| Cloud Run | Expensive always-on, slow when scaled to zero | Rejected |

## 5. Design

```
visitor ──HTTPS──> Cloudflare ──> cloudflared ──> ui ──> api ──> db
                                                          └────> Gemini
```

`cloudflared` connects outwards, so no port is opened on the laptop or router. It points
only at the UI. The API and UI are also published on `127.0.0.1` for the owner.

**Image.** API and UI share `infra/Dockerfile`, with the CPU build of torch. A test ties
the Dockerfile's torch version and excluded GPU packages to `uv.lock`, so an upgrade
cannot leave them behind. Add `.dockerignore`.

**Compose.** `infra/docker-compose.demo.yml` extends the existing file with `api`, `ui`
and `cloudflared`. It reuses the loaded database volume, so nothing is reloaded for a
demo. The API gets only the read-only database user. New services use `restart: "no"`:
a public link must come from someone running `demo-up`.

**Readiness.** With `API_WARM_MODELS=1`, the API runs one real embedding and one real
rerank at startup. The `*_loaded` fields mean that weights are in memory. If warm-up
fails, the API still starts, since profiles, reports and SQL do not need the models, but
`demo-up` reports failure and does not open the tunnel **[call]**.

**Password.** The UI asks for `DEMO_PASSWORD` before rendering or calling anything.
Unset means no prompt, for `make ui`. Compose refuses to start without it. Attempts are
not limited, so the value must be long and random.

**Spend cap.** `LLM_BUDGET_USD`, default $0.50 in the demo **[call]**, counts LLM cost
since the API started. Once reached, `/sql`, `/agent` and `/report?narrative=true` return
**402** with a message naming the demo budget. 429 already means two other things: our
rate limit and the provider's quota. Everything that needs no LLM keeps working. Requests
in progress finish, so the cap can be overshot slightly. A model with no listed price is
refused while a cap is set.

**Complete counting.** `/agent` creates both LLM clients itself, passes them in, and
records both in a `finally` block.

**Dated prices.** A model entry may list later prices with a start date. Cost functions
use the price for today unless given a date.

**Portability.** The same image and Compose files work on a Linux server. A server would
also need its data loaded, a certificate and a fixed address; that is not built here.

## 6. Testing

- Unit tests for cap, pricing, password, warm-up, readiness, and tunnel-link parsing.
- The demo link is opened only after readiness, and never when data is missing.
- Retrieval in the container gives the same decisions as on the laptop for one covered
  question and one trap.
- One real run through the public link, in a browser, from `demo-up` to `demo-down`.
- Existing unit and database suites stay green.

## 7. Risks

| Risk | Response |
| --- | --- |
| Docker runs out of memory | Measure first. If a container is killed, propose a `.wslconfig` limit to the owner; it is a machine-wide setting |
| Slow connection stalls the image build | CI already proves the image; the build cache keeps finished downloads |
| Quick tunnel is unavailable on the day | Share the screen over `127.0.0.1`, or show the Day 23 video |
| Provider outage | Profile, report, xG and similarity need no LLM |
