"""TipsPersona — a small, generic example persona.

This persona exists to demonstrate the persona contract end-to-end: a static
hint-template registry, ``subscriptions``, and an ``evaluate(event, axis_state,
repository)`` that returns ``HintCandidate``s. It is domain-neutral on purpose —
a fork replaces it (or adds siblings) with its own coaching logic.

What it does:

  - On ``SessionEvent(session_start)``: surfaces the first *unused-feature* tip
    whose feature the tenant has not yet used, discovered via the repository's
    optional ``has_feature_been_used(tenant, feature)`` accessor. Falls back to
    a stage-keyed welcome tip when the repository lacks that accessor.
  - On ``ActionEvent(task_completed)``: suggests a paired follow-up feature for
    the just-completed action, if the tenant hasn't used it yet.

Both handlers cite the offending feature concretely, end in a clear next step,
and carry a 14-day cooldown + ``max_shows=2`` so a tip never nags. The template
bodies use ``str.format_map`` with a missing-key-tolerant dict so a caller that
forgets a substitution sees the literal ``{placeholder}`` rather than a crash.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any, List, Optional

from embedded_advisor_engine.events import ActionEvent, SessionEvent
from embedded_advisor_engine.personas.base import AdvisorPersona, HintCandidate

# ── Static hint registry (generic examples) ─────────────────────────────────

# Features the tenant may not have tried yet — one nudge each.
_UNUSED_FEATURES: List[tuple] = [
    ("import", "Try Import first — bring your existing data in and the rest of the workflow unlocks."),
    ("search", "Use Search to find any record fast — it indexes everything you've imported."),
    ("export", "Once you have results, Export packages them into a shareable file."),
    ("automate", "Set up an Automation to run a saved workflow on a schedule."),
]

# Feature pairings: (after_feature, suggest_feature, body).
_FEATURE_PAIRS: List[tuple] = [
    ("import", "search", "Import pairs well with Search — try searching the records you just imported."),
    ("search", "export", "After Search narrows things down, Export packages the matches for sharing."),
    ("export", "automate", "If you Export the same view often, Automation can do it on a schedule."),
]

# Stage-keyed welcome tips (fallback when the repo lacks feature tracking).
_STAGE_TIPS = {
    "New": "Welcome — start with Import to bring your data in; everything else builds on it.",
    "Started": "You're set up — try Search to explore what you've added.",
    "Engaged": "Nice momentum — Export turns your current view into something shareable.",
    "Active": "You're rolling — Automation can put your common workflows on autopilot.",
}


class _DefaultFormatDict(dict):
    """Format-map helper: missing keys render as ``{key}`` instead of raising.

    Preserves body integrity when an upstream caller forgets a substitution
    variable — the literal placeholder stays visible so intent is not lost.
    """

    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


class TipsPersona(AdvisorPersona):
    """A generic copilot-voice persona that nudges toward unused features."""

    voice = "copilot"
    priority = 6  # low priority — defers to more specific personas

    _COOLDOWN = timedelta(days=14)

    @property
    def subscriptions(self) -> List[tuple]:
        return [
            ("session", "session_start"),
            ("action", "task_completed"),
        ]

    # Public for tests — flat list of every template content_key.
    @property
    def hint_keys(self) -> List[str]:
        return (
            [f"tips.unused.{f}" for f, _ in _UNUSED_FEATURES]
            + [f"tips.pair.{a}->{b}" for a, b, _ in _FEATURE_PAIRS]
            + [f"tips.stage.{s}" for s in _STAGE_TIPS]
        )

    # ── Main dispatch ────────────────────────────────────────────────────────

    def evaluate(
        self,
        event: Any,
        axis_state: dict,
        repository: Any,
    ) -> List[HintCandidate]:
        if isinstance(event, SessionEvent) and event.kind == "session_start":
            return self._on_session_start(event, axis_state, repository)
        if isinstance(event, ActionEvent) and event.kind == "task_completed":
            return self._on_task_completed(event, axis_state, repository)
        return []

    # ── Handlers ───────────────────────────────────────────────────────────

    def _on_session_start(
        self,
        event: SessionEvent,
        axis_state: dict,
        repository: Any,
    ) -> List[HintCandidate]:
        """Surface the first unused-feature tip, or a stage welcome fallback."""
        if hasattr(repository, "has_feature_been_used"):
            for feature, body in _UNUSED_FEATURES:
                if not repository.has_feature_been_used(event.tenant_id, feature):
                    return [self._make_hint(
                        content_key=f"tips.unused.{feature}",
                        title=f"Try {feature}",
                        body=body,
                    )]
            # Every feature used — nothing to nudge.
            return []

        # Fallback: a stage-keyed welcome tip.
        stage = axis_state.get("stage")
        if stage in _STAGE_TIPS:
            return [self._make_hint(
                content_key=f"tips.stage.{stage}",
                title=f"Tip — {stage}",
                body=_STAGE_TIPS[stage],
            )]
        return []

    def _on_task_completed(
        self,
        event: ActionEvent,
        axis_state: dict,
        repository: Any,
    ) -> List[HintCandidate]:
        """Suggest a paired follow-up feature for the just-completed action."""
        out: List[HintCandidate] = []
        for after, suggest, body in _FEATURE_PAIRS:
            if event.target != after:
                continue
            if hasattr(repository, "has_feature_been_used") and \
                    repository.has_feature_been_used(event.tenant_id, suggest):
                continue
            out.append(self._make_hint(
                content_key=f"tips.pair.{after}->{suggest}",
                title=f"Next: {suggest}",
                body=body,
            ))
            break  # one pairing nudge per turn
        return out

    # ── Helper ───────────────────────────────────────────────────────────────

    def _make_hint(
        self,
        *,
        content_key: str,
        title: str,
        body: str,
        metadata: Optional[dict] = None,
    ) -> HintCandidate:
        body = body.format_map(_DefaultFormatDict(metadata or {}))
        return HintCandidate(
            content_key=content_key,
            persona="tips",
            voice=self.voice,
            title=title,
            body=body,
            cooldown=self._COOLDOWN,
            max_shows=2,
            session_volume_cap=1,
            metadata=metadata or {},
            scope="universal",
            signal_type="onboarding",
            attribution="Tips",
            uncertainty="low",
        )


__all__ = ["TipsPersona"]
