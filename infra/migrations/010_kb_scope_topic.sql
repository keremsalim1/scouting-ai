-- 010_kb_scope_topic.sql
--
-- Day 12: allow the `scope` topic in football.kb_chunks.
--
-- Why this file exists at all: 008 put the corpus's topic list in a check
-- constraint precisely so that adding a *new kind* of note costs a migration
-- while adding another note of an existing kind costs nothing. That friction
-- did its job - `kb/scope-and-limitations.md` was rejected at ingest rather
-- than quietly widening the corpus - so the constraint is amended, not
-- dropped.
--
-- Why the note was needed: day 11 measured trap rejection at 10/12 and
-- root-caused both failures to the same gap. The corpus documents the
-- project's methods at length but never states its own boundaries, so
-- "2024/25 sezonu verisi mevcut mu?" (0.388) and "Projenin kendi eğittiği bir
-- xG modeli var mı?" (0.380) retrieved genuinely related passages and the
-- reranker had no reason to refuse. The honest fix is for the corpus to
-- assert its limits - after which those two questions have answers and move
-- out of the trap set into the gold set (D-037).

alter table football.kb_chunks
    drop constraint kb_chunks_topic_check;

alter table football.kb_chunks
    add constraint kb_chunks_topic_check
        check (topic in (
            'shooting', 'creation', 'passing', 'progression', 'defending',
            'duels', 'discipline', 'goalkeeping',
            'per90_normalization', 'minutes_threshold',
            'percentile_methodology', 'possession_adjustment',
            'position_groups', 'similarity_meaning', 'zscore_cosine',
            'xg_regression', 'sample_warnings',
            'openplay_data_model', 'season_vs_club', 'possession_proxy',
            'data_quality_policy', 'metric_glossary',
            -- Day 12: what the project does *not* have. The only topic that
            -- describes the corpus itself rather than a football method.
            'scope'
        ));
