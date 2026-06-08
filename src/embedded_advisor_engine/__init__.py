"""embedded-advisor-engine — an in-app coaching / nudge engine.

A product-agnostic engine that turns a stream of product events into a few
well-timed, suppression-governed coaching hints. The architecture is the moat:

  - **event -> category routing**: ``type(event)`` maps to a category; a persona
    subscribes to ``(category, kind)`` tuples.
  - **6-layer suppression** (first-match-wins): permanent dismissal, mastery
    threshold, frequency cooldown, an optional ``repeat_for_emphasis`` bypass,
    a lifetime show cap, a per-persona session cap, and a global session cap —
    so a coach informs without ever nagging.
  - **multi-axis routing**: derive a tenant's stage / maturity from arbitrary
    state and gate hints on it.
  - **pluggable personas** with an isolated ``evaluate()`` (one bad persona can't
    poison the engine), a **swappable delivery-adapter ABC**, and a **pluggable
    repository** (in-memory + JSON file by default; Postgres optional behind a
    seam).

Public API::

    from embedded_advisor_engine import (
        AdvisorEngine, emit_event, GLOBAL_VOLUME_CAP,
        AdvisorPersona, HintCandidate,
        SuppressionRules, SuppressionDecision,
        AdvisorRepository, InMemoryRepository, JsonFileRepository,
        AdvisorAdapter, FileMarkdownAdapter,
        TipsPersona,
        build_engine, set_engine, get_engine, emit_event_global,
    )

Events live in ``embedded_advisor_engine.events``; axis derivation helpers in
``embedded_advisor_engine.axes``. The package imports on bare Python 3.9 with no
third-party dependencies. See ``docs/API.md`` and ``examples/minimal``.
"""
from __future__ import annotations

from embedded_advisor_engine.adapters.base import AdvisorAdapter
from embedded_advisor_engine.adapters.file_markdown import FileMarkdownAdapter
from embedded_advisor_engine.bootstrap import (
    build_engine,
    emit_event_global,
    get_engine,
    set_engine,
)
from embedded_advisor_engine.engine import GLOBAL_VOLUME_CAP, AdvisorEngine, emit_event
from embedded_advisor_engine.events import (
    ActionEvent,
    DataConditionEvent,
    LifecycleEvent,
    SchemaEvent,
    SessionEvent,
    WorkflowEvent,
    make_dedup_key,
)
from embedded_advisor_engine.personas.base import AdvisorPersona, HintCandidate
from embedded_advisor_engine.personas.tips_persona import TipsPersona
from embedded_advisor_engine.repository.base import AdvisorRepository
from embedded_advisor_engine.repository.jsonfile import (
    InMemoryRepository,
    JsonFileRepository,
)
from embedded_advisor_engine.suppression import (
    SuppressionDecision,
    SuppressionRules,
)

__all__ = [
    # engine
    "AdvisorEngine",
    "emit_event",
    "GLOBAL_VOLUME_CAP",
    # suppression
    "SuppressionRules",
    "SuppressionDecision",
    # personas
    "AdvisorPersona",
    "HintCandidate",
    "TipsPersona",
    # adapters
    "AdvisorAdapter",
    "FileMarkdownAdapter",
    # repository
    "AdvisorRepository",
    "InMemoryRepository",
    "JsonFileRepository",
    # events
    "LifecycleEvent",
    "ActionEvent",
    "WorkflowEvent",
    "DataConditionEvent",
    "SessionEvent",
    "SchemaEvent",
    "make_dedup_key",
    # bootstrap / singleton
    "build_engine",
    "set_engine",
    "get_engine",
    "emit_event_global",
]

__version__ = "1.0.0"
