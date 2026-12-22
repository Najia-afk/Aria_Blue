-- First half of the move to sentiment sync v2; sentiment_sync_v2_cutover.sql is the second. ENV.md says when to run them.
-- Preparation is additive and deliberately leaves the legacy uniqueness constraint intact.
-- No trigger is installed and this script must not be used to enable the v2 worker.
-- CREATE INDEX CONCURRENTLY cannot run in a transaction; failures may leave partial
-- objects or invalid indexes requiring operator review, not a blind rerun.
\set ON_ERROR_STOP on
\if :{?prepare}
\else
\echo 'Refusing preparation without explicit -v prepare=1.'
SELECT 1 / 0;
\endif
\if :prepare
\else
\echo 'Refusing preparation without explicit -v prepare=1.'
SELECT 1 / 0;
\endif

SET lock_timeout = '3s';
SET statement_timeout = '30min';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'aria_data.session_messages'::regclass
          AND conname = 'uq_session_message_ext_role_hash'
          AND contype = 'u'
          AND pg_get_constraintdef(oid) = 'UNIQUE (external_session_id, role, content_hash)'
    ) THEN
        RAISE EXCEPTION 'expected legacy sentiment uniqueness constraint is missing or different';
    END IF;
END $$;

ALTER TABLE aria_data.session_messages
    ADD COLUMN IF NOT EXISTS engine_source_message_id uuid;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_attribute
        WHERE attrelid = 'aria_data.session_messages'::regclass
          AND attname = 'engine_source_message_id'
          AND atttypid = 'uuid'::regtype AND NOT attisdropped
          AND NOT attnotnull AND NOT atthasdef
    ) THEN
        RAISE EXCEPTION 'engine_source_message_id must be a nullable UUID without a default';
    END IF;
END $$;

DO $$
DECLARE
    queue_oid regclass := to_regclass('aria_engine.sentiment_sync_queue');
BEGIN
    IF queue_oid IS NULL THEN
        CREATE TABLE aria_engine.sentiment_sync_queue (
            message_id uuid PRIMARY KEY,
            session_id uuid NOT NULL,
            queued_at timestamptz NOT NULL DEFAULT now()
        );
        COMMENT ON TABLE aria_engine.sentiment_sync_queue IS 'aria sentiment sync v2:1';
        queue_oid := 'aria_engine.sentiment_sync_queue'::regclass;
    ELSIF obj_description(queue_oid, 'pg_class') IS DISTINCT FROM 'aria sentiment sync v2:1' THEN
        RAISE EXCEPTION 'a sentiment sync queue with unknown ownership already exists';
    END IF;
    IF (SELECT count(*) FROM pg_attribute
        WHERE attrelid = queue_oid AND attnum > 0 AND NOT attisdropped) != 3
       OR NOT EXISTS (
           SELECT 1 FROM pg_attribute WHERE attrelid = queue_oid
             AND attname = 'message_id' AND atttypid = 'uuid'::regtype AND attnotnull
       ) OR NOT EXISTS (
           SELECT 1 FROM pg_attribute WHERE attrelid = queue_oid
             AND attname = 'session_id' AND atttypid = 'uuid'::regtype AND attnotnull
       ) OR NOT EXISTS (
           SELECT 1 FROM pg_attribute WHERE attrelid = queue_oid
             AND attname = 'queued_at' AND atttypid = 'timestamptz'::regtype AND attnotnull AND atthasdef
       ) OR NOT EXISTS (
           SELECT 1 FROM pg_constraint WHERE conrelid = queue_oid AND contype = 'p'
             AND pg_get_constraintdef(oid) = 'PRIMARY KEY (message_id)'
       ) THEN
        RAISE EXCEPTION 'the sentiment sync queue has an unexpected definition';
    END IF;
END $$;

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_sentiment_sync_queue_order
    ON aria_engine.sentiment_sync_queue (queued_at, message_id);
CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS uq_session_message_legacy_hash
    ON aria_data.session_messages (external_session_id, role, content_hash)
    WHERE engine_source_message_id IS NULL;
CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS uq_session_message_engine_source
    ON aria_data.session_messages (engine_source_message_id);

-- IF NOT EXISTS can hide a preexisting index of the wrong shape or an invalid
-- concurrent index. Abort rather than reporting such preparation as complete.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_index i
        WHERE i.indexrelid = to_regclass('aria_engine.idx_sentiment_sync_queue_order')
          AND i.indrelid = 'aria_engine.sentiment_sync_queue'::regclass
          AND i.indisvalid AND i.indisready AND i.indnatts = 2 AND i.indnkeyatts = 2
          AND pg_get_indexdef(i.indexrelid, 1, true) = 'queued_at'
          AND pg_get_indexdef(i.indexrelid, 2, true) = 'message_id'
          AND i.indpred IS NULL
    ) OR NOT EXISTS (
        SELECT 1 FROM pg_index i
        WHERE i.indexrelid = to_regclass('aria_data.uq_session_message_legacy_hash')
          AND i.indrelid = 'aria_data.session_messages'::regclass
          AND i.indisunique AND i.indisvalid AND i.indisready AND NOT i.indisprimary
          AND NOT i.indnullsnotdistinct AND i.indnatts = 3 AND i.indnkeyatts = 3
          AND pg_get_indexdef(i.indexrelid, 1, true) = 'external_session_id'
          AND pg_get_indexdef(i.indexrelid, 2, true) = 'role'
          AND pg_get_indexdef(i.indexrelid, 3, true) = 'content_hash'
          AND pg_get_expr(i.indpred, i.indrelid) = '(engine_source_message_id IS NULL)'
    ) OR NOT EXISTS (
        SELECT 1 FROM pg_index i
        WHERE i.indexrelid = to_regclass('aria_data.uq_session_message_engine_source')
          AND i.indrelid = 'aria_data.session_messages'::regclass
          AND i.indisunique AND i.indisvalid AND i.indisready AND NOT i.indisprimary
          AND NOT i.indnullsnotdistinct AND i.indnatts = 1 AND i.indnkeyatts = 1
          AND pg_get_indexdef(i.indexrelid, 1, true) = 'engine_source_message_id'
          AND i.indpred IS NULL
    ) THEN
        RAISE EXCEPTION 'sentiment preparation indexes are missing, invalid, or unexpected';
    END IF;
END $$;
