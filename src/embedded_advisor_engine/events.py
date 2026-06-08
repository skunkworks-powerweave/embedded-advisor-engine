"""Event dataclasses for the advisor engine.

Six categories, each with a discriminated ``kind`` string. Personas declare
interest as ``[(category, kind), ...]`` tuples; the engine routes an incoming
event to interested personas via a single dict lookup (``type(event) ->
category``) plus a membership check against the persona's subscriptions.

The ``kind`` vocabularies below are deliberately generic and open-ended — they
are *examples* of the discrete signals an embedding product tends to emit
(lifecycle transitions, user actions, workflow-stage completions, detected data
conditions, session boundaries, schema/model changes). A fork is expected to
extend or replace these literals to match its own domain; the engine only cares
about the ``(category, kind)`` shape, not the specific strings.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

# ── Discriminated kinds per category (generic examples; extend per domain) ──

# "lifecycle" — coarse position changes (onboarding phase, journey stage).
LifecycleKind = str  # e.g. "phase_transition", "stage_advanced", "stage_revisited"

# "action" — a discrete user/operator action completed (or failed).
ActionKind = str  # e.g. "task_invoked", "task_completed", "task_failed", "item_edited"

# "workflow" — a multi-step process emitting per-stage signals.
WorkflowKind = str  # e.g. "stage_completed", "stage_failed", "job_done"

# "data_condition" — a detected condition over the tenant's data.
DataKind = str  # e.g. "pattern_detected", "threshold_crossed", "mastery_reached"

# "session" — coarse session boundaries / periodic prompts.
SessionKind = str  # e.g. "session_start", "session_end", "idle_detected"

# "schema" — a schema / model / config mutation (or a validation outcome).
SchemaKind = str  # e.g. "schema_changed", "validation_failed", "phase_completed"


@dataclass
class _BaseEvent:
    """Fields every event carries.

    ``occurred_at`` is supplied by the caller (no implicit ``now()``) so events
    are deterministic and replayable in tests.
    """

    tenant_id: str
    occurred_at: datetime
    user_id: Optional[str] = None
    dedup_key: Optional[str] = None


@dataclass
class LifecycleEvent(_BaseEvent):
    """A coarse position change (onboarding phase, journey stage, …)."""

    kind: LifecycleKind = "stage_advanced"
    from_value: str = ""
    to_value: str = ""


@dataclass
class ActionEvent(_BaseEvent):
    """A discrete user/operator action that completed or failed."""

    kind: ActionKind = "task_completed"
    target: str = ""
    duration_ms: Optional[int] = None
    success: bool = True
    metadata: dict = field(default_factory=dict)


@dataclass
class WorkflowEvent(_BaseEvent):
    """A multi-step process emitting per-stage signals."""

    kind: WorkflowKind = "stage_completed"
    stage: float = 0.0
    target_entity_type: str = ""
    target_entity_id: str = ""
    metadata: dict = field(default_factory=dict)


@dataclass
class DataConditionEvent(_BaseEvent):
    """A detected condition over the tenant's data (pattern, threshold, …)."""

    kind: DataKind = "pattern_detected"
    pattern_id: str = ""
    payload: dict = field(default_factory=dict)


@dataclass
class SessionEvent(_BaseEvent):
    """A coarse session boundary or periodic prompt."""

    kind: SessionKind = "session_start"
    session_number: Optional[int] = None
    duration_minutes: Optional[int] = None


@dataclass
class SchemaEvent(_BaseEvent):
    """A schema / model / config mutation, or a validation outcome.

    Useful when the embedding product lets users evolve their own schema and
    you want a persona to react to changes, completed phases, or validation
    failures.
    """

    kind: SchemaKind = "schema_changed"
    phase: Optional[int] = None
    mutation_type: Optional[str] = None
    file_path: Optional[str] = None
    metadata: dict = field(default_factory=dict)


def make_dedup_key(
    tenant_id: str, kind: str, target: str, occurred_at: datetime
) -> str:
    """SHA-256 (truncated) floored to the minute, for idempotent rapid re-emits.

    Two events with the same tenant/kind/target inside the same wall-clock
    minute hash to the same key, so a caller can de-duplicate bursty signals.
    """
    floor = occurred_at.replace(second=0, microsecond=0).isoformat()
    raw = f"{tenant_id}|{kind}|{target}|{floor}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


__all__ = [
    "LifecycleEvent",
    "ActionEvent",
    "WorkflowEvent",
    "DataConditionEvent",
    "SessionEvent",
    "SchemaEvent",
    "make_dedup_key",
]
