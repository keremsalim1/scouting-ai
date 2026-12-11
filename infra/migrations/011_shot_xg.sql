-- 011_shot_xg.sql
--
-- Day 18: per-shot predictions from our own xG model.
--
-- This table exists to leave a door open, not to be read. Nothing in the
-- product queries it today: OpenPlay's `openplay_xg_v1` stays canonical
-- because swapping the xG source would move the four xG metrics in
-- `config/metrics.yaml`, every percentile derived from them, day 8's
-- similarity vectors, and 38 gold-set references across the day 6, 16 and 17
-- benchmarks -- with days 19-24 then calibrating thresholds against a
-- different system. D-040 already refused that move once, for Day 4's
-- `npxg_per_shot` denominator, for the same reason. Wiring the model in is a
-- separate decision taken with the measured numbers in hand.
--
-- ---------------------------------------------------------------------------
-- No foreign key to football.shots, and that is deliberate.
-- ---------------------------------------------------------------------------
-- Postgres refuses to truncate a table that another table references. Verified
-- on throwaway tables rather than assumed:
--
--   ERROR:  cannot truncate a table referenced in a foreign key constraint
--   DETAIL:  Table "child" references "parent".
--   HINT:    Truncate table "child" at the same time, or use TRUNCATE ... CASCADE.
--
-- `src/football_ai/data/load.py:135` issues a plain `truncate table` naming the
-- ETL's fact tables, and `shots` is one of them. An FK here would therefore
-- break `make etl` and `make setup` -- and only the next time ETL ran, long
-- after this day, surfacing somewhere that looks unrelated.
--
-- Three options were weighed. Adding `shot_xg` to the ETL's truncate list works
-- (a single TRUNCATE naming both tables is accepted) but makes `make setup`
-- silently destroy model output. `TRUNCATE ... CASCADE` works but empties
-- tables nobody named, which is exactly the silent data loss this project
-- avoids. So: no FK, and `football_ai.ml.xg.persist.count_orphans` plus its
-- tests carry the integrity guarantee instead. `data_quality` already
-- established the "not an ETL fact table" class, so this is not a new idea.
--
-- `comp` and `season` are denormalised here for the same reason they are on
-- every other fact table: the season is frozen and loads are full reloads.

create table football.shot_xg (
    match_id        integer     not null,
    event_id        bigint      not null,
    event_id_sub    smallint    not null,
    comp            text        not null,
    season          text        not null,
    model_name      text        not null,
    model_version   text        not null,
    xg_pred         real        not null,
    created_at      timestamptz not null default now(),

    -- `model_name` is part of the key so several models coexist and a rerun
    -- replaces one model's rows without touching another's.
    primary key (match_id, event_id, event_id_sub, model_name)
);

create index on football.shot_xg (model_name, season);


-- ---------------------------------------------------------------------------
-- Hidden from the read-only role on purpose.
-- ---------------------------------------------------------------------------
-- `001_schema.sql:426` sets `alter default privileges in schema football grant
-- select on tables to football_ro`, and its own comment says "views added on
-- day 3 and tables added later inherit SELECT automatically". So doing nothing
-- here would hand the text-to-SQL agent a second column called `xg`.
--
-- D-022 settled that the role is the primary defence and the sqlglot allowlist
-- is only fast failure. The allowlist (`src/football_ai/data/db.py`) would not
-- list this table today, but that is the weaker of the two layers. If the agent
-- could read it, it could produce numbers under the word "xG" that contradict
-- the canonical metric, and no later check would catch that.
--
-- Granting access is a deliberate act, taken only if the model is wired in.
revoke all on football.shot_xg from football_ro;
