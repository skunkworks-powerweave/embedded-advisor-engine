"""AdvisorPersona ABC — the base class every coaching persona inherits.

Each persona declares:

  - ``voice``         : str, one of ``"butler" | "coworker" | "copilot"``
                        (a free-form delivery-tone label adapters may use)
  - ``priority``      : int, lower = higher priority (used to rank when several
                        personas fire on the same event)
  - ``subscriptions`` : list of ``(category, kind)`` tuples; the engine routes
                        matching events to this persona
  - ``evaluate(event, axis_state, repository)`` : returns ``list[HintCandidate]``

The contract that makes the system robust: ``evaluate`` is the *only* method the
engine calls, and the engine wraps each call in a try/except — so one persona
that raises is skipped, never poisoning the others (see ``engine.py``).
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, List, Optional, Tuple

VALID_VOICES = {"butler", "coworker", "copilot"}


@dataclass
class HintCandidate:
    """A persona's proposed hint, before suppression filtering.

    The engine collects ``HintCandidate``s from all eligible personas, runs each
    through ``SuppressionRules``, ranks survivors by persona priority, then
    delivers up to the global volume cap per turn.

    The four tag fields (``scope`` / ``signal_type`` / ``attribution`` /
    ``uncertainty``) are a small, generic provenance block an adapter may render
    in a footer. Defaults keep personas terse; any persona may override them.
    """

    content_key: str
    persona: str
    voice: str
    body: str  # rendered body, ready to deliver
    title: Optional[str] = None
    cooldown: timedelta = timedelta(0)
    max_shows: int = 1
    session_volume_cap: int = 1
    mastery_signal: Optional[str] = None
    mastery_threshold: int = 3
    references: List[str] = field(default_factory=list)
    external_sources: List[dict] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)
    # Generic 4-dimension provenance tags (adapters may render these).
    scope: str = "universal"
    signal_type: str = "n/a"
    attribution: str = "Advisor"
    uncertainty: str = "n/a"
    # When True, suppression bypasses max_shows (cooldown still applies). Use
    # sparingly for a small number of deliberately-repeated hints.
    repeat_for_emphasis: bool = False


class AdvisorPersona(ABC):
    """Abstract base — every persona inherits from this."""

    voice: str = ""  # subclass overrides
    priority: int = 100  # subclass overrides; lower = higher priority

    def __init__(self):
        if self.voice not in VALID_VOICES:
            raise ValueError(
                f"{type(self).__name__}.voice must be one of {VALID_VOICES}, "
                f"got {self.voice!r}"
            )

    @property
    @abstractmethod
    def subscriptions(self) -> List[Tuple[str, str]]:
        """Return ``(category, kind)`` tuples this persona listens to.

        Categories: ``'lifecycle' | 'action' | 'workflow' | 'data_condition' |
        'session' | 'schema'``. Kinds: see ``events.py`` for the example
        vocabularies per category (forks may define their own).
        """
        ...

    @abstractmethod
    def evaluate(
        self,
        event: Any,
        axis_state: dict,
        repository: Any,
    ) -> List[HintCandidate]:
        """Decide whether to emit hint(s) for the given event + tenant context.

        Args:
            event: An event dataclass instance from ``events``.
            axis_state: dict of the tenant's current axis position (whatever the
                repository's ``get_axis_state`` returns, e.g. stage / maturity).
            repository: ``AdvisorRepository`` instance for any extra lookups
                (recent shows, mastery counts, custom counters, etc.).

        Returns:
            A list of ``HintCandidate`` objects (possibly empty). Each candidate
            represents a *potential* hint; suppression rules filter further.
        """
        ...

    def axis_gate_passes(self, gate: dict, axis_state: dict) -> bool:
        """Return True if ``axis_state`` satisfies ``gate``.

        A gate ``{"stage": ["Active"]}`` passes only when
        ``axis_state["stage"] == "Active"``. An empty gate always passes.
        """
        for axis, allowed_values in gate.items():
            current = axis_state.get(axis)
            if current not in allowed_values:
                return False
        return True


__all__ = ["VALID_VOICES", "HintCandidate", "AdvisorPersona"]
