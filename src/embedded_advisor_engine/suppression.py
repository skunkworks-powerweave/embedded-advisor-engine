"""6-layer suppression model for the advisor engine.

Suppression layers run in this order — **first match wins**:

  1. Permanent user dismissal
  2. Mastery reached (per-signal counter >= threshold)
  3. Frequency cooldown (per content_key)
  3.5. ``repeat_for_emphasis`` bypass:
       if ``hint.repeat_for_emphasis`` is True, skip Layer 4. Cooldown
       (Layer 3) still applies. The layer count is unchanged (still 6); 3.5 is
       an in-line optional bypass on Layer 4, not a new layer. Use it sparingly
       for a small number of deliberately-repeated hints.
  4. Show count cap (per content_key)  [bypassed when repeat_for_emphasis=True]
  5. Per-persona session volume cap
  6. Global session cap (default 3 across all personas)

The evaluator is **stateless** over a repository: it asks the repository for
counts/timestamps and applies the thresholds carried on the candidate. That
keeps the suppression policy testable in isolation and lets any repository
backend (in-memory, JSON file, SQL) plug in unchanged.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional


@dataclass
class SuppressionDecision:
    """Outcome of a suppression check.

    Attributes
    ----------
    suppress:
        True if the hint must be withheld.
    reason:
        Stable, machine-readable code explaining the verdict (``"ok"`` when not
        suppressed; otherwise one of the layer names).
    """

    suppress: bool
    reason: str


@dataclass
class HintCandidate:
    """All information ``SuppressionRules`` needs to evaluate a candidate hint.

    Attributes
    ----------
    content_key:
        Stable identifier for the underlying content unit (e.g.
        ``"tips.welcome"``). Used for cooldown / max-show counters.
    persona:
        Owning persona id (e.g. ``"tips"``). Used for the per-persona
        session-volume cap.
    cooldown:
        Minimum interval between two shows of the same ``content_key`` for the
        same tenant.
    max_shows:
        Total lifetime cap on shows of this ``content_key`` for the tenant.
    session_volume_cap:
        Cap on shows from this *persona* within the current session.
    mastery_signal:
        Optional repository counter id; when the count reaches
        ``mastery_threshold`` the user is considered to have mastered the topic
        and the hint is suppressed permanently.
    mastery_threshold:
        Inclusive threshold for ``mastery_signal``. Defaults to 3.
    repeat_for_emphasis:
        When True, suppression bypasses ``max_shows`` (cooldown still applies).
        Use sparingly for a small number of deliberately-repeated hints.
    """

    content_key: str
    persona: str
    cooldown: timedelta = timedelta(0)
    max_shows: int = 1
    session_volume_cap: int = 1
    mastery_signal: Optional[str] = None
    mastery_threshold: int = 3
    repeat_for_emphasis: bool = False


class SuppressionRules:
    """Stateless evaluator over a repository.

    The repository must implement (at minimum) the suppression-query methods
    declared on ``AdvisorRepository``:

      - ``is_dismissed_permanently(tenant_id, content_key) -> bool``
      - ``count_mastery_signals(tenant_id, signal_id) -> int``
      - ``last_shown_at(tenant_id, content_key) -> Optional[datetime]``
      - ``count_shows(tenant_id, content_key) -> int``
      - ``count_session_shows(tenant_id, persona) -> int``
      - ``count_session_shows_all(tenant_id) -> int``
    """

    GLOBAL_SESSION_CAP: int = 3

    def __init__(self, repository) -> None:
        self.repo = repository

    def should_suppress(
        self,
        tenant_id: str,
        persona: str,
        content_key: str,
        hint: HintCandidate,
    ) -> SuppressionDecision:
        """Run the 6 layers in order and return the first hit, else 'ok'."""
        # Layer 1 — Permanent user dismissal
        if self.repo.is_dismissed_permanently(tenant_id, content_key):
            return SuppressionDecision(True, "user_dismissed_permanently")

        # Layer 2 — Mastery reached
        if hint.mastery_signal:
            count = self.repo.count_mastery_signals(tenant_id, hint.mastery_signal)
            if count >= hint.mastery_threshold:
                return SuppressionDecision(True, f"mastery_reached_{count}")

        # Layer 3 — Frequency cooldown
        last = self.repo.last_shown_at(tenant_id, content_key)
        if last is not None:
            now = datetime.now(timezone.utc) if last.tzinfo else datetime.utcnow()
            if (now - last) < hint.cooldown:
                return SuppressionDecision(True, "in_cooldown")

        # Layer 3.5 — repeat_for_emphasis bypasses max_shows
        # Cooldown (Layer 3 above) already enforced; if the hint is flagged
        # for deliberate repetition, skip the lifetime show-count cap.
        if getattr(hint, "repeat_for_emphasis", False):
            # This hint is allowed to re-fire; skip max_shows check.
            pass
        else:
            # Layer 4 — Show count cap
            shows = self.repo.count_shows(tenant_id, content_key)
            if shows >= hint.max_shows:
                return SuppressionDecision(True, f"max_shows_{shows}")

        # Layer 5 — Per-persona session volume cap
        per_persona = self.repo.count_session_shows(tenant_id, persona)
        if per_persona >= hint.session_volume_cap:
            return SuppressionDecision(True, "persona_session_cap")

        # Layer 6 — Global session cap (default 3 across all personas)
        global_count = self.repo.count_session_shows_all(tenant_id)
        if global_count >= self.GLOBAL_SESSION_CAP:
            return SuppressionDecision(True, "global_session_cap")

        return SuppressionDecision(False, "ok")


__all__ = ["SuppressionDecision", "HintCandidate", "SuppressionRules"]
