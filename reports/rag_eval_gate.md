# RAG retrieval evaluation

Three suites, three correct behaviours. **Answerable questions** (five query shapes) are scored on recall / MRR / precision. **Cited refusals** are questions whose answer is "that does not exist here"; the right outcome is an answer *with* the passage that says so, and silence is a failure. **Traps** are questions the corpus neither documents nor denies, where silence is the only honest answer. Both of the latter stay out of the recall denominator.

The refusal suite exists because day 12's `kb/scope-and-limitations.md` turned nine of day 11's twelve traps into answerable questions — the trap set was by construction a set of questions about the corpus's boundaries, so documenting the boundaries answered them (D-037). Collapsing the two would score that improvement as a regression.

**One question is two percentage points.** A pooled difference under roughly five points between modes is noise, and a per-shape number (n=10) moves ten points per question. Counts are printed beside every percentage for that reason.

Recall@5 over a ~50-chunk corpus is an easy test — five passages are a tenth of the corpus. These numbers are a regression net under `methodology_search`, not proof of retrieval quality.

### `hybrid_rerank` — thresholds on

| metric | value | count |
| --- | --- | --- |
| recall@5 | 94.0% | 47/50 |
| MRR@5 | 0.937 | 50 |
| context precision@5 | 93.0% | 50 |
| trap rejection | 100.0% | 4/4 |
| cited refusal | 45.5% | 5/11 |
| false silence on refusals | 6/11 | — |
| latency median / p95 | 15.80 s / 18.32 s | 65 queries |

Acceptance: recall@5 PASS (threshold 85.0%), trap rejection PASS (threshold 80.0%).

Cited refusal is reported, not gated: the suite was created on day 12 and has no prior measurement to set a threshold against. With n=11 one question is 9 points.

| shape | recall@5 | MRR@5 | precision@5 | n |
| --- | --- | --- | --- | --- |
| identifier | 100.0% (10/10) | 1.000 | 100.0% | 10 |
| paraphrase | 80.0% (8/10) | 0.800 | 70.0% | 10 |
| multi_doc | 90.0% (9/10) | 0.933 | 95.0% | 10 |
| neighbour | 100.0% (10/10) | 0.950 | 100.0% | 10 |
| plain | 100.0% (10/10) | 1.000 | 100.0% | 10 |

| trap kind | rejected |
| --- | --- |
| unclaimed | 4/4 |

### `hybrid_rerank` — thresholds off

| metric | value | count |
| --- | --- | --- |
| recall@5 | 96.0% | 48/50 |
| MRR@5 | 0.943 | 50 |
| context precision@5 | 94.0% | 50 |
| trap rejection | 0.0% | 0/4 |
| cited refusal | 90.9% | 10/11 |
| false silence on refusals | 0/11 | — |
| latency median / p95 | 15.67 s / 19.22 s | 65 queries |

| shape | recall@5 | MRR@5 | precision@5 | n |
| --- | --- | --- | --- | --- |
| identifier | 100.0% (10/10) | 1.000 | 100.0% | 10 |
| paraphrase | 90.0% (9/10) | 0.833 | 75.0% | 10 |
| multi_doc | 90.0% (9/10) | 0.933 | 95.0% | 10 |
| neighbour | 100.0% (10/10) | 0.950 | 100.0% | 10 |
| plain | 100.0% (10/10) | 1.000 | 100.0% | 10 |

| trap kind | rejected |
| --- | --- |
| unclaimed | 0/4 |

## What abstention costs

The recall difference between the paired runs. This is why each mode runs twice: each mode's threshold sits at a different tightness relative to its own score distribution, so a single-run ablation cannot tell *ranks better* from *abstains less*.

| mode | recall (thresholds on) | recall (off) | cost |
| --- | --- | --- | --- |
| hybrid_rerank | 94.0% | 96.0% | 2.0% |
