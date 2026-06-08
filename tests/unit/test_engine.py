"""Engine routing, per-persona isolation, ranking, delivery, and volume cap."""
from __future__ import annotations

from datetime import datetime
from typing import Any, List

import pytest

from embedded_advisor_engine import (
    ActionEvent,
    AdvisorEngine,
    AdvisorPersona,
    HintCandidate,
    InMemoryRepository,
    SessionEvent,
    TipsPersona,
)
from embedded_advisor_engine.adapters.base import AdvisorAdapter


# ── Test doubles ──────────────────────────────────────────────────────────


class _CollectingAdapter(AdvisorAdapter):
    """Records every delivered hint so a test can assert on them."""

    def __init__(self) -> None:
        self.delivered: List[HintCandidate] = []

    def deliver(self, hint: HintCandidate, tenant_id: str) -> None:
        self.delivered.append(hint)


class _RaisingAdapter(AdvisorAdapter):
    """An adapter that always blows up — must not poison the others."""

    def deliver(self, hint: HintCandidate, tenant_id: str) -> None:
        raise RuntimeError("adapter exploded")


class _AlwaysFiresPersona(AdvisorPersona):
    """Minimal persona that emits one hint for SessionEvent(session_start)."""

    voice = "coworker"
    priority = 1

    def __init__(self, content_key: str = "always.fires", priority: int = 1) -> None:
        self.priority = priority
        self._content_key = content_key
        super().__init__()

    @property
    def subscriptions(self):
        return [("session", "session_start")]

    def evaluate(self, event, axis_state, repository) -> List[HintCandidate]:
        return [HintCandidate(
            content_key=self._content_key,
            persona="always",
            voice=self.voice,
            body="hi",
            max_shows=10,
            session_volume_cap=10,
        )]


class _RaisingPersona(AdvisorPersona):
    """A persona whose evaluate() always raises — must be isolated."""

    voice = "butler"
    priority = 2

    @property
    def subscriptions(self):
        return [("session", "session_start")]

    def evaluate(self, event, axis_state, repository):
        raise ValueError("this persona is broken")


def _session(tenant: str = "t1") -> SessionEvent:
    return SessionEvent(tenant_id=tenant, occurred_at=datetime(2026, 1, 1), kind="session_start")


# ── Routing + delivery ──────────────────────────────────────────────────────


def test_engine_emits_hint_for_subscribed_event():
    repo = InMemoryRepository(current_session_id="s1")
    adapter = _CollectingAdapter()
    engine = AdvisorEngine([_AlwaysFiresPersona()], repo, [adapter])

    delivered = engine.emit_event(_session())

    assert [h.content_key for h in delivered] == ["always.fires"]
    assert [h.content_key for h in adapter.delivered] == ["always.fires"]


def test_unsubscribed_event_kind_yields_nothing():
    repo = InMemoryRepository(current_session_id="s1")
    engine = AdvisorEngine([_AlwaysFiresPersona()], repo, [_CollectingAdapter()])

    # ActionEvent isn't in the persona's subscriptions.
    ev = ActionEvent(tenant_id="t1", occurred_at=datetime(2026, 1, 1), kind="task_completed")
    assert engine.emit_event(ev) == []


def test_unknown_event_type_yields_nothing():
    repo = InMemoryRepository(current_session_id="s1")
    engine = AdvisorEngine([_AlwaysFiresPersona()], repo, [_CollectingAdapter()])

    assert engine.emit_event(object()) == []


def test_record_hint_shown_persists_after_delivery():
    repo = InMemoryRepository(current_session_id="s1")
    engine = AdvisorEngine([_AlwaysFiresPersona()], repo, [_CollectingAdapter()])

    engine.emit_event(_session())
    # The show was recorded — count_shows now reflects it.
    assert repo.count_shows("t1", "always.fires") == 1


# ── Per-persona isolation (one bad persona can't poison the engine) ──────────


def test_raising_persona_is_isolated():
    repo = InMemoryRepository(current_session_id="s1")
    adapter = _CollectingAdapter()
    # Good persona priority 1, broken persona priority 2 — both subscribed.
    engine = AdvisorEngine(
        [_AlwaysFiresPersona(content_key="good.hint", priority=1), _RaisingPersona()],
        repo,
        [adapter],
    )

    delivered = engine.emit_event(_session())

    # The good persona still delivered; the raising one was skipped silently.
    assert [h.content_key for h in delivered] == ["good.hint"]


def test_raising_adapter_does_not_block_other_adapters():
    repo = InMemoryRepository(current_session_id="s1")
    good = _CollectingAdapter()
    engine = AdvisorEngine([_AlwaysFiresPersona()], repo, [_RaisingAdapter(), good])

    delivered = engine.emit_event(_session())

    assert [h.content_key for h in delivered] == ["always.fires"]
    assert [h.content_key for h in good.delivered] == ["always.fires"]


# ── Ranking + global volume cap ──────────────────────────────────────────────


def test_personas_ranked_by_priority():
    repo = InMemoryRepository(current_session_id="s1")
    adapter = _CollectingAdapter()
    # Register low-priority first; the engine must still rank by priority number.
    p_low = _AlwaysFiresPersona(content_key="low", priority=9)
    p_high = _AlwaysFiresPersona(content_key="high", priority=1)
    engine = AdvisorEngine([p_low, p_high], repo, [adapter])

    delivered = engine.emit_event(_session())

    assert [h.content_key for h in delivered] == ["high", "low"]


def test_global_volume_cap_truncates():
    repo = InMemoryRepository(current_session_id="s1")
    adapter = _CollectingAdapter()
    personas = [
        _AlwaysFiresPersona(content_key=f"k{i}", priority=i) for i in range(5)
    ]
    engine = AdvisorEngine(personas, repo, [adapter], global_volume_cap=2)

    delivered = engine.emit_event(_session())

    assert len(delivered) == 2
    assert [h.content_key for h in delivered] == ["k0", "k1"]


def test_persona_names_ordered_by_priority():
    repo = InMemoryRepository()
    engine = AdvisorEngine(
        [_AlwaysFiresPersona(priority=9), _RaisingPersona()], repo, []
    )
    # _RaisingPersona priority=2 sorts before _AlwaysFiresPersona priority=9.
    assert engine.persona_names() == ["_RaisingPersona", "_AlwaysFiresPersona"]


# ── The example TipsPersona evaluates a hint ─────────────────────────────────


def test_tips_persona_evaluates_a_hint():
    persona = TipsPersona()
    repo = InMemoryRepository(current_session_id="s1")
    # No has_feature_been_used on the bare repo -> stage-fallback path.
    axis_state = {"stage": "New"}
    hints = persona.evaluate(_session(), axis_state, repo)
    assert len(hints) == 1
    assert hints[0].content_key == "tips.stage.New"
    assert hints[0].persona == "tips"


def test_tips_persona_unused_feature_path():
    class _FeatureRepo(InMemoryRepository):
        def __init__(self):
            super().__init__(current_session_id="s1")
            self.used = {"import"}  # tenant has used 'import' but not 'search'

        def has_feature_been_used(self, tenant_id, feature):
            return feature in self.used

    persona = TipsPersona()
    hints = persona.evaluate(_session(), {}, _FeatureRepo())
    # First unused feature is 'search' (import is used).
    assert hints[0].content_key == "tips.unused.search"


def test_tips_persona_pairing_on_action():
    persona = TipsPersona()
    repo = InMemoryRepository(current_session_id="s1")
    ev = ActionEvent(
        tenant_id="t1", occurred_at=datetime(2026, 1, 1),
        kind="task_completed", target="import",
    )
    hints = persona.evaluate(ev, {}, repo)
    assert hints[0].content_key == "tips.pair.import->search"


def test_tips_hint_keys_breadth():
    persona = TipsPersona()
    keys = persona.hint_keys
    # 4 unused + 3 pairs + 4 stage tips = 11.
    assert len(keys) == 11
    assert "tips.unused.import" in keys
    assert "tips.pair.import->search" in keys
