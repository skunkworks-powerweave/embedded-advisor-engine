"""The 6-layer suppression model — each layer fires; first-match-wins; the bypass works."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from embedded_advisor_engine.suppression import (
    HintCandidate,
    SuppressionDecision,
    SuppressionRules,
)


class _FakeRepo:
    """A repository whose suppression-query answers are fully configurable.

    Every query returns a stored value, so a test can isolate exactly one layer.
    """

    def __init__(
        self,
        *,
        dismissed: bool = False,
        mastery: int = 0,
        last_shown=None,
        shows: int = 0,
        persona_session: int = 0,
        all_session: int = 0,
    ) -> None:
        self._dismissed = dismissed
        self._mastery = mastery
        self._last_shown = last_shown
        self._shows = shows
        self._persona_session = persona_session
        self._all_session = all_session

    def is_dismissed_permanently(self, tenant_id, content_key):
        return self._dismissed

    def count_mastery_signals(self, tenant_id, signal_id):
        return self._mastery

    def last_shown_at(self, tenant_id, content_key):
        return self._last_shown

    def count_shows(self, tenant_id, content_key):
        return self._shows

    def count_session_shows(self, tenant_id, persona):
        return self._persona_session

    def count_session_shows_all(self, tenant_id):
        return self._all_session


def _hint(**kw) -> HintCandidate:
    base = dict(content_key="ck", persona="p", max_shows=5, session_volume_cap=5)
    base.update(kw)
    return HintCandidate(**base)


def _check(repo, hint) -> SuppressionDecision:
    return SuppressionRules(repo).should_suppress("t1", "p", "ck", hint)


# ── A clean pass ─────────────────────────────────────────────────────────────


def test_not_suppressed_when_all_clear():
    d = _check(_FakeRepo(), _hint())
    assert not d.suppress
    assert d.reason == "ok"


# ── Layer 1 — permanent dismissal ────────────────────────────────────────────


def test_layer1_permanent_dismissal_fires():
    d = _check(_FakeRepo(dismissed=True), _hint())
    assert d.suppress
    assert d.reason == "user_dismissed_permanently"


# ── Layer 2 — mastery ────────────────────────────────────────────────────────


def test_layer2_mastery_reached_fires():
    repo = _FakeRepo(mastery=3)
    d = _check(repo, _hint(mastery_signal="topic_x", mastery_threshold=3))
    assert d.suppress
    assert d.reason.startswith("mastery_reached_")


def test_layer2_mastery_below_threshold_passes():
    repo = _FakeRepo(mastery=2)
    d = _check(repo, _hint(mastery_signal="topic_x", mastery_threshold=3))
    assert not d.suppress


def test_layer2_skipped_without_mastery_signal():
    # No mastery_signal -> layer 2 is a no-op even with a high counter.
    d = _check(_FakeRepo(mastery=99), _hint())
    assert not d.suppress


# ── Layer 3 — frequency cooldown ─────────────────────────────────────────────


def test_layer3_cooldown_fires_when_recent():
    just_now = datetime.now(timezone.utc) - timedelta(hours=1)
    repo = _FakeRepo(last_shown=just_now)
    d = _check(repo, _hint(cooldown=timedelta(days=1)))
    assert d.suppress
    assert d.reason == "in_cooldown"


def test_layer3_cooldown_passes_when_old():
    long_ago = datetime.now(timezone.utc) - timedelta(days=30)
    repo = _FakeRepo(last_shown=long_ago)
    d = _check(repo, _hint(cooldown=timedelta(days=1)))
    assert not d.suppress


def test_layer3_handles_naive_datetime():
    # A naive last_shown timestamp must not raise (tz-aware-vs-naive guard).
    naive_recent = datetime.utcnow() - timedelta(minutes=5)
    repo = _FakeRepo(last_shown=naive_recent)
    d = _check(repo, _hint(cooldown=timedelta(days=1)))
    assert d.suppress
    assert d.reason == "in_cooldown"


# ── Layer 4 — max shows ──────────────────────────────────────────────────────


def test_layer4_max_shows_fires():
    repo = _FakeRepo(shows=2)
    d = _check(repo, _hint(max_shows=2))
    assert d.suppress
    assert d.reason.startswith("max_shows_")


def test_layer4_under_max_shows_passes():
    repo = _FakeRepo(shows=1)
    d = _check(repo, _hint(max_shows=2))
    assert not d.suppress


# ── Layer 3.5 — repeat_for_emphasis bypasses Layer 4 (cooldown still applies) ──


def test_repeat_for_emphasis_bypasses_max_shows():
    # shows >= max_shows would normally suppress at Layer 4; the flag bypasses it.
    repo = _FakeRepo(shows=99)
    d = _check(repo, _hint(max_shows=1, repeat_for_emphasis=True))
    assert not d.suppress
    assert d.reason == "ok"


def test_repeat_for_emphasis_still_respects_cooldown():
    # The bypass is ONLY for Layer 4 — Layer 3 cooldown still applies.
    recent = datetime.now(timezone.utc) - timedelta(minutes=1)
    repo = _FakeRepo(last_shown=recent, shows=99)
    d = _check(repo, _hint(cooldown=timedelta(days=1), repeat_for_emphasis=True))
    assert d.suppress
    assert d.reason == "in_cooldown"


# ── Layer 5 — per-persona session cap ────────────────────────────────────────


def test_layer5_persona_session_cap_fires():
    repo = _FakeRepo(persona_session=1)
    d = _check(repo, _hint(session_volume_cap=1))
    assert d.suppress
    assert d.reason == "persona_session_cap"


# ── Layer 6 — global session cap ─────────────────────────────────────────────


def test_layer6_global_session_cap_fires():
    repo = _FakeRepo(all_session=3)
    d = _check(repo, _hint())  # session_volume_cap=5, so layer 5 passes
    assert d.suppress
    assert d.reason == "global_session_cap"


# ── First-match-wins ordering ────────────────────────────────────────────────


def test_first_match_wins_dismissal_before_cooldown():
    # Both dismissal AND cooldown would fire; dismissal (Layer 1) wins.
    recent = datetime.now(timezone.utc) - timedelta(minutes=1)
    repo = _FakeRepo(dismissed=True, last_shown=recent)
    d = _check(repo, _hint(cooldown=timedelta(days=1)))
    assert d.reason == "user_dismissed_permanently"
