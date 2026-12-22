"""Opt-in tests against an explicitly marked, local disposable PostgreSQL database."""

import os
import threading
import uuid
from pathlib import Path

import pytest

psycopg = pytest.importorskip("psycopg")
ROOT = Path(__file__).resolve().parents[2]
SOCKET = os.environ.get("ARIA_PROVENANCE_TEST_SOCKET", "")


@pytest.fixture
def store():
    if not SOCKET:
        pytest.skip("disposable PostgreSQL socket not configured")
    if not Path(SOCKET).resolve().is_relative_to(ROOT):
        pytest.fail("the test socket must be inside this checkout")

    def connect():
        return psycopg.connect(host=SOCKET, port=56479, dbname="aria_provenance_fixture", autocommit=True)

    with connect() as db:
        assert db.execute("SHOW listen_addresses").fetchone()[0] == ""
        marker = db.execute(
            "SELECT shobj_description(oid, 'pg_database') FROM pg_database WHERE datname=current_database()"
        ).fetchone()[0]
        assert marker == "aria-disposable-provenance-test"
        db.execute("DROP SCHEMA IF EXISTS aria_engine CASCADE")
        db.execute("CREATE SCHEMA aria_engine")
        db.execute("CREATE TABLE aria_engine.chat_sessions (id UUID PRIMARY KEY, privacy_mode TEXT NOT NULL DEFAULT 'normal')")
        db.execute(
            "CREATE TABLE aria_engine.chat_messages (id UUID PRIMARY KEY, session_id UUID NOT NULL "
            "REFERENCES aria_engine.chat_sessions(id) ON DELETE CASCADE, role VARCHAR(20) NOT NULL, "
            "content TEXT NOT NULL, tool_calls JSONB, tool_results JSONB, metadata JSONB, "
            "participant_kind VARCHAR(30), actor_principal_id UUID, client_message_id VARCHAR(128), "
            "created_at TIMESTAMPTZ NOT NULL DEFAULT NOW())"
        )
        migration = (ROOT / "src/api/db/sql/chat_turn_provenance.sql").read_text()
        db.execute(migration)
        db.execute(migration)
        yield db, connect
        db.execute("DROP SCHEMA aria_engine CASCADE")


def _insert_turn(db, role="assistant"):
    session, turn, message, user_message = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    db.execute("INSERT INTO aria_engine.chat_sessions(id) VALUES (%s)", (session,))
    db.execute(
        "INSERT INTO aria_engine.chat_messages(id,session_id,role,content,tool_calls,tool_results,metadata) "
        "VALUES (%s,%s,'user','question',NULL,NULL,'{}')",
        (user_message, session),
    )
    db.execute(
        "INSERT INTO aria_engine.chat_turn_origins(session_id,turn_id,user_message_id,agent_id,request_class) "
        "VALUES (%s,%s,%s,'aria','agent')", (session, turn, user_message),
    )
    db.execute(
        "INSERT INTO aria_engine.chat_messages(id,session_id,role,content,tool_calls,tool_results,metadata) "
        "VALUES (%s,%s,%s,'answer',NULL,NULL,'{}')",
        (message, session, role),
    )
    return session, turn, message


def test_origin_requires_unique_same_session_user_and_protects_input(store):
    db, _ = store
    session, turn, answer = _insert_turn(db)
    other, other_turn, _ = _insert_turn(db)
    user_message = db.execute(
        "SELECT user_message_id FROM aria_engine.chat_turn_origins WHERE session_id=%s AND turn_id=%s",
        (session, turn),
    ).fetchone()[0]
    other_user = db.execute(
        "SELECT user_message_id FROM aria_engine.chat_turn_origins WHERE session_id=%s AND turn_id=%s",
        (other, other_turn),
    ).fetchone()[0]
    insert = ("INSERT INTO aria_engine.chat_turn_origins"
              "(session_id,turn_id,user_message_id,agent_id,request_class) VALUES (%s,%s,%s,'aria','agent')")
    for candidate in (answer, other_user, user_message):
        with pytest.raises(psycopg.Error):
            db.execute(insert, (session, uuid.uuid4(), candidate))
    with pytest.raises(psycopg.Error):
        db.execute("UPDATE aria_engine.chat_messages SET content='changed' WHERE id=%s", (user_message,))
    for column, value in [("participant_kind", "external_actor"), ("client_message_id", "new-id")]:
        with pytest.raises(psycopg.Error):
            db.execute(f"UPDATE aria_engine.chat_messages SET {column}=%s WHERE id=%s", (value, user_message))
    _complete(db, (session, turn, answer))
    db.execute("DELETE FROM aria_engine.chat_messages WHERE id=%s", (user_message,))
    assert db.execute("SELECT count(*) FROM aria_engine.chat_turn_origins WHERE session_id=%s", (session,)).fetchone()[0] == 0
    assert db.execute("SELECT count(*) FROM aria_engine.chat_turn_completions WHERE session_id=%s", (session,)).fetchone()[0] == 0
    assert db.execute("SELECT count(*) FROM aria_engine.chat_turn_origins WHERE session_id=%s", (other,)).fetchone()[0] == 1


def test_legacy_unbound_origins_prevent_automatic_migration(store):
    db, _ = store
    session = uuid.uuid4()
    db.execute("INSERT INTO aria_engine.chat_sessions(id) VALUES (%s)", (session,))
    db.execute("DROP TABLE aria_engine.chat_turn_completions")
    db.execute("DROP TABLE aria_engine.chat_turn_origins CASCADE")
    db.execute(
        "CREATE TABLE aria_engine.chat_turn_origins (session_id UUID NOT NULL, turn_id UUID NOT NULL, "
        "agent_id VARCHAR(100) NOT NULL, request_class VARCHAR(30) NOT NULL, PRIMARY KEY(session_id,turn_id))"
    )
    db.execute("INSERT INTO aria_engine.chat_turn_origins VALUES (%s,%s,'aria','agent')", (session, uuid.uuid4()))
    with pytest.raises(psycopg.Error):
        db.execute((ROOT / "src/api/db/sql/chat_turn_provenance.sql").read_text())
    db.execute("ROLLBACK")
    assert db.execute("SELECT count(*) FROM aria_engine.chat_turn_origins").fetchone()[0] == 1
    assert db.execute(
        "SELECT count(*) FROM information_schema.columns WHERE table_schema='aria_engine' "
        "AND table_name='chat_turn_origins' AND column_name='user_message_id'"
    ).fetchone()[0] == 0


@pytest.mark.parametrize("kind", ["origin", "completion"])
def test_stale_repeatable_read_cannot_rewrite_committed_turn_message(store, kind):
    db, connect = store
    if kind == "origin":
        session, turn, message = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        db.execute("INSERT INTO aria_engine.chat_sessions(id) VALUES (%s)", (session,))
        db.execute(
            "INSERT INTO aria_engine.chat_messages(id,session_id,role,content) VALUES (%s,%s,'user','question')",
            (message, session),
        )
    else:
        session, turn, message = _insert_turn(db)

    with connect() as stale:
        stale.autocommit = False
        stale.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        stale.execute("SELECT content FROM aria_engine.chat_messages WHERE id=%s", (message,)).fetchone()
        if kind == "origin":
            db.execute(
                "INSERT INTO aria_engine.chat_turn_origins"
                "(session_id,turn_id,user_message_id,agent_id,request_class) VALUES (%s,%s,%s,'aria','agent')",
                (session, turn, message),
            )
        else:
            _complete(db, (session, turn, message))
        with pytest.raises(psycopg.errors.SerializationFailure):
            stale.execute("UPDATE aria_engine.chat_messages SET content='stale' WHERE id=%s", (message,))
        stale.rollback()


def _complete(db, turn):
    db.execute(
        "INSERT INTO aria_engine.chat_turn_completions(session_id,turn_id,assistant_message_id) "
        "VALUES (%s,%s,%s)", turn,
    )


def test_completion_requires_same_session_assistant_and_preserves_privacy(store):
    db, _ = store
    session, turn, message = _insert_turn(db)
    other, other_turn, user_message = _insert_turn(db, "user")
    with pytest.raises(psycopg.Error):
        _complete(db, (other, other_turn, message))
    with pytest.raises(psycopg.Error):
        _complete(db, (other, other_turn, user_message))
    _complete(db, (session, turn, message))
    for sql, params in [
        ("UPDATE aria_engine.chat_messages SET content='changed' WHERE id=%s", (message,)),
        ("UPDATE aria_engine.chat_messages SET metadata='{\"changed\":true}' WHERE id=%s", (message,)),
        ("UPDATE aria_engine.chat_turn_origins SET agent_id='other' WHERE session_id=%s", (session,)),
        ("UPDATE aria_engine.chat_turn_completions SET completed_at=now() WHERE session_id=%s", (session,)),
    ]:
        with pytest.raises(psycopg.Error):
            db.execute(sql, params)
    db.execute("DELETE FROM aria_engine.chat_sessions WHERE id=%s", (session,))
    assert db.execute("SELECT count(*) FROM aria_engine.chat_turn_origins WHERE session_id=%s", (session,)).fetchone()[0] == 0
    assert db.execute("SELECT count(*) FROM aria_engine.chat_turn_completions WHERE session_id=%s", (session,)).fetchone()[0] == 0


def test_rolled_back_completion_leaves_no_committed_relation(store):
    db, connect = store
    turn = _insert_turn(db)
    with connect() as writer:
        writer.autocommit = False
        _complete(writer, turn)
        writer.rollback()
    assert db.execute("SELECT count(*) FROM aria_engine.chat_turn_completions").fetchone()[0] == 0
    db.execute("UPDATE aria_engine.chat_messages SET content='allowed' WHERE id=%s", (turn[2],))


def test_competing_completion_cannot_replace_the_committed_answer(store):
    db, _ = store
    session, turn, message = _insert_turn(db)
    other_message = uuid.uuid4()
    db.execute(
        "INSERT INTO aria_engine.chat_messages(id,session_id,role,content,tool_calls,tool_results,metadata) "
        "VALUES (%s,%s,'assistant','other',NULL,NULL,'{}')",
        (other_message, session),
    )
    _complete(db, (session, turn, message))
    with pytest.raises(psycopg.Error):
        _complete(db, (session, turn, other_message))
    assert db.execute(
        "SELECT assistant_message_id FROM aria_engine.chat_turn_completions WHERE session_id=%s AND turn_id=%s",
        (session, turn),
    ).fetchone()[0] == message


def test_concurrent_update_waits_and_cannot_change_committed_answer(store):
    db, connect = store
    turn = _insert_turn(db)
    first = connect()
    first.autocommit = False
    _complete(first, turn)
    started, finished, results = threading.Event(), threading.Event(), []

    def update():
        try:
            with connect() as other:
                started.set()
                other.execute("UPDATE aria_engine.chat_messages SET content='raced' WHERE id=%s", (turn[2],))
        except psycopg.Error:
            results.append("refused")
        else:
            results.append("accepted")
        finally:
            finished.set()

    thread = threading.Thread(target=update)
    thread.start()
    try:
        assert started.wait(5)
        assert not finished.wait(0.2)
        first.commit()
        assert finished.wait(5)
        assert results == ["refused"]
    finally:
        first.close()
        thread.join(timeout=5)
    assert db.execute("SELECT content FROM aria_engine.chat_messages WHERE id=%s", (turn[2],)).fetchone()[0] == "answer"
