-- What makes a chat turn durable: its input, its one final answer and that neither changes.
-- ensure_schema (src/api/db/session.py) runs it once where the triggers are missing.
BEGIN;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'aria_engine.chat_messages'::regclass
          AND conname = 'uq_ecm_session_id'
    ) THEN
        ALTER TABLE aria_engine.chat_messages
            ADD CONSTRAINT uq_ecm_session_id UNIQUE (session_id, id);
    END IF;
END
$$;

CREATE TABLE IF NOT EXISTS aria_engine.chat_turn_origins (
    session_id UUID NOT NULL REFERENCES aria_engine.chat_sessions(id) ON DELETE CASCADE,
    turn_id UUID NOT NULL,
    user_message_id UUID NOT NULL,
    agent_id VARCHAR(100) NOT NULL,
    request_class VARCHAR(30) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (session_id, turn_id),
    CONSTRAINT ck_chat_turn_origins_request_class
        CHECK (request_class IN ('agent', 'operator_chat', 'operator_jobs')),
    CONSTRAINT uq_chat_turn_origin_user_message UNIQUE (user_message_id),
    CONSTRAINT fk_chat_turn_origin_user_message FOREIGN KEY (session_id, user_message_id)
        REFERENCES aria_engine.chat_messages (session_id, id) ON DELETE CASCADE
);

-- Existing origins cannot be assigned an input by inference. This deliberately
-- fails if an earlier experimental schema contains any unbound origins.
ALTER TABLE aria_engine.chat_turn_origins ADD COLUMN IF NOT EXISTS user_message_id UUID;
ALTER TABLE aria_engine.chat_turn_origins ALTER COLUMN user_message_id SET NOT NULL;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'aria_engine.chat_turn_origins'::regclass
                   AND conname = 'uq_chat_turn_origin_user_message') THEN
        ALTER TABLE aria_engine.chat_turn_origins
            ADD CONSTRAINT uq_chat_turn_origin_user_message UNIQUE (user_message_id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'aria_engine.chat_turn_origins'::regclass
                   AND conname = 'fk_chat_turn_origin_user_message') THEN
        ALTER TABLE aria_engine.chat_turn_origins ADD CONSTRAINT fk_chat_turn_origin_user_message
            FOREIGN KEY (session_id, user_message_id)
            REFERENCES aria_engine.chat_messages (session_id, id) ON DELETE CASCADE;
    END IF;
END
$$;

CREATE TABLE IF NOT EXISTS aria_engine.chat_turn_completions (
    session_id UUID NOT NULL,
    turn_id UUID NOT NULL,
    assistant_message_id UUID NOT NULL,
    completed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (session_id, turn_id),
    CONSTRAINT uq_chat_turn_completion_message UNIQUE (assistant_message_id),
    CONSTRAINT fk_chat_turn_completion_origin FOREIGN KEY (session_id, turn_id)
        REFERENCES aria_engine.chat_turn_origins (session_id, turn_id) ON DELETE CASCADE,
    CONSTRAINT fk_chat_turn_completion_message FOREIGN KEY (session_id, assistant_message_id)
        REFERENCES aria_engine.chat_messages (session_id, id) ON DELETE CASCADE
);

CREATE OR REPLACE FUNCTION aria_engine.protect_chat_turn_identity()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'A committed turn identity is immutable';
END
$$;

DROP TRIGGER IF EXISTS protect_chat_turn_origin ON aria_engine.chat_turn_origins;
CREATE TRIGGER protect_chat_turn_origin BEFORE UPDATE ON aria_engine.chat_turn_origins
    FOR EACH ROW EXECUTE FUNCTION aria_engine.protect_chat_turn_identity();

DROP TRIGGER IF EXISTS protect_chat_turn_completion ON aria_engine.chat_turn_completions;
CREATE TRIGGER protect_chat_turn_completion BEFORE UPDATE ON aria_engine.chat_turn_completions
    FOR EACH ROW EXECUTE FUNCTION aria_engine.protect_chat_turn_identity();

CREATE OR REPLACE FUNCTION aria_engine.validate_chat_turn_origin()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    input_role VARCHAR(20);
BEGIN
    -- Create a new row version so an older repeatable-read snapshot cannot
    -- update the input without a serialization failure after origin commit.
    UPDATE aria_engine.chat_messages SET role = role
    WHERE session_id = NEW.session_id AND id = NEW.user_message_id
    RETURNING role INTO input_role;
    IF input_role IS DISTINCT FROM 'user' THEN
        RAISE EXCEPTION 'The turn input must reference a user message in its session';
    END IF;
    RETURN NEW;
END
$$;

DROP TRIGGER IF EXISTS validate_chat_turn_origin ON aria_engine.chat_turn_origins;
CREATE TRIGGER validate_chat_turn_origin BEFORE INSERT ON aria_engine.chat_turn_origins
    FOR EACH ROW EXECUTE FUNCTION aria_engine.validate_chat_turn_origin();

CREATE OR REPLACE FUNCTION aria_engine.validate_chat_turn_completion()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    answer_role VARCHAR(20);
BEGIN
    UPDATE aria_engine.chat_messages SET role = role
    WHERE session_id = NEW.session_id AND id = NEW.assistant_message_id
    RETURNING role INTO answer_role;
    IF answer_role IS DISTINCT FROM 'assistant' THEN
        RAISE EXCEPTION 'The completed turn must reference an assistant message in its session';
    END IF;
    RETURN NEW;
END
$$;

DROP TRIGGER IF EXISTS validate_chat_turn_completion ON aria_engine.chat_turn_completions;
CREATE TRIGGER validate_chat_turn_completion BEFORE INSERT ON aria_engine.chat_turn_completions
    FOR EACH ROW EXECUTE FUNCTION aria_engine.validate_chat_turn_completion();

CREATE OR REPLACE FUNCTION aria_engine.protect_completed_chat_message()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF ROW(OLD.id, OLD.session_id, OLD.role, OLD.content, OLD.tool_calls, OLD.tool_results, OLD.metadata,
           OLD.participant_kind, OLD.actor_principal_id, OLD.client_message_id, OLD.created_at)
       IS DISTINCT FROM
       ROW(NEW.id, NEW.session_id, NEW.role, NEW.content, NEW.tool_calls, NEW.tool_results, NEW.metadata,
           NEW.participant_kind, NEW.actor_principal_id, NEW.client_message_id, NEW.created_at)
       AND (EXISTS (
                SELECT 1 FROM aria_engine.chat_turn_completions
                WHERE session_id = OLD.session_id AND assistant_message_id = OLD.id
            ) OR EXISTS (
                SELECT 1 FROM aria_engine.chat_turn_origins
                WHERE session_id = OLD.session_id AND user_message_id = OLD.id
            )) THEN
        RAISE EXCEPTION 'A committed turn message is immutable';
    END IF;
    RETURN NEW;
END
$$;

DROP TRIGGER IF EXISTS protect_completed_chat_message ON aria_engine.chat_messages;
CREATE TRIGGER protect_completed_chat_message BEFORE UPDATE ON aria_engine.chat_messages
    FOR EACH ROW EXECUTE FUNCTION aria_engine.protect_completed_chat_message();

COMMIT;
