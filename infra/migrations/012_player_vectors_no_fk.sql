-- 012_player_vectors_no_fk.sql
--
-- Day 20: drop football.player_vectors' foreign key to football.players,
-- because it breaks `make etl` and `make setup`.
--
-- ---------------------------------------------------------------------------
-- This is migration 011's decision, applied to the table that already had the
-- defect.
-- ---------------------------------------------------------------------------
-- 011 refused to put an FK on `shot_xg` for exactly this reason and wrote the
-- failure out in full:
--
--   ERROR:  cannot truncate a table referenced in a foreign key constraint
--   DETAIL:  Table "child" references "parent".
--
-- It also predicted when the damage would surface: "only the next time ETL
-- ran, long after this day, surfacing somewhere that looks unrelated". That is
-- what happened here - except the table that broke was not `shot_xg` but
-- `player_vectors`, which has carried `references football.players` since
-- migration 005 on day 8. `players` is in the ETL's truncate list, so from day
-- 8 onwards `make etl` has failed on any database where `make build-vectors`
-- had been run:
--
--   DETAIL:  Table "player_vectors" references "players".
--
-- Twelve days passed without anyone noticing, and the reason is structural
-- rather than careless: the season is frozen data, so after day 8 there was no
-- reason to reload it, and CI never ran ETL until day 20's eval gates needed
-- real rows. Reproduced on the developer's own database before writing this,
-- not inferred from the CI log alone.
--
-- 011 weighed three options and the weighing holds verbatim here:
--
--   1. Add `player_vectors` to the ETL's truncate list. Works - a single
--      TRUNCATE naming both tables is accepted - but makes `make setup`
--      silently destroy 3,216 vectors that take a separate command and real
--      time to rebuild. `make setup` does not build vectors, so it would
--      quietly undo work it cannot redo.
--   2. `TRUNCATE ... CASCADE`. Works but empties tables nobody named, which is
--      the silent data loss this project exists to avoid.
--   3. No FK, with the integrity guarantee carried by an explicit orphan
--      count. `data_quality` and `shot_xg` already established the "not an ETL
--      fact table" class.
--
-- Option 3, same as 011. The guarantee moves to
-- `football_ai.scouting.similarity.count_orphan_vectors`, which has a test
-- that writes a deliberately broken key and proves the check can return
-- non-zero - a checker that can only ever report zero is indistinguishable
-- from one that never ran (D-042).
--
-- Note what is NOT weakened: the FK was never what kept vectors correct.
-- Day 8's `StaleVectorsError` already refuses vectors whose stored
-- `metric_keys` or `min_minutes` no longer match live configuration, and that
-- check is about population drift, which an FK cannot see. Referential
-- integrity here only ever meant "this player_id exists", and a full reload of
-- frozen data reproduces every id identically.

alter table football.player_vectors
    drop constraint if exists player_vectors_player_id_fkey;

comment on table football.player_vectors is
    'Similarity vectors (day 8). Deliberately carries no FK to players: it '
    'would block the ETL''s TRUNCATE. Integrity is checked by '
    'football_ai.scouting.similarity.count_orphan_vectors. See 012.';
