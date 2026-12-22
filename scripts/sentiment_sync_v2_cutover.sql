-- SOURCE-ONLY CUTOVER, NOT AN APPROVED OR EXECUTED PRODUCTION MIGRATION.
-- Run only after the additive preparation script, with the legacy sentiment
-- worker drained. The application message table is locked while the trigger
-- and uniqueness transition commit together.
\set ON_ERROR_STOP on
\if :{?cutover}
\else
\echo 'Refusing cutover without explicit -v cutover=1.'
SELECT 1 / 0;
\endif
\if :cutover
\else
\echo 'Refusing cutover without explicit -v cutover=1.'
SELECT 1 / 0;
\endif
\if :{?legacy_scorer_drained}
\else
\echo 'Refusing cutover without explicit -v legacy_scorer_drained=1.'
SELECT 1 / 0;
\endif
\if :legacy_scorer_drained
\else
\echo 'Refusing cutover without explicit -v legacy_scorer_drained=1.'
SELECT 1 / 0;
\endif

BEGIN;
SET LOCAL lock_timeout = '3s';
SET LOCAL statement_timeout = '2min';

-- Wait for message writes already in flight, then block new ones until both
-- the trigger and uniqueness change are committed.
LOCK TABLE aria_engine.chat_messages IN SHARE ROW EXCLUSIVE MODE;
LOCK TABLE aria_data.session_messages IN ACCESS EXCLUSIVE MODE;

DO $$
DECLARE
    legacy_constraint oid;
    queue_oid regclass := to_regclass('aria_engine.sentiment_sync_queue');
    function_oid oid := to_regprocedure('aria_engine.enqueue_sentiment_message()');
BEGIN
    IF to_regclass('aria_data.session_messages') IS NULL
       OR to_regclass('aria_engine.chat_messages') IS NULL
       OR queue_oid IS NULL THEN
        RAISE EXCEPTION 'sentiment v2 preparation is incomplete';
    END IF;

    IF obj_description(queue_oid, 'pg_class') IS DISTINCT FROM 'aria sentiment sync v2:1' THEN
        RAISE EXCEPTION 'sentiment queue ownership or trigger-writer privilege is invalid';
    END IF;
    IF function_oid IS NULL THEN
        IF NOT has_table_privilege(current_user, queue_oid, 'INSERT') THEN
            RAISE EXCEPTION 'cutover role cannot write to the sentiment queue';
        END IF;
    ELSIF NOT has_table_privilege(
        (SELECT proowner FROM pg_proc WHERE oid = function_oid), queue_oid, 'INSERT'
    ) THEN
        RAISE EXCEPTION 'existing enqueue function owner cannot write to the sentiment queue';
    END IF;

    IF (SELECT count(*) FROM pg_attribute
        WHERE attrelid = queue_oid AND attnum > 0 AND NOT attisdropped) <> 3
       OR NOT EXISTS (
           SELECT 1 FROM pg_attribute
           WHERE attrelid = queue_oid AND attname = 'message_id'
             AND atttypid = 'uuid'::regtype AND attnotnull
       )
       OR NOT EXISTS (
           SELECT 1 FROM pg_attribute
           WHERE attrelid = queue_oid AND attname = 'session_id'
             AND atttypid = 'uuid'::regtype AND attnotnull
       )
       OR NOT EXISTS (
           SELECT 1 FROM pg_attribute
           WHERE attrelid = queue_oid AND attname = 'queued_at'
             AND atttypid = 'timestamptz'::regtype AND attnotnull AND atthasdef
       )
       OR NOT EXISTS (
           SELECT 1 FROM pg_constraint
           WHERE conrelid = queue_oid AND contype = 'p'
             AND pg_get_constraintdef(oid) = 'PRIMARY KEY (message_id)'
       ) THEN
        RAISE EXCEPTION 'sentiment queue has an unexpected definition';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_attribute
        WHERE attrelid = 'aria_data.session_messages'::regclass
          AND attname = 'engine_source_message_id'
          AND atttypid = 'uuid'::regtype
          AND NOT attisdropped AND NOT attnotnull AND NOT atthasdef
    ) THEN
        RAISE EXCEPTION 'sentiment source identity column is missing or incompatible';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_index i
        WHERE i.indexrelid = to_regclass('aria_engine.idx_sentiment_sync_queue_order')
          AND i.indrelid = queue_oid
          AND i.indisvalid AND i.indisready AND i.indisunique = false
          AND i.indnatts = 2 AND i.indnkeyatts = 2
          AND pg_get_indexdef(i.indexrelid, 1, true) = 'queued_at'
          AND pg_get_indexdef(i.indexrelid, 2, true) = 'message_id'
          AND i.indpred IS NULL
    ) OR NOT EXISTS (
        SELECT 1 FROM pg_index i
        WHERE i.indexrelid = to_regclass('aria_data.uq_session_message_legacy_hash')
          AND i.indrelid = 'aria_data.session_messages'::regclass
          AND i.indisunique AND i.indisvalid AND i.indisready AND NOT i.indisprimary
          AND NOT i.indnullsnotdistinct
          AND i.indnatts = 3 AND i.indnkeyatts = 3
          AND pg_get_indexdef(i.indexrelid, 1, true) = 'external_session_id'
          AND pg_get_indexdef(i.indexrelid, 2, true) = 'role'
          AND pg_get_indexdef(i.indexrelid, 3, true) = 'content_hash'
          AND pg_get_expr(i.indpred, i.indrelid) = '(engine_source_message_id IS NULL)'
    ) OR NOT EXISTS (
        SELECT 1 FROM pg_index i
        WHERE i.indexrelid = to_regclass('aria_data.uq_session_message_engine_source')
          AND i.indrelid = 'aria_data.session_messages'::regclass
          AND i.indisunique AND i.indisvalid AND i.indisready AND NOT i.indisprimary
          AND NOT i.indnullsnotdistinct
          AND i.indnatts = 1 AND i.indnkeyatts = 1
          AND pg_get_indexdef(i.indexrelid, 1, true) = 'engine_source_message_id'
          AND i.indpred IS NULL
    ) THEN
        RAISE EXCEPTION 'sentiment v2 replacement indexes are missing or incompatible';
    END IF;

    SELECT oid INTO legacy_constraint
    FROM pg_constraint
    WHERE conrelid = 'aria_data.session_messages'::regclass
      AND conname = 'uq_session_message_ext_role_hash';
    IF legacy_constraint IS NOT NULL AND (
        (SELECT contype FROM pg_constraint WHERE oid = legacy_constraint) <> 'u'
        OR (SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE oid = legacy_constraint)
            <> 'UNIQUE (external_session_id, role, content_hash)'
    ) THEN
        RAISE EXCEPTION 'legacy sentiment constraint exists with an unexpected definition';
    END IF;

    IF EXISTS (
        SELECT 1 FROM pg_index i
        WHERE i.indrelid = 'aria_data.session_messages'::regclass
          AND i.indisunique AND NOT i.indisprimary
          AND i.indexrelid <> to_regclass('aria_data.uq_session_message_legacy_hash')
          AND i.indexrelid <> to_regclass('aria_data.uq_session_message_engine_source')
          AND (
              legacy_constraint IS NULL
              OR i.indexrelid <> (SELECT conindid FROM pg_constraint WHERE oid = legacy_constraint)
          )
    ) THEN
        RAISE EXCEPTION 'unexpected unique session_messages index prevents v2 cutover';
    END IF;

    IF function_oid IS NOT NULL AND (
        obj_description(function_oid, 'pg_proc') IS DISTINCT FROM 'aria sentiment sync v2:1'
        OR NOT (SELECT prosecdef FROM pg_proc WHERE oid = function_oid)
        OR (SELECT prorettype FROM pg_proc WHERE oid = function_oid) <> 'trigger'::regtype
        OR (SELECT prosrc FROM pg_proc WHERE oid = function_oid)
            !~* 'insert\s+into\s+aria_engine\.sentiment_sync_queue'
    ) THEN
        RAISE EXCEPTION 'sentiment enqueue function exists with unexpected ownership or behavior';
    END IF;

    IF EXISTS (
        SELECT 1 FROM pg_trigger t
        WHERE t.tgrelid = 'aria_engine.chat_messages'::regclass
          AND t.tgname = 'enqueue_sentiment_message'
          AND (
              t.tgisinternal OR t.tgtype <> 5 OR t.tgenabled NOT IN ('O', 'A')
              OR function_oid IS NULL OR t.tgfoid <> function_oid
          )
    ) THEN
        RAISE EXCEPTION 'sentiment enqueue trigger exists with unexpected definition';
    END IF;
END $$;

CREATE OR REPLACE FUNCTION aria_engine.enqueue_sentiment_message()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, aria_engine
AS $function$
BEGIN
    INSERT INTO aria_engine.sentiment_sync_queue (message_id, session_id)
    VALUES (NEW.id, NEW.session_id)
    ON CONFLICT (message_id) DO NOTHING;
    RETURN NEW;
END;
$function$;

COMMENT ON FUNCTION aria_engine.enqueue_sentiment_message()
    IS 'aria sentiment sync v2:1';
REVOKE ALL ON FUNCTION aria_engine.enqueue_sentiment_message() FROM PUBLIC;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_trigger
        WHERE tgrelid = 'aria_engine.chat_messages'::regclass
          AND tgname = 'enqueue_sentiment_message'
    ) THEN
        EXECUTE 'CREATE TRIGGER enqueue_sentiment_message
            AFTER INSERT ON aria_engine.chat_messages
            FOR EACH ROW
            EXECUTE FUNCTION aria_engine.enqueue_sentiment_message()';
    END IF;
END $$;

-- Existing records are preserved. Queue backfill is deliberately separate so
-- an operator can measure and authorize the resulting scoring workload.
ALTER TABLE aria_data.session_messages
    DROP CONSTRAINT IF EXISTS uq_session_message_ext_role_hash;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'aria_data.session_messages'::regclass
          AND conname = 'uq_session_message_ext_role_hash'
    ) OR NOT EXISTS (
        SELECT 1 FROM pg_trigger
        WHERE tgrelid = 'aria_engine.chat_messages'::regclass
          AND tgname = 'enqueue_sentiment_message'
          AND NOT tgisinternal AND tgtype = 5 AND tgenabled IN ('O', 'A')
          AND tgfoid = to_regprocedure('aria_engine.enqueue_sentiment_message()')
    ) OR EXISTS (
        SELECT 1 FROM pg_index i
        WHERE i.indrelid = 'aria_data.session_messages'::regclass
          AND i.indisunique AND NOT i.indisprimary
          AND i.indexrelid <> to_regclass('aria_data.uq_session_message_legacy_hash')
          AND i.indexrelid <> to_regclass('aria_data.uq_session_message_engine_source')
    ) THEN
        RAISE EXCEPTION 'sentiment v2 cutover verification failed';
    END IF;
END $$;

COMMIT;
