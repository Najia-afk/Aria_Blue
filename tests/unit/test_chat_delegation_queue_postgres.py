"""Opt-in migration checks against the marked disposable PostgreSQL fixture."""

import threading
import uuid

import pytest

from tests.unit.test_chat_turn_provenance_postgres import ROOT, psycopg, store


@pytest.fixture
def queue_store(store):
    db, connect = store
    db.execute("CREATE SCHEMA aria_data")
    db.execute(
        "CREATE TABLE aria_data.ticket_queue (id UUID PRIMARY KEY, ticket_id UUID NOT NULL, "
        "move_to TEXT, queued_by_session UUID)"
    )
    migration = (ROOT / "scripts/chat_delegation_queue.sql").read_text()
    db.execute(migration)
    db.execute(migration)
    db.execute("CREATE ROLE aria_queue_test_role NOLOGIN")
    db.execute("GRANT USAGE ON SCHEMA aria_data, aria_engine TO aria_queue_test_role")
    db.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA aria_data, aria_engine TO aria_queue_test_role")
    try:
        yield db, connect
    finally:
        db.execute("DROP SCHEMA aria_data CASCADE")
        db.execute("REVOKE ALL ON ALL TABLES IN SCHEMA aria_engine FROM aria_queue_test_role")
        db.execute("REVOKE ALL ON SCHEMA aria_engine FROM aria_queue_test_role")
        db.execute("DROP ROLE aria_queue_test_role")


def _insert_chat(db, parent, request_id):
    db.execute(
        "INSERT INTO aria_data.ticket_queue"
        "(id,ticket_id,entry_kind,queued_by_session,work_request_id,work_payload) "
        "VALUES (%s,NULL,'chat',%s,%s,'{}')",
        (uuid.uuid4(), parent, request_id),
    )


def test_queue_migration_guards_ticket_chat_and_reservation_shapes(queue_store):
    db, connect = queue_store
    with connect() as role:
        role.execute("SET ROLE aria_queue_test_role")
        assert role.execute("SELECT current_user, current_setting('transaction_isolation')").fetchone() == (
            "aria_queue_test_role", "read committed",
        )
        _insert_chat(role, uuid.uuid4(), uuid.uuid4())
        with pytest.raises(psycopg.Error):
            role.execute("INSERT INTO aria_data.ticket_queue(id,ticket_id,entry_kind) VALUES (%s,NULL,'ticket')",
                         (uuid.uuid4(),))
        with pytest.raises(psycopg.Error):
            role.execute(
                "INSERT INTO aria_data.ticket_queue"
                "(id,ticket_id,entry_kind,queued_by_session,work_request_id,work_payload,claim_generation) "
                "VALUES (%s,NULL,'chat',%s,%s,'{}',%s)",
                (uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()),
            )
        role.execute("INSERT INTO aria_data.ticket_queue(id,ticket_id,move_to) VALUES (%s,%s,'review')",
                     (uuid.uuid4(), uuid.uuid4()))
    assert db.execute("SELECT count(*) FROM aria_data.ticket_queue").fetchone()[0] == 2


def test_competing_same_parent_request_cannot_create_duplicate(queue_store):
    db, connect = queue_store
    parent, request_id = uuid.uuid4(), uuid.uuid4()
    first = connect()
    first.autocommit = False
    first.execute("SET ROLE aria_queue_test_role")
    _insert_chat(first, parent, request_id)
    started, finished, outcomes = threading.Event(), threading.Event(), []

    def competing():
        try:
            with connect() as second:
                second.execute("SET ROLE aria_queue_test_role")
                started.set()
                _insert_chat(second, parent, request_id)
        except psycopg.errors.UniqueViolation:
            outcomes.append("duplicate")
        finally:
            finished.set()

    thread = threading.Thread(target=competing)
    thread.start()
    try:
        assert started.wait(5)
        assert not finished.wait(0.2)
        first.commit()
        assert finished.wait(5)
        assert outcomes == ["duplicate"]
    finally:
        first.close()
        thread.join(timeout=5)
    assert db.execute("SELECT count(*) FROM aria_data.ticket_queue").fetchone()[0] == 1
