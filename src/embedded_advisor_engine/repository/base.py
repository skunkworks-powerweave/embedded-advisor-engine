"""AdvisorRepository ABC — backend-agnostic persistence for the advisor engine.

Two concrete implementations ship alongside this module:

  - ``InMemoryRepository`` / ``JsonFileRepository`` (dev) — pure-stdlib, single
    in-memory dict or a single JSON file. The default; needs no third-party deps.
  - ``PostgresRepository`` (prod) — optional, behind a seam (``psycopg`` import
    is lazy). Same method surface, RLS-friendly parameterised SQL.

The interface covers six concern areas:

  1. Suppression queries (6 methods) — feed the 6-layer suppression rules.
  2. Mutations (3 methods) — record what was shown / dismissed / mastered.
  3. Axis state (2 methods) — read/update per-tenant axis position.
  4. Snapshots (2 methods) — periodic per-tenant snapshots (e.g. a scorecard).
  5. Thresholds (2 methods) — operator-set per-metric thresholds.
  6. Pending events (1 method) — drain an external event queue (e.g. a cron
     producer feeding the engine).
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any, List, Optional


class AdvisorRepository(ABC):
    """Abstract persistence interface for the advisor engine."""

    # ── Suppression queries ───────────────────────────────────────────

    @abstractmethod
    def is_dismissed_permanently(self, tenant_id: str, content_key: str) -> bool:
        """Return True if the tenant has permanently dismissed ``content_key``."""

    @abstractmethod
    def last_shown_at(self, tenant_id: str, content_key: str) -> Optional[datetime]:
        """Return the timestamp of the most recent show for (tenant, content_key), or None."""

    @abstractmethod
    def count_shows(self, tenant_id: str, content_key: str) -> int:
        """Return total lifetime shows for (tenant, content_key)."""

    @abstractmethod
    def count_session_shows(self, tenant_id: str, persona: str) -> int:
        """Return shows in the *current* session for (tenant, persona)."""

    @abstractmethod
    def count_session_shows_all(self, tenant_id: str) -> int:
        """Return total shows in the current session across all personas."""

    @abstractmethod
    def count_mastery_signals(self, tenant_id: str, signal_id: str) -> int:
        """Return the mastery counter value for (tenant, signal_id)."""

    # ── Mutations ─────────────────────────────────────────────────────

    @abstractmethod
    def record_hint_shown(self, tenant_id: str, hint: Any) -> None:
        """Record that ``hint`` was shown to ``tenant_id`` in the current session."""

    @abstractmethod
    def record_dismissal(self, tenant_id: str, content_key: str, permanent: bool) -> None:
        """Mark ``content_key`` dismissed by ``tenant_id``. ``permanent=True`` silences forever."""

    @abstractmethod
    def increment_mastery_signal(self, tenant_id: str, signal_id: str) -> None:
        """Bump the mastery counter for (tenant, signal_id) by 1."""

    # ── Axis state ────────────────────────────────────────────────────

    @abstractmethod
    def get_axis_state(self, tenant_id: str) -> dict:
        """Return the tenant's current axis state as a dict (e.g. stage / maturity)."""

    @abstractmethod
    def update_axis_state(self, tenant_id: str, axis: str, value: Any) -> None:
        """Update a single axis (e.g. ``axis='stage', value='Active'``)."""

    # ── Snapshots ─────────────────────────────────────────────────────

    @abstractmethod
    def get_latest_snapshot(self, tenant_id: str) -> Optional[dict]:
        """Return the most recent periodic snapshot for the tenant, or None."""

    @abstractmethod
    def store_snapshot(self, tenant_id: str, snapshot: dict) -> None:
        """Persist a periodic per-tenant snapshot."""

    # ── Threshold settings ────────────────────────────────────────────

    @abstractmethod
    def get_threshold(self, tenant_id: str, metric_id: str) -> Optional[dict]:
        """Return operator-set thresholds for ``metric_id`` (low, high, target), or None."""

    @abstractmethod
    def set_threshold(
        self,
        tenant_id: str,
        metric_id: str,
        low: float,
        high: float,
        target: float,
    ) -> None:
        """Upsert operator-set thresholds for ``metric_id``."""

    # ── Pending event queue ───────────────────────────────────────────

    @abstractmethod
    def claim_pending_events(self, tenant_id: str, limit: int = 50) -> List[dict]:
        """Atomically claim up to ``limit`` unconsumed events for the tenant.

        Marks claimed rows consumed and returns them.
        """


__all__ = ["AdvisorRepository"]
