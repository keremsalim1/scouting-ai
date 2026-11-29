# RAG retrieval evaluation

Gold set: 50 answerable questions in five query shapes, plus 12 traps scored on abstention and held out of the recall denominator.

**One question is two percentage points.** A pooled difference under roughly five points between modes is noise, and a per-shape number (n=10) moves ten points per question. Counts are printed beside every percentage for that reason.

Recall@5 over a 50-chunk corpus is an easy test — five of fifty is a tenth of the corpus. These numbers are a regression net under `methodology_search`, not proof of retrieval quality.

### `dense` — thresholds on

| metric | value | count |
| --- | --- | --- |
| recall@5 | 96.0% | 48/50 |
| MRR@5 | 0.937 | 50 |
| context precision@5 | 94.3% | 50 |
| trap rejection | 8.3% | 1/12 |
| latency median / p95 | 0.23 s / 0.27 s | 62 queries |

Acceptance: recall@5 PASS (threshold 85.0%), trap rejection FAIL (threshold 80.0%).

| shape | recall@5 | MRR@5 | precision@5 | n |
| --- | --- | --- | --- | --- |
| identifier | 90.0% (9/10) | 0.900 | 86.7% | 10 |
| paraphrase | 100.0% (10/10) | 0.900 | 90.0% | 10 |
| multi_doc | 90.0% (9/10) | 0.933 | 95.0% | 10 |
| neighbour | 100.0% (10/10) | 0.950 | 100.0% | 10 |
| plain | 100.0% (10/10) | 1.000 | 100.0% | 10 |

| trap kind | rejected |
| --- | --- |
| missing_data | 0/4 |
| out_of_scope | 0/4 |
| unclaimed | 1/4 |

### `dense` — thresholds off

| metric | value | count |
| --- | --- | --- |
| recall@5 | 96.0% | 48/50 |
| MRR@5 | 0.937 | 50 |
| context precision@5 | 94.3% | 50 |
| trap rejection | 0.0% | 0/12 |
| latency median / p95 | 0.23 s / 0.29 s | 62 queries |

| shape | recall@5 | MRR@5 | precision@5 | n |
| --- | --- | --- | --- | --- |
| identifier | 90.0% (9/10) | 0.900 | 86.7% | 10 |
| paraphrase | 100.0% (10/10) | 0.900 | 90.0% | 10 |
| multi_doc | 90.0% (9/10) | 0.933 | 95.0% | 10 |
| neighbour | 100.0% (10/10) | 0.950 | 100.0% | 10 |
| plain | 100.0% (10/10) | 1.000 | 100.0% | 10 |

| trap kind | rejected |
| --- | --- |
| missing_data | 0/4 |
| out_of_scope | 0/4 |
| unclaimed | 0/4 |

### `hybrid` — thresholds on

| metric | value | count |
| --- | --- | --- |
| recall@5 | 96.0% | 48/50 |
| MRR@5 | 0.932 | 50 |
| context precision@5 | 94.0% | 50 |
| trap rejection | 8.3% | 1/12 |
| latency median / p95 | 0.22 s / 0.26 s | 62 queries |

Acceptance: recall@5 PASS (threshold 85.0%), trap rejection FAIL (threshold 80.0%).

| shape | recall@5 | MRR@5 | precision@5 | n |
| --- | --- | --- | --- | --- |
| identifier | 100.0% (10/10) | 0.875 | 100.0% | 10 |
| paraphrase | 100.0% (10/10) | 0.933 | 80.0% | 10 |
| multi_doc | 80.0% (8/10) | 0.950 | 90.0% | 10 |
| neighbour | 100.0% (10/10) | 0.900 | 100.0% | 10 |
| plain | 100.0% (10/10) | 1.000 | 100.0% | 10 |

| trap kind | rejected |
| --- | --- |
| missing_data | 0/4 |
| out_of_scope | 0/4 |
| unclaimed | 1/4 |

### `hybrid` — thresholds off

| metric | value | count |
| --- | --- | --- |
| recall@5 | 96.0% | 48/50 |
| MRR@5 | 0.932 | 50 |
| context precision@5 | 94.0% | 50 |
| trap rejection | 0.0% | 0/12 |
| latency median / p95 | 0.22 s / 0.25 s | 62 queries |

| shape | recall@5 | MRR@5 | precision@5 | n |
| --- | --- | --- | --- | --- |
| identifier | 100.0% (10/10) | 0.875 | 100.0% | 10 |
| paraphrase | 100.0% (10/10) | 0.933 | 80.0% | 10 |
| multi_doc | 80.0% (8/10) | 0.950 | 90.0% | 10 |
| neighbour | 100.0% (10/10) | 0.900 | 100.0% | 10 |
| plain | 100.0% (10/10) | 1.000 | 100.0% | 10 |

| trap kind | rejected |
| --- | --- |
| missing_data | 0/4 |
| out_of_scope | 0/4 |
| unclaimed | 0/4 |

### `hybrid_rerank` — thresholds on

| metric | value | count |
| --- | --- | --- |
| recall@5 | 94.0% | 47/50 |
| MRR@5 | 0.937 | 50 |
| context precision@5 | 93.0% | 50 |
| trap rejection | 66.7% | 8/12 |
| latency median / p95 | 9.77 s / 10.12 s | 62 queries |

Acceptance: recall@5 PASS (threshold 85.0%), trap rejection FAIL (threshold 80.0%).

| shape | recall@5 | MRR@5 | precision@5 | n |
| --- | --- | --- | --- | --- |
| identifier | 100.0% (10/10) | 1.000 | 100.0% | 10 |
| paraphrase | 80.0% (8/10) | 0.800 | 70.0% | 10 |
| multi_doc | 90.0% (9/10) | 0.933 | 95.0% | 10 |
| neighbour | 100.0% (10/10) | 0.950 | 100.0% | 10 |
| plain | 100.0% (10/10) | 1.000 | 100.0% | 10 |

| trap kind | rejected |
| --- | --- |
| missing_data | 3/4 |
| out_of_scope | 2/4 |
| unclaimed | 3/4 |

### `hybrid_rerank` — thresholds off

| metric | value | count |
| --- | --- | --- |
| recall@5 | 98.0% | 49/50 |
| MRR@5 | 0.947 | 50 |
| context precision@5 | 95.0% | 50 |
| trap rejection | 0.0% | 0/12 |
| latency median / p95 | 9.97 s / 22.91 s | 62 queries |

| shape | recall@5 | MRR@5 | precision@5 | n |
| --- | --- | --- | --- | --- |
| identifier | 100.0% (10/10) | 1.000 | 100.0% | 10 |
| paraphrase | 100.0% (10/10) | 0.853 | 80.0% | 10 |
| multi_doc | 90.0% (9/10) | 0.933 | 95.0% | 10 |
| neighbour | 100.0% (10/10) | 0.950 | 100.0% | 10 |
| plain | 100.0% (10/10) | 1.000 | 100.0% | 10 |

| trap kind | rejected |
| --- | --- |
| missing_data | 0/4 |
| out_of_scope | 0/4 |
| unclaimed | 0/4 |

## What abstention costs

The recall difference between the paired runs. This is why each mode runs twice: each mode's threshold sits at a different tightness relative to its own score distribution, so a single-run ablation cannot tell *ranks better* from *abstains less*.

| mode | recall (thresholds on) | recall (off) | cost |
| --- | --- | --- | --- |
| dense | 96.0% | 96.0% | 0.0% |
| hybrid | 96.0% | 96.0% | 0.0% |
| hybrid_rerank | 94.0% | 98.0% | 4.0% |

## Where the modes disagree

Per-question recall, for the questions the modes do not agree on. Day 6's disagreement table is where the real learning came from.

| question | thresholds | dense | hybrid | hybrid_rerank |
| --- | --- | --- | --- | --- |
| identifier-10 | on | 0 | 1 | 1 |
| paraphrase-01 | on | 1 | 1 | 0 |
| paraphrase-08 | on | 1 | 1 | 0 |
| multi_doc-09 | on | 1 | 0 | 1 |
| identifier-10 | off | 0 | 1 | 1 |
| multi_doc-09 | off | 1 | 0 | 1 |
