"""Our own shot-based xG model (day 18).

OpenPlay ships its own xG (`openplay_xg_v1`) and the whole product is built on
it, so this package exists to be *measured against* that reference, not to
replace it. Nothing here changes a number the product already reports:
swapping the xG source would move four metrics in `config/metrics.yaml`, every
percentile derived from them, the day-8 similarity vectors, and 38 gold-set
references across the day-6, day-16 and day-17 benchmarks. D-040 already
refused that move once for the same reason.

Pipeline: `data` loads and splits, `features` builds a pre-shot-only matrix,
`models` fits, `scoring` measures calibration, `compare` puts us next to
OpenPlay, `report`/`plots` render, `persist` stores per-shot predictions.
"""
