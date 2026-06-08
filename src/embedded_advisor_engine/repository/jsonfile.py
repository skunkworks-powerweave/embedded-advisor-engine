"""In-memory + JSON-file repositories — the default, dependency-free backends.

``InMemoryRepository`` holds all advisor state in a single nested dict — ideal
for tests, demos, and short-lived processes. ``JsonFileRepository`` extends it
to persist that dict to one JSON file (load on init, write on every mutation) —
suitable for dev / single-tenant operator mode where workspace files don't see
contention.

Both are pure stdlib and run on Python 3.9 with no third-party deps. Production
deployments use ``PostgresRepository`` (optional, behind a seam) instead.

State schema::

    {
      "tenants": {
        "<tenant_id>": {
          "axis_state": {...},
          "shows": [{persona, content_key, session_id, shown_at,
                     dismissed_at, dismissed_permanently, payload}, ...],
          "mastery": {"<signal_id>": {"count", "first_at", "last_at"}},
          "snapshots": [{...}, ...],
          "thresholds": {"<metric_id>": {low_threshold, high_threshold,
                                         target_value, set_at,
                                         last_revised_at, revision_source}},
          "pending_events": [{...}, ...]
        }
      }
    }

The constructor accepts a ``current_session_id`` so session-scoped queries
(``count_session_shows``) can isolate the running session from history.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, List, Optional

from embedded_advisor_engine.repository.base import AdvisorRepository

# Default axis values when a tenant first enters the system. Generic by design;
# a fork supplies its own via ``update_axis_state`` or a subclass override.
_DEFAULT_AXIS_STATE = {
    "stage": "New",
    "maturity": "Pre-Mature",
    "signals_passing": 0,
    "last_recomputed_at": None,
}


def _now_iso() -> str:
    """UTC timestamp in ISO-8601 (matches a Postgres TIMESTAMPTZ representation)."""
    return datetime.now(timezone.utc).isoformat()


def _parse_iso(s: Optional[str]) -> Optional[datetime]:
    """Parse ISO-8601 back into a timezone-aware datetime; tolerant of None."""
    if not s:
        return None
    return datetime.fromisoformat(s)


def _hint_attr(hint: Any, name: str, default: Any = None) -> Any:
    """Duck-typed accessor: works for dataclasses, namespaces, objects, dicts."""
    if isinstance(hint, dict):
        return hint.get(name, default)
    return getattr(hint, name, default)


class InMemoryRepository(AdvisorRepository):
    """Pure in-memory advisor state. No I/O, no third-party deps.

    ``_save()`` is a no-op here; ``JsonFileRepository`` overrides it to persist.
    """

    def __init__(self, current_session_id: Optional[str] = None) -> None:
        self.current_session_id: Optional[str] = current_session_id
        self._state: dict = {"tenants": {}}

    # ── Persistence hook (overridden by JsonFileRepository) ────────────

    def _save(self) -> None:
        """No-op in memory; subclasses persist here."""

    def _tenant(self, tenant_id: str) -> dict:
        """Return (creating if needed) the per-tenant block."""
        tenants = self._state.setdefault("tenants", {})
        block = tenants.get(tenant_id)
        if block is None:
            block = {
                "axis_state": dict(_DEFAULT_AXIS_STATE),
                "shows": [],
                "mastery": {},
                "snapshots": [],
                "thresholds": {},
                "pending_events": [],
            }
            tenants[tenant_id] = block
        else:
            # Backfill keys for tenants persisted before a schema field was added.
            block.setdefault("axis_state", dict(_DEFAULT_AXIS_STATE))
            block.setdefault("shows", [])
            block.setdefault("mastery", {})
            block.setdefault("snapshots", [])
            block.setdefault("thresholds", {})
            block.setdefault("pending_events", [])
        return block

    # ── Suppression queries ───────────────────────────────────────────

    def is_dismissed_permanently(self, tenant_id: str, content_key: str) -> bool:
        block = self._tenant(tenant_id)
        for show in block["shows"]:
            if show.get("content_key") == content_key and show.get("dismissed_permanently"):
                return True
        return False

    def last_shown_at(self, tenant_id: str, content_key: str) -> Optional[datetime]:
        block = self._tenant(tenant_id)
        timestamps = [
            show.get("shown_at")
            for show in block["shows"]
            if show.get("content_key") == content_key and show.get("shown_at")
        ]
        if not timestamps:
            return None
        return _parse_iso(max(timestamps))

    def count_shows(self, tenant_id: str, content_key: str) -> int:
        block = self._tenant(tenant_id)
        return sum(1 for s in block["shows"] if s.get("content_key") == content_key)

    def count_session_shows(self, tenant_id: str, persona: str) -> int:
        if self.current_session_id is None:
            return 0
        block = self._tenant(tenant_id)
        return sum(
            1
            for s in block["shows"]
            if s.get("persona") == persona
            and s.get("session_id") == self.current_session_id
        )

    def count_session_shows_all(self, tenant_id: str) -> int:
        if self.current_session_id is None:
            return 0
        block = self._tenant(tenant_id)
        return sum(
            1 for s in block["shows"] if s.get("session_id") == self.current_session_id
        )

    def count_mastery_signals(self, tenant_id: str, signal_id: str) -> int:
        block = self._tenant(tenant_id)
        entry = block["mastery"].get(signal_id)
        if not entry:
            return 0
        return int(entry.get("count", 0))

    # ── Mutations ─────────────────────────────────────────────────────

    def record_hint_shown(self, tenant_id: str, hint: Any) -> None:
        block = self._tenant(tenant_id)
        block["shows"].append({
            "persona": _hint_attr(hint, "persona", ""),
            "content_key": _hint_attr(hint, "content_key", ""),
            "session_id": self.current_session_id,
            "shown_at": _now_iso(),
            "dismissed_at": None,
            "dismissed_permanently": False,
            "payload": _hint_attr(hint, "payload", {}) or {},
        })
        self._save()

    def record_dismissal(self, tenant_id: str, content_key: str, permanent: bool) -> None:
        block = self._tenant(tenant_id)
        # Find the most recently-shown entry for this content_key.
        target = None
        target_idx = -1
        for idx, show in enumerate(block["shows"]):
            if show.get("content_key") != content_key:
                continue
            shown_at = show.get("shown_at") or ""
            if target is None or shown_at >= (target.get("shown_at") or ""):
                target = show
                target_idx = idx
        if target is None:
            # No prior show: synthesize a dismissal-only entry so suppression works.
            block["shows"].append({
                "persona": "",
                "content_key": content_key,
                "session_id": self.current_session_id,
                "shown_at": _now_iso(),
                "dismissed_at": _now_iso(),
                "dismissed_permanently": bool(permanent),
                "payload": {},
            })
        else:
            block["shows"][target_idx]["dismissed_at"] = _now_iso()
            block["shows"][target_idx]["dismissed_permanently"] = bool(permanent)
        self._save()

    def increment_mastery_signal(self, tenant_id: str, signal_id: str) -> None:
        block = self._tenant(tenant_id)
        now = _now_iso()
        entry = block["mastery"].get(signal_id)
        if entry is None:
            block["mastery"][signal_id] = {"count": 1, "first_at": now, "last_at": now}
        else:
            entry["count"] = int(entry.get("count", 0)) + 1
            entry["last_at"] = now
            entry.setdefault("first_at", now)
        self._save()

    # ── Axis state ────────────────────────────────────────────────────

    def get_axis_state(self, tenant_id: str) -> dict:
        block = self._tenant(tenant_id)
        # Return a copy merged with defaults so missing keys don't surprise callers.
        merged = dict(_DEFAULT_AXIS_STATE)
        merged.update(block.get("axis_state", {}))
        return merged

    def update_axis_state(self, tenant_id: str, axis: str, value: Any) -> None:
        block = self._tenant(tenant_id)
        axis_state = block.setdefault("axis_state", dict(_DEFAULT_AXIS_STATE))
        axis_state[axis] = value
        axis_state["last_recomputed_at"] = _now_iso()
        self._save()

    # ── Snapshots ─────────────────────────────────────────────────────

    def get_latest_snapshot(self, tenant_id: str) -> Optional[dict]:
        block = self._tenant(tenant_id)
        cards = block.get("snapshots", [])
        if not cards:
            return None
        return cards[-1]

    def store_snapshot(self, tenant_id: str, snapshot: dict) -> None:
        block = self._tenant(tenant_id)
        block.setdefault("snapshots", []).append(snapshot)
        self._save()

    # ── Threshold settings ────────────────────────────────────────────

    def get_threshold(self, tenant_id: str, metric_id: str) -> Optional[dict]:
        block = self._tenant(tenant_id)
        return block.get("thresholds", {}).get(metric_id)

    def set_threshold(
        self,
        tenant_id: str,
        metric_id: str,
        low: float,
        high: float,
        target: float,
        revision_source: str = "operator",
    ) -> None:
        block = self._tenant(tenant_id)
        thresholds = block.setdefault("thresholds", {})
        now = _now_iso()
        existing = thresholds.get(metric_id)
        set_at = existing.get("set_at") if existing else now
        thresholds[metric_id] = {
            "low_threshold": float(low),
            "high_threshold": float(high),
            "target_value": float(target),
            "set_at": set_at,
            "last_revised_at": now,
            "revision_source": revision_source,
        }
        self._save()

    # ── Pending events ────────────────────────────────────────────────

    def claim_pending_events(self, tenant_id: str, limit: int = 50) -> List[dict]:
        block = self._tenant(tenant_id)
        queue = block.setdefault("pending_events", [])
        if not queue or limit <= 0:
            return []
        claimed = queue[:limit]
        block["pending_events"] = queue[limit:]
        self._save()
        return claimed

    # ── Test/seed helper (not part of the ABC) ─────────────────────────

    def enqueue_pending_event(self, tenant_id: str, event: dict) -> None:
        """Append an event to the tenant's pending-event queue (test/seed helper)."""
        block = self._tenant(tenant_id)
        block.setdefault("pending_events", []).append(event)
        self._save()


_DEFAULT_STATE_PATH = Path("advisor_state.json")


class JsonFileRepository(InMemoryRepository):
    """Single-JSON-file backend: ``InMemoryRepository`` that persists to disk."""

    def __init__(
        self,
        state_path: Optional[Path] = None,
        current_session_id: Optional[str] = None,
    ) -> None:
        super().__init__(current_session_id=current_session_id)
        self.state_path: Path = Path(state_path) if state_path else _DEFAULT_STATE_PATH
        self._load()

    def _load(self) -> None:
        """Load state from disk, or create an empty file if absent."""
        if self.state_path.exists():
            try:
                raw = self.state_path.read_text(encoding="utf-8")
                self._state = json.loads(raw) if raw.strip() else {"tenants": {}}
            except (json.JSONDecodeError, OSError):
                # Corrupt file — start fresh; persist the reset so future loads succeed.
                self._state = {"tenants": {}}
                self._save()
        else:
            self._state = {"tenants": {}}
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            self._save()
        # Ensure top-level shape is correct.
        self._state.setdefault("tenants", {})

    def _save(self) -> None:
        """Persist state to disk synchronously."""
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(
            json.dumps(self._state, indent=2, sort_keys=False),
            encoding="utf-8",
        )


__all__ = ["InMemoryRepository", "JsonFileRepository"]
