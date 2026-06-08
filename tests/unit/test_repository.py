"""Repository backends — in-memory + JSON-file round-trips, and the Postgres seam."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from embedded_advisor_engine.repository.jsonfile import (
    InMemoryRepository,
    JsonFileRepository,
)


def _hint(content_key="ck", persona="p"):
    return SimpleNamespace(content_key=content_key, persona=persona, payload={})


# ── In-memory backend ────────────────────────────────────────────────────────


def test_in_memory_records_and_counts_shows():
    repo = InMemoryRepository(current_session_id="s1")
    assert repo.count_shows("t1", "ck") == 0
    repo.record_hint_shown("t1", _hint())
    repo.record_hint_shown("t1", _hint())
    assert repo.count_shows("t1", "ck") == 2


def test_in_memory_session_counts_isolated_by_session():
    repo = InMemoryRepository(current_session_id="s1")
    repo.record_hint_shown("t1", _hint())
    assert repo.count_session_shows("t1", "p") == 1
    assert repo.count_session_shows_all("t1") == 1
    # A repo on a different session sees the persisted dict's rows as not-this-session.
    other = InMemoryRepository(current_session_id="s2")
    other._state = repo._state  # share the underlying state dict
    assert other.count_session_shows("t1", "p") == 0


def test_in_memory_permanent_dismissal_round_trips():
    repo = InMemoryRepository(current_session_id="s1")
    repo.record_hint_shown("t1", _hint())
    assert not repo.is_dismissed_permanently("t1", "ck")
    repo.record_dismissal("t1", "ck", permanent=True)
    assert repo.is_dismissed_permanently("t1", "ck")


def test_in_memory_dismissal_without_prior_show_synthesizes_entry():
    repo = InMemoryRepository(current_session_id="s1")
    repo.record_dismissal("t1", "never_shown", permanent=True)
    assert repo.is_dismissed_permanently("t1", "never_shown")


def test_in_memory_mastery_counter_increments():
    repo = InMemoryRepository()
    assert repo.count_mastery_signals("t1", "sig") == 0
    repo.increment_mastery_signal("t1", "sig")
    repo.increment_mastery_signal("t1", "sig")
    assert repo.count_mastery_signals("t1", "sig") == 2


def test_in_memory_axis_state_defaults_and_update():
    repo = InMemoryRepository()
    state = repo.get_axis_state("t1")
    assert state["stage"] == "New"
    repo.update_axis_state("t1", "stage", "Active")
    assert repo.get_axis_state("t1")["stage"] == "Active"


def test_in_memory_snapshot_and_threshold_round_trip():
    repo = InMemoryRepository()
    assert repo.get_latest_snapshot("t1") is None
    repo.store_snapshot("t1", {"maturity": "Mature", "signals_passing": 4})
    assert repo.get_latest_snapshot("t1")["maturity"] == "Mature"

    assert repo.get_threshold("t1", "m") is None
    repo.set_threshold("t1", "m", 0.1, 0.9, 0.5)
    th = repo.get_threshold("t1", "m")
    assert th["low_threshold"] == 0.1 and th["target_value"] == 0.5


def test_in_memory_pending_events_claim_drains():
    repo = InMemoryRepository()
    repo.enqueue_pending_event("t1", {"kind": "a"})
    repo.enqueue_pending_event("t1", {"kind": "b"})
    claimed = repo.claim_pending_events("t1", limit=1)
    assert [e["kind"] for e in claimed] == ["a"]
    # Remaining one still queued; claiming again drains it.
    assert [e["kind"] for e in repo.claim_pending_events("t1", limit=10)] == ["b"]
    assert repo.claim_pending_events("t1") == []


# ── JSON-file backend: durability across a reload ────────────────────────────


def test_jsonfile_round_trips_suppression_state(tmp_path):
    path = tmp_path / "advisor_state.json"

    repo = JsonFileRepository(state_path=path, current_session_id="s1")
    repo.record_hint_shown("t1", _hint(content_key="welcome"))
    repo.record_dismissal("t1", "welcome", permanent=True)
    repo.increment_mastery_signal("t1", "topic_x")
    repo.update_axis_state("t1", "stage", "Active")

    # A brand-new repo pointed at the same file must see all the state.
    reloaded = JsonFileRepository(state_path=path, current_session_id="s1")
    assert reloaded.count_shows("t1", "welcome") == 1
    assert reloaded.is_dismissed_permanently("t1", "welcome") is True
    assert reloaded.count_mastery_signals("t1", "topic_x") == 1
    assert reloaded.get_axis_state("t1")["stage"] == "Active"
    assert reloaded.last_shown_at("t1", "welcome") is not None


def test_jsonfile_creates_file_on_init(tmp_path):
    path = tmp_path / "nested" / "advisor_state.json"
    JsonFileRepository(state_path=path)
    assert path.exists()


def test_jsonfile_tolerates_corrupt_file(tmp_path):
    path = tmp_path / "advisor_state.json"
    path.write_text("{ this is not valid json", encoding="utf-8")
    repo = JsonFileRepository(state_path=path)  # must not raise
    # It reset to empty + persisted; counts read as zero.
    assert repo.count_shows("t1", "ck") == 0


# ── Postgres seam: same surface, against a fake DB-API connection ────────────


class _FakeCursor:
    """A canned-result DB-API cursor capturing the last (sql, params)."""

    def __init__(self, conn):
        self._conn = conn

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self._conn.executed.append((sql, params))

    def fetchone(self):
        return self._conn.next_row

    def fetchall(self):
        return self._conn.next_rows

    @property
    def description(self):
        return self._conn.description


class _FakeConn:
    def __init__(self):
        self.executed = []
        self.next_row = None
        self.next_rows = []
        self.description = None

    def cursor(self):
        return _FakeCursor(self)


class _FakeDB:
    """Exposes the ``connection()`` context-manager seam the repo expects."""

    def __init__(self):
        self.conn = _FakeConn()

    def connection(self):
        db = self

        class _Ctx:
            def __enter__(self_inner):
                return db.conn

            def __exit__(self_inner, *exc):
                return False

        return _Ctx()


def test_postgres_repository_constructs_and_queries_through_seam():
    # PostgresRepository imports with no DB driver — only its construction needs
    # a connection-providing object, which we fake here (stdlib only).
    from embedded_advisor_engine.repository.postgres import PostgresRepository

    db = _FakeDB()
    repo = PostgresRepository(db, current_session_id="s1")

    db.conn.next_row = (4,)
    assert repo.count_shows("t1", "ck") == 4
    # The query was parameterised (no value interpolation into the SQL string).
    sql, params = db.conn.executed[-1]
    assert "%s" in sql
    assert params == ("t1", "ck")


def test_postgres_axis_whitelist_blocks_unknown_column():
    from embedded_advisor_engine.repository.postgres import PostgresRepository

    repo = PostgresRepository(_FakeDB())
    with pytest.raises(ValueError):
        repo.update_axis_state("t1", "drop_table; --", "x")
