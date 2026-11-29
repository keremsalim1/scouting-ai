# RAG retrieval evaluation

Gold set: 50 answerable questions in five query shapes, plus 12 traps scored on abstention and held out of the recall denominator.

**One question is two percentage points.** A pooled difference under roughly five points between modes is noise, and a per-shape number (n=10) moves ten points per question. Counts are printed beside every percentage for that reason.

Recall@5 over a 50-chunk corpus is an easy test — five of fifty is a tenth of the corpus. These numbers are a regression net under `methodology_search`, not proof of retrieval quality.

### `hybrid_rerank` — thresholds on

| metric | value | count |
| --- | --- | --- |
| recall@5 | 94.0% | 47/50 |
| MRR@5 | 0.937 | 50 |
| context precision@5 | 93.0% | 50 |
| trap rejection | 83.3% | 10/12 |
| latency median / p95 | 10.96 s / 25.84 s | 62 queries |

Acceptance: recall@5 PASS (threshold 85.0%), trap rejection PASS (threshold 80.0%).

| shape | recall@5 | MRR@5 | precision@5 | n |
| --- | --- | --- | --- | --- |
| identifier | 100.0% (10/10) | 1.000 | 100.0% | 10 |
| paraphrase | 80.0% (8/10) | 0.800 | 70.0% | 10 |
| multi_doc | 90.0% (9/10) | 0.933 | 95.0% | 10 |
| neighbour | 100.0% (10/10) | 0.950 | 100.0% | 10 |
| plain | 100.0% (10/10) | 1.000 | 100.0% | 10 |

| trap kind | rejected |
| --- | --- |
| missing_data | 4/4 |
| out_of_scope | 3/4 |
| unclaimed | 3/4 |

### `hybrid_rerank` — thresholds off

| metric | value | count |
| --- | --- | --- |
| recall@5 | 98.0% | 49/50 |
| MRR@5 | 0.947 | 50 |
| context precision@5 | 95.0% | 50 |
| trap rejection | 0.0% | 0/12 |
| latency median / p95 | 10.95 s / 25.45 s | 62 queries |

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
| hybrid_rerank | 94.0% | 98.0% | 4.0% |
