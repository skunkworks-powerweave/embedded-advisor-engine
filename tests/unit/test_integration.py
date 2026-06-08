"""End-to-end: suppression layers fire through the real engine + in-memory repo."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import List

from embedded_advisor_engine import (
    AdvisorEngine,
    AdvisorPersona,
    HintCandidate,
    InMemoryRepository,
    SessionEvent,
    build_engine,
    emit_event_global,
    get_engine,
    set_engine,
)
from embedded_advisor_engine.adapters.base import AdvisorAdapter


class _Collect(AdvisorAdapter):
    def __init__(self):
        self.delivered: List[HintCandidate] = []

    def deliver(self, hint, tenant_id):
        self.delivered.append(hint)


class _OneHintPersona(AdvisorPersona):
    """Emits a single configurable hint on session_start."""

    voice = "coworker"
    priority = 1

    def __init__(self, **hint_kw):
        self._hint_kw = hint_kw
        super().__init__()

    @property
    def subscriptions(self):
        return [("session", "session_start")]

    def evaluate(self, event, axis_state, repository):
        kw = dict(
            content_key="ck", persona="solo", voice=self.voice, body="b",
            max_shows=1, session_volume_cap=2,
        )
        kw.update(self._hint_kw)
        return [HintCandidate(**kw)]


def _session(tenant="t1"):
    return SessionEvent(tenant_id=tenant, occurred_at=datetime(2026, 1, 1), kind="session_start")


def test_max_shows_suppresses_second_emit_through_engine():
    repo = InMemoryRepository(current_session_id="s1")
    adapter = _Collect()
    engine = AdvisorEngine([_OneHintPersona(max_shows=1)], repo, [adapter])

    first = engine.emit_event(_session())
    second = engine.emit_event(_session())

    assert [h.content_key for h in first] == ["ck"]
    assert second == []  # Layer 4 max_shows=1 -> withheld on the second turn
    assert len(adapter.delivered) == 1


def test_permanent_dismissal_suppresses_through_engine():
    repo = InMemoryRepository(current_session_id="s1")
    engine = AdvisorEngine([_OneHintPersona(max_shows=5)], repo, [_Collect()])

    assert engine.emit_event(_session()) != []
    repo.record_dismissal("t1", "ck", permanent=True)
    assert engine.emit_event(_session()) == []  # Layer 1 wins forever


def test_cooldown_suppresses_through_engine():
    repo = InMemoryRepository(current_session_id="s1")
    engine = AdvisorEngine(
        [_OneHintPersona(max_shows=5, cooldown=timedelta(days=1))], repo, [_Collect()]
    )

    assert engine.emit_event(_session()) != []
    # Same turn / immediately after -> within cooldown -> Layer 3 withholds.
    assert engine.emit_event(_session()) == []


def test_per_persona_session_cap_through_engine():
    repo = InMemoryRepository(current_session_id="s1")
    # session_volume_cap=1, max_shows high, no cooldown -> the *session* cap is
    # the binding constraint on the 2nd emit.
    engine = AdvisorEngine(
        [_OneHintPersona(content_key="ck", max_shows=9, session_volume_cap=1)],
        repo,
        [_Collect()],
    )
    assert engine.emit_event(_session()) != []
    assert engine.emit_event(_session()) == []  # Layer 5 persona_session_cap


def test_repeat_for_emphasis_re_fires_through_engine():
    repo = InMemoryRepository(current_session_id="s1")
    # max_shows=1 but flagged -> bypasses Layer 4. session_volume_cap high so
    # Layer 5 doesn't bind. Must re-fire on the second turn.
    engine = AdvisorEngine(
        [_OneHintPersona(max_shows=1, session_volume_cap=9, repeat_for_emphasis=True)],
        repo,
        [_Collect()],
    )
    assert engine.emit_event(_session()) != []
    assert engine.emit_event(_session()) != []  # bypass lets it repeat


# ── The process-global singleton ─────────────────────────────────────────────


def test_emit_event_global_is_noop_without_engine():
    set_engine(None)
    assert emit_event_global(_session()) == []


def test_build_engine_and_install_global(tmp_path):
    from embedded_advisor_engine import FileMarkdownAdapter, TipsPersona

    try:
        engine = build_engine(
            personas=[TipsPersona()],
            repository=InMemoryRepository(current_session_id="s1"),
            adapters=[FileMarkdownAdapter(inject_path=tmp_path / "inject.md")],
            install_global=True,
        )
        assert engine is not None
        assert get_engine() is engine
        delivered = emit_event_global(_session())
        assert [h.content_key for h in delivered] == ["tips.stage.New"]
    finally:
        set_engine(None)
