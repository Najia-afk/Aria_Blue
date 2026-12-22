-- Source-only prerequisite, after chat_delegation_queue.sql and chat_turn_provenance.sql.
-- Do not deploy before disposable PostgreSQL, mixed-version and erasure validation.
-- Existing claims are deliberately not backfilled. Existing erased-session
-- tombstones are not removed by this migration; cleanup requires separate approval.
-- Private erasure triggers are separate and require independent authorization;
-- without them the dashboard schema preflight remains unavailable.
BEGIN;

CREATE TABLE IF NOT EXISTS aria_engine.chat_delegation_bindings (
    entry_id UUID PRIMARY KEY CONSTRAINT fk_chat_delegation_entry REFERENCES aria_data.ticket_queue(id) ON DELETE CASCADE,
    parent_session_id UUID NOT NULL CONSTRAINT fk_chat_delegation_parent REFERENCES aria_engine.chat_sessions(id)
        ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,
    child_session_id UUID NOT NULL CONSTRAINT fk_chat_delegation_child REFERENCES aria_engine.chat_sessions(id)
        ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,
    claim_generation UUID NOT NULL,
    turn_id UUID NOT NULL,
    binding_version INTEGER NOT NULL DEFAULT 1,
    CONSTRAINT ck_chat_delegation_binding_version CHECK (binding_version = 1),
    CONSTRAINT uq_chat_delegation_binding_turn UNIQUE (child_session_id, turn_id)
);

CREATE OR REPLACE FUNCTION aria_engine.protect_delegation_binding()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF pg_trigger_depth() < 2 OR NEW.binding_version <> 1 OR NOT EXISTS (
            SELECT 1 FROM aria_data.ticket_queue q
            WHERE q.id = NEW.entry_id AND q.entry_kind = 'chat' AND q.state = 'claimed'
              AND q.queued_by_session = NEW.parent_session_id AND q.session_id = NEW.child_session_id
              AND q.claim_generation = NEW.claim_generation AND q.reserved_turn_id = NEW.turn_id
              AND q.reservation_adopted_at IS NULL
        ) THEN
            RAISE EXCEPTION 'A delegation binding must come from its claim transition';
        END IF;
        RETURN NEW;
    ELSIF TG_OP = 'UPDATE' THEN
        RAISE EXCEPTION 'A delegation binding is immutable';
    END IF;
    IF pg_trigger_depth() < 2 THEN
        RAISE EXCEPTION 'A delegation binding is removed with its queue or session';
    END IF;
    RETURN OLD;
END
$$;

DROP TRIGGER IF EXISTS validate_delegation_binding ON aria_engine.chat_delegation_bindings;
CREATE TRIGGER validate_delegation_binding BEFORE INSERT ON aria_engine.chat_delegation_bindings
    FOR EACH ROW EXECUTE FUNCTION aria_engine.protect_delegation_binding();
DROP TRIGGER IF EXISTS protect_delegation_binding_update ON aria_engine.chat_delegation_bindings;
CREATE TRIGGER protect_delegation_binding_update BEFORE UPDATE ON aria_engine.chat_delegation_bindings
    FOR EACH ROW EXECUTE FUNCTION aria_engine.protect_delegation_binding();
DROP TRIGGER IF EXISTS protect_delegation_binding_delete ON aria_engine.chat_delegation_bindings;
CREATE TRIGGER protect_delegation_binding_delete BEFORE DELETE ON aria_engine.chat_delegation_bindings
    FOR EACH ROW EXECUTE FUNCTION aria_engine.protect_delegation_binding();

CREATE OR REPLACE FUNCTION aria_engine.bind_delegation_claim()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO aria_engine.chat_delegation_bindings
        (entry_id, parent_session_id, child_session_id, claim_generation, turn_id)
    VALUES (NEW.id, NEW.queued_by_session, NEW.session_id, NEW.claim_generation, NEW.reserved_turn_id);
    RETURN NEW;
END
$$;

DROP TRIGGER IF EXISTS bind_delegation_claim ON aria_data.ticket_queue;
CREATE TRIGGER bind_delegation_claim AFTER UPDATE OF state ON aria_data.ticket_queue
    FOR EACH ROW WHEN (OLD.state = 'queued' AND NEW.state = 'claimed' AND NEW.entry_kind = 'chat')
    EXECUTE FUNCTION aria_engine.bind_delegation_claim();

CREATE OR REPLACE FUNCTION aria_engine.protect_delegation_queue_identity()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM aria_engine.chat_delegation_bindings b WHERE b.entry_id = OLD.id)
       AND ROW(NEW.id, NEW.entry_kind, NEW.queued_by_session, NEW.session_id,
               NEW.claim_generation, NEW.reserved_turn_id)
           IS DISTINCT FROM
           ROW(OLD.id, OLD.entry_kind, OLD.queued_by_session, OLD.session_id,
               OLD.claim_generation, OLD.reserved_turn_id) THEN
        RAISE EXCEPTION 'A claimed delegation identity is immutable';
    END IF;
    RETURN NEW;
END
$$;

DROP TRIGGER IF EXISTS protect_delegation_queue_identity ON aria_data.ticket_queue;
CREATE TRIGGER protect_delegation_queue_identity BEFORE UPDATE ON aria_data.ticket_queue
    FOR EACH ROW EXECUTE FUNCTION aria_engine.protect_delegation_queue_identity();

COMMIT;
