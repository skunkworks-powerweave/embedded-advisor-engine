"""Engine bootstrap — construct (and optionally install a global) AdvisorEngine.

``build_engine`` wires a default, dependency-free engine: the in-memory
repository, the file-markdown adapter, and the example ``TipsPersona``. Every
piece is overridable, so a fork passes its own personas / repository / adapters
while keeping the wiring identical.

A process-global singleton (``set_engine`` / ``get_engine`` / ``emit_event_global``)
lets hook code emit unconditionally: when no engine is installed, the call is a
safe no-op, so instrumentation can be sprinkled into call paths without forcing
every caller to know whether the advisor is wired up.

``build_engine`` never raises: a wiring failure returns ``None`` and leaves the
global slot un-set, so the host product never breaks just because the coach is
offline.
"""
from __future__ import annotations

from typing import Any, List, Optional

from embedded_advisor_engine.adapters.file_markdown import FileMarkdownAdapter
from embedded_advisor_engine.engine import AdvisorEngine
from embedded_advisor_engine.personas.base import AdvisorPersona
from embedded_advisor_engine.personas.tips_persona import TipsPersona
from embedded_advisor_engine.repository.jsonfile import InMemoryRepository

# ---------------------------------------------------------------------------
# Global engine singleton
# ---------------------------------------------------------------------------
_GLOBAL_ENGINE: Optional[AdvisorEngine] = None


def set_engine(engine: Optional[AdvisorEngine]) -> None:
    """Install or replace the global ``AdvisorEngine`` singleton.

    Pass ``None`` to disable the global engine (useful in tests and teardown).
    """
    global _GLOBAL_ENGINE
    _GLOBAL_ENGINE = engine


def get_engine() -> Optional[AdvisorEngine]:
    """Return the currently installed global ``AdvisorEngine``, or None."""
    return _GLOBAL_ENGINE


def emit_event_global(event: Any) -> list:
    """Best-effort emit through the global engine.

    Returns the list of delivered hints when an engine is installed, else an
    empty list. Never raises: any exception inside the engine is swallowed so a
    misconfigured advisor cannot break the calling code path.
    """
    engine = _GLOBAL_ENGINE
    if engine is None:
        return []
    try:
        return engine.emit_event(event)
    except Exception:
        return []


def build_engine(
    personas: Optional[List[AdvisorPersona]] = None,
    repository: Optional[Any] = None,
    adapters: Optional[List[Any]] = None,
    *,
    install_global: bool = False,
) -> Optional[AdvisorEngine]:
    """Build a default-wired ``AdvisorEngine``. Never raises.

    Parameters
    ----------
    personas:
        Personas to register. Defaults to ``[TipsPersona()]``.
    repository:
        An ``AdvisorRepository``. Defaults to a fresh ``InMemoryRepository``.
    adapters:
        Delivery adapters. Defaults to ``[FileMarkdownAdapter()]``.
    install_global:
        When True, also install the result as the process-global singleton.

    Returns
    -------
    AdvisorEngine | None
        The engine, or ``None`` if wiring failed (the global slot is left
        un-set on failure so ``emit_event_global`` stays a no-op).
    """
    try:
        engine = AdvisorEngine(
            personas=personas if personas is not None else [TipsPersona()],
            repository=repository if repository is not None else InMemoryRepository(),
            adapters=adapters if adapters is not None else [FileMarkdownAdapter()],
        )
        if install_global:
            set_engine(engine)
        return engine
    except Exception:
        # Wiring failure must not break the host product.
        return None


__all__ = [
    "set_engine",
    "get_engine",
    "emit_event_global",
    "build_engine",
]
