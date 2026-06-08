"""AdvisorAdapter ABC — base contract for delivery channels.

A concrete adapter renders a ``HintCandidate`` into a specific delivery medium
(a markdown inject file, an HTTP buffer, a websocket publish, …). The engine
collects candidates, runs suppression, ranks by priority, then calls
``adapter.deliver(hint, tenant_id)`` for each survivor — the adapter is
responsible only for the I/O, never for any decision logic.

Adapters are isolated by the engine: one adapter that raises does not block
delivery to the others.
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from embedded_advisor_engine.personas.base import HintCandidate


class AdvisorAdapter(ABC):
    """Abstract base for advisor delivery channels."""

    @abstractmethod
    def deliver(self, hint: HintCandidate, tenant_id: str) -> None:
        """Render the hint into the appropriate channel."""
        ...


__all__ = ["AdvisorAdapter"]
