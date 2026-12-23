-- Source-only migration; apply src/api/db/sql/chat_turn_provenance.sql first. Run only after
-- disposable-PostgreSQL compatibility tests.
-- Rollback cannot restore ticket_id NOT NULL while chat entries exist; preserve or
-- deliberately remove those entries before restoring the old schema and code.
BEGIN;

ALTER TABLE aria_engine.chat_sessions
    ADD COLUMN IF NOT EXISTS active_turns JSONB NOT NULL DEFAULT '{}'::jsonb;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'aria_engine.chat_sessions'::regclass
          AND conname = 'ck_chat_sessions_active_turns_object'
    ) THEN
        ALTER TABLE aria_engine.chat_sessions ADD CONSTRAINT ck_chat_sessions_active_turns_object
            CHECK (jsonb_typeof(active_turns) = 'object');
    END IF;
END
$$;

ALTER TABLE aria_data.ticket_queue
    ADD COLUMN IF NOT EXISTS entry_kind VARCHAR(20) NOT NULL DEFAULT 'ticket',
    ADD COLUMN IF NOT EXISTS work_request_id UUID,
    ADD COLUMN IF NOT EXISTS work_payload JSONB,
    ADD COLUMN IF NOT EXISTS work_result JSONB,
    ADD COLUMN IF NOT EXISTS claim_generation UUID,
    ADD COLUMN IF NOT EXISTS reserved_turn_id UUID,
    ADD COLUMN IF NOT EXISTS reservation_adopted_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS claim_context JSONB,
    ADD COLUMN IF NOT EXISTS work_state JSONB NOT NULL DEFAULT '{}'::jsonb;

ALTER TABLE aria_data.ticket_queue ALTER COLUMN ticket_id DROP NOT NULL;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'aria_data.ticket_queue'::regclass
          AND conname = 'ck_ticket_queue_entry_kind'
    ) THEN
        ALTER TABLE aria_data.ticket_queue ADD CONSTRAINT ck_ticket_queue_entry_kind CHECK (
            (entry_kind = 'ticket' AND ticket_id IS NOT NULL AND move_to IS NOT NULL)
            OR (entry_kind = 'chat' AND ticket_id IS NULL AND queued_by_session IS NOT NULL
                AND work_request_id IS NOT NULL AND work_payload IS NOT NULL)
        );
    END IF;
END
$$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'aria_data.ticket_queue'::regclass
          AND conname = 'ck_ticket_queue_chat_claim_context'
    ) THEN
        ALTER TABLE aria_data.ticket_queue ADD CONSTRAINT ck_ticket_queue_chat_claim_context CHECK (
            entry_kind <> 'chat' OR
            ((claim_generation IS NULL AND claim_context IS NULL)
             OR (claim_generation IS NOT NULL AND claim_context IS NOT NULL
                 AND jsonb_typeof(claim_context) = 'object'))
        );
    END IF;
END
$$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'aria_data.ticket_queue'::regclass
          AND conname = 'ck_ticket_queue_chat_reservation'
    ) THEN
        ALTER TABLE aria_data.ticket_queue ADD CONSTRAINT ck_ticket_queue_chat_reservation CHECK (
            entry_kind <> 'chat' OR
            ((claim_generation IS NULL AND reserved_turn_id IS NULL AND reservation_adopted_at IS NULL)
             OR (claim_generation IS NOT NULL AND reserved_turn_id IS NOT NULL))
        );
    END IF;
END
$$;

CREATE UNIQUE INDEX IF NOT EXISTS uq_ticket_queue_chat_request
    ON aria_data.ticket_queue (queued_by_session, work_request_id)
    WHERE entry_kind = 'chat';

COMMIT;
