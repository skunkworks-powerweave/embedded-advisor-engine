"""AdvisorEngine — routes events to personas, applies suppression, ranks, delivers.

Pipeline order on every emitted event:

  1. Map event class -> category (lifecycle / action / workflow / data_condition /
     session / schema)
  2. Filter personas whose ``subscriptions`` include ``(category, event.kind)``
  3. Pull axis state for the tenant (single repository hit)
  4. Each persona's ``evaluate(event, axis_state, repo)`` produces
     ``HintCandidate``(s); a persona that raises is skipped, never breaking the
     rest (per-persona isolation — one bad persona cannot poison the engine)
  5. Run every candidate through ``SuppressionRules`` (the 6-layer model)
  6. Sort survivors by persona priority (lower number = higher priority)
  7. Cap at ``global_volume_cap`` (default 3)
  8. Deliver via every adapter (one bad adapter does not poison the others)
  9. Record the show via ``repository.record_hint_shown`` (best-effort; failures
     swallowed so a persistence hiccup never blocks delivery)

The two robustness properties — *per-persona isolation* and *fail-closed
suppression* (if suppression itself errors, the hint is skipped rather than
spammed) — are what make this safe to embed in a hot path.
"""
from __future__ import annotations

from typing import Any, List, Optional

from embedded_advisor_engine.events import (
    ActionEvent,
    DataConditionEvent,
    LifecycleEvent,
    SchemaEvent,
    SessionEvent,
    WorkflowEvent,
)
from embedded_advisor_engine.personas.base import AdvisorPersona, HintCandidate
from embedded_advisor_engine.suppression import (
    HintCandidate as SuppressionHint,
    SuppressionRules,
)

GLOBAL_VOLUME_CAP = 3  # max hints delivered per turn


# Map event dataclass -> category string used in persona.subscriptions tuples.
_CATEGORY_MAP = {
    LifecycleEvent: "lifecycle",
    ActionEvent: "action",
    WorkflowEvent: "workflow",
    DataConditionEvent: "data_condition",
    SessionEvent: "session",
    SchemaEvent: "schema",
}


class AdvisorEngine:
    """Multi-axis routing + suppression + ranking + delivery."""

    def __init__(
        self,
        personas: List[AdvisorPersona],
        repository: Any,
        adapters: List[Any],
        suppression: Optional[SuppressionRules] = None,
        global_volume_cap: int = GLOBAL_VOLUME_CAP,
    ):
        # Sort once at construction; later iterations preserve priority order.
        self.personas = sorted(personas, key=lambda p: p.priority)
        self.repository = repository
        self.adapters = adapters
        self.suppression = suppression or SuppressionRules(repository)
        self.global_volume_cap = global_volume_cap

    def persona_names(self) -> List[str]:
        """Return the persona class names registered on this engine, by priority."""
        return [type(p).__name__ for p in self.personas]

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    def emit_event(self, event: Any) -> List[HintCandidate]:
        """Process an event end-to-end. Returns the list of delivered hints.

        Returns an empty list when the event is of an unknown type, no persona
        is interested, or all candidates are suppressed.
        """
        category = _CATEGORY_MAP.get(type(event))
        if category is None:
            return []

        # --- 1. Route to interested personas ---------------------------
        kind = getattr(event, "kind", None)
        interested = [
            p for p in self.personas if (category, kind) in p.subscriptions
        ]
        if not interested:
            return []

        # --- 2. Axis state lookup --------------------------------------
        tenant_id = event.tenant_id
        try:
            axis_state = self.repository.get_axis_state(tenant_id) or {}
        except Exception:
            axis_state = {}

        # --- 3. Each persona evaluates ---------------------------------
        all_candidates: List[tuple] = []
        for persona in interested:
            try:
                candidates = persona.evaluate(event, axis_state, self.repository)
            except Exception:
                # One persona's failure must not poison the others.
                continue
            for cand in candidates or []:
                all_candidates.append((persona, cand))

        if not all_candidates:
            return []

        # --- 4. Suppression filter -------------------------------------
        survivors: List[tuple] = []
        for persona, candidate in all_candidates:
            sup_hint = SuppressionHint(
                content_key=candidate.content_key,
                persona=candidate.persona,
                cooldown=candidate.cooldown,
                max_shows=candidate.max_shows,
                session_volume_cap=candidate.session_volume_cap,
                mastery_signal=candidate.mastery_signal,
                mastery_threshold=candidate.mastery_threshold,
                # Propagate the flag so suppression bypasses max_shows for
                # deliberate-repetition hints.
                repeat_for_emphasis=getattr(candidate, "repeat_for_emphasis", False),
            )
            try:
                decision = self.suppression.should_suppress(
                    tenant_id=tenant_id,
                    persona=candidate.persona,
                    content_key=candidate.content_key,
                    hint=sup_hint,
                )
            except Exception:
                # If suppression itself errors, fail closed (skip the hint)
                # rather than spam the user.
                continue
            if not decision.suppress:
                survivors.append((persona, candidate))

        if not survivors:
            return []

        # --- 5. Rank by persona priority (stable) ----------------------
        survivors.sort(key=lambda pc: pc[0].priority)

        # --- 6. Global volume cap --------------------------------------
        chosen = survivors[: self.global_volume_cap]

        # --- 7. Deliver ------------------------------------------------
        delivered: List[HintCandidate] = []
        for _persona, hint in chosen:
            for adapter in self.adapters:
                try:
                    adapter.deliver(hint, tenant_id)
                except Exception:
                    # Adapter isolation: one broken adapter shouldn't kill
                    # delivery to the rest.
                    continue
            try:
                self.repository.record_hint_shown(tenant_id, hint)
            except Exception:
                # Persistence failure is non-fatal for delivery.
                pass
            delivered.append(hint)

        return delivered


# ----------------------------------------------------------------------
# Module-level convenience
# ----------------------------------------------------------------------


def emit_event(engine: AdvisorEngine, event: Any) -> List[HintCandidate]:
    """Convenience wrapper for hook code that prefers a free function."""
    return engine.emit_event(event)


__all__ = ["AdvisorEngine", "emit_event", "GLOBAL_VOLUME_CAP"]
