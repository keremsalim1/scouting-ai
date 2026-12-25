# Day 22 — public demo, measured

Measured on 2026-12-24 on the owner's laptop (i7-11370H, 15.7 GB RAM, Docker
Desktop with 7.6 GiB). `make demo-up` started the database, API, page and a
Cloudflare quick tunnel. Each figure is **one run**, not a distribution.

## Result

**Plan criterion: first answer within 30 s — met.** Timed in a browser through
the public link, from the click or key press until the result was on the page.

| First use through the link | Time | Gate |
| --- | --- | --- |
| Player search and profile (Haaland) | **1.10 s**, radar at 1.90 s | 30 s |
| Agent: "Premier League'de en çok gol atan 5 oyuncu kim?" | **20.20 s** | 30 s |
| Methodology search, `hybrid_rerank` | 16.40 s | reported only |

The two retrieval questions below had already run in the API, so the
methodology figure is a warm one. The five scorers and their goals match the
database. João Pedro also has 15 goals, level with fifth place; the answer
does not mention the tie.

**Plan output "VM or Cloud Run" — not met.** The system runs on a laptop and
the link exists only while it does (D-051).

## Start-up, size and memory

| Measurement | Value | How |
| --- | --- | --- |
| Image build, cold | 895 s | wall clock around `docker build` |
| Image size | 2.64 GB | `docker image inspect`; torch `2.15.0+cpu`, no GPU package |
| `demo-up`, image built | 41 s and 53 s | printed by the script, two runs |
| of which loading both models | 32 s and 35 s | same |
| API memory, highest | 4.49 GB | cgroup `memory.peak`, which includes file cache |
| API memory after the questions | 2.17 GiB | `docker stats` |

No container was killed for memory.

## Same answers as on the laptop

| Question | Laptop | Container |
| --- | --- | --- |
| "xA" | `creation` chunk 0, score 0.98277 | `creation` chunk 0, score 0.98277 |
| Trap: next season's prediction | abstained | abstained |

## Spend cap

Run with `LLM_BUDGET_USD=0.001`, through the page on `127.0.0.1`.

| Step | Result |
| --- | --- |
| First SQL question | answered, $0.002584 |
| Second SQL question | **402 in 19 ms**, "Demo LLM bütçesi doldu" on the page, no tokens |
| Player profile afterwards | opened normally |

The first call went past the limit: a call's cost is known only after it.

Total model cost of these measurements: **$0.0073**. The agent question cost
$0.004756 for 11,911 + 473 tokens; the page shows 4,622 + 313, because it
leaves out the calls made by the `sql_query` tool.

## Closing

After `make demo-down` the link returned HTTP 530, no project container was
left, and the `football_pgdata` volume was still there.

## What only the real run found

1. **`demo-down` failed and the link stayed open.** A placeholder for the model
   folder was read by Compose as an undefined volume. The unit test used a fake
   Docker and passed.
2. **Local database connections hung for over two minutes.** The port had been
   narrowed to `127.0.0.1`, while `.env` says `localhost`, which Windows tries
   as `::1` first. With both loopback addresses published, connecting takes
   0.03-0.05 s.

Both are fixed, each with a test that failed first. A third problem was seen
once and not explained: the very first `demo-up` stopped because port 15432
was still in use while the database container was being recreated. Running the
command again worked.
