"""Supervised machine learning (day 18).

Separate from `football_ai.metrics` and `football_ai.scouting`, which compute
declared formulas over OpenPlay's own numbers. This package *trains* models and
is the only part of the project whose input is parquet rather than Postgres:
the database holds the frozen 2025/26 season, and training needs twelve.

It must not import from `football_ai.evals` — that package measures production
code, so depending on it would make the eval suite a runtime dependency of
model training.
"""
