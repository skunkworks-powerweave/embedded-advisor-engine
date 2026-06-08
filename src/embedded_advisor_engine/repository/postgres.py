"""PostgresRepository — optional production backend (behind an injectable seam).

Implements every method of ``AdvisorRepository`` against six generic advisor
tables (names are illustrative; adapt the DDL to your schema):

  1. ``advisor_axis_state``        — per-tenant axis cursor
  2. ``advisor_hint_shows``        — show / dismiss history
  3. ``advisor_mastery_signals``   — mastery counters
  4. ``advisor_snapshots``         — periodic per-tenant snapshots
  5. ``advisor_thresholds``        — operator-set per-metric thresholds
  6. ``advisor_event_queue``       — external producer's emissions to drain

**The seam:** this module imports *no* database driver. The caller injects a
``db`` object exposing a ``connection()`` context manager that yields a
DB-API-2.0 connection (psycopg, sqlite3, a fake, …). That keeps
``import embedded_advisor_engine`` dependency-free on bare Python 3.9 — only
code that actually constructs a ``PostgresRepository`` needs a live driver.

Each method goes through ``db.connection()`` so any implicit per-connection
setup (e.g. ``SET LOCAL`` for row-level tenant isolation) fires. SQL is
parameterised — every value reaches the database through ``%s`` placeholders,
never string interpolation. The single interpolated identifier
(``update_axis_state``'s column) is whitelisted first.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any, List, Optional

from embedded_advisor_engine.repository.base import AdvisorRepository

# Whitelist of axis columns ``update_axis_state`` is allowed to write. Any other
# value raises ValueError so we never substitute an attacker-controlled column
# name into the UPDATE clause.
_ALLOWED_AXES = {"stage", "maturity", "signals_passing"}


def _row_to_dict(cur, row) -> Optional[dict]:
    """Zip ``cur.description`` with ``row`` into a column->value dict.

    Returns ``None`` when ``row`` is ``None``. When ``cur.description`` is empty
    (defensive) returns the row tuple positionally as ``{"_row": row}``.
    """
    if row is None:
        return None
    cols = [d[0] for d in cur.description] if cur.description else []
    if not cols:
        return {"_row": row}
    return dict(zip(cols, row))


class PostgresRepository(AdvisorRepository):
    """Production advisor persistence backed by a SQL database.

    Parameters
    ----------
    db_persistence:
        Any object exposing a ``connection()`` context manager that yields a
        DB-API-2.0 connection. Tests inject a fake here.
    current_session_id:
        Optional session id. Drives session-scoped show counters (Layers 5/6 of
        the suppression model). When ``None``, session-scoped queries match on
        ``session_id IS NULL``.
    """

    def __init__(self, db_persistence, current_session_id: Optional[str] = None) -> None:
        self.db = db_persistence
        self.current_session_id = current_session_id

    # ── Suppression queries ───────────────────────────────────────────

    def is_dismissed_permanently(self, tenant_id: str, content_key: str) -> bool:
        sql = (
            "SELECT 1 FROM advisor_hint_shows "
            "WHERE tenant_id = %s AND content_key = %s "
            "AND dismissed_permanently = TRUE LIMIT 1"
        )
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (tenant_id, content_key))
                return cur.fetchone() is not None

    def last_shown_at(self, tenant_id: str, content_key: str) -> Optional[datetime]:
        sql = (
            "SELECT max(shown_at) FROM advisor_hint_shows "
            "WHERE tenant_id = %s AND content_key = %s"
        )
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (tenant_id, content_key))
                row = cur.fetchone()
                if row is None:
                    return None
                return row[0]

    def count_shows(self, tenant_id: str, content_key: str) -> int:
        sql = (
            "SELECT count(*) FROM advisor_hint_shows "
            "WHERE tenant_id = %s AND content_key = %s"
        )
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (tenant_id, content_key))
                row = cur.fetchone()
                return int(row[0]) if row and row[0] is not None else 0

    def count_session_shows(self, tenant_id: str, persona: str) -> int:
        if not self.current_session_id:
            sql = (
                "SELECT count(*) FROM advisor_hint_shows "
                "WHERE tenant_id = %s AND persona = %s AND session_id IS NULL"
            )
            params: tuple = (tenant_id, persona)
        else:
            sql = (
                "SELECT count(*) FROM advisor_hint_shows "
                "WHERE tenant_id = %s AND persona = %s AND session_id = %s"
            )
            params = (tenant_id, persona, self.current_session_id)
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                row = cur.fetchone()
                return int(row[0]) if row and row[0] is not None else 0

    def count_session_shows_all(self, tenant_id: str) -> int:
        if not self.current_session_id:
            sql = (
                "SELECT count(*) FROM advisor_hint_shows "
                "WHERE tenant_id = %s AND session_id IS NULL"
            )
            params: tuple = (tenant_id,)
        else:
            sql = (
                "SELECT count(*) FROM advisor_hint_shows "
                "WHERE tenant_id = %s AND session_id = %s"
            )
            params = (tenant_id, self.current_session_id)
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                row = cur.fetchone()
                return int(row[0]) if row and row[0] is not None else 0

    def count_mastery_signals(self, tenant_id: str, signal_id: str) -> int:
        sql = (
            "SELECT count FROM advisor_mastery_signals "
            "WHERE tenant_id = %s AND signal_id = %s"
        )
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (tenant_id, signal_id))
                row = cur.fetchone()
                return int(row[0]) if row and row[0] is not None else 0

    # ── Mutations ─────────────────────────────────────────────────────

    def record_hint_shown(self, tenant_id: str, hint: Any) -> None:
        """Insert into ``advisor_hint_shows``.

        ``hint`` is duck-typed — we read ``content_key`` and ``persona`` and
        optionally ``payload``. ON CONFLICT on (tenant_id, content_key,
        session_id) is a no-op so re-emitting the same hint within one session
        never duplicates a row.
        """
        content_key = getattr(hint, "content_key", None)
        persona = getattr(hint, "persona", None)
        payload = getattr(hint, "payload", None)
        if isinstance(payload, (dict, list)):
            payload = json.dumps(payload)

        sql = (
            "INSERT INTO advisor_hint_shows ("
            "    tenant_id, persona, content_key, session_id, payload"
            ") VALUES (%s, %s, %s, %s, %s::jsonb) "
            "ON CONFLICT (tenant_id, content_key, session_id) DO NOTHING"
        )
        params = (tenant_id, persona, content_key, self.current_session_id, payload)
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)

    def record_dismissal(self, tenant_id: str, content_key: str, permanent: bool) -> None:
        """Mark the most recent show row as dismissed.

        Updates only the latest row for (tenant, content_key) — earlier history
        is preserved for analytics. ``permanent=True`` silences the hint forever
        (Layer 1 of the suppression model).
        """
        sql = (
            "UPDATE advisor_hint_shows "
            "SET dismissed_at = NOW(), dismissed_permanently = %s "
            "WHERE show_id = ("
            "    SELECT show_id FROM advisor_hint_shows "
            "    WHERE tenant_id = %s AND content_key = %s "
            "    ORDER BY shown_at DESC LIMIT 1"
            ")"
        )
        params = (permanent, tenant_id, content_key)
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)

    def increment_mastery_signal(self, tenant_id: str, signal_id: str) -> None:
        sql = (
            "INSERT INTO advisor_mastery_signals ("
            "    tenant_id, signal_id, count, first_at, last_at"
            ") VALUES (%s, %s, 1, NOW(), NOW()) "
            "ON CONFLICT (tenant_id, signal_id) DO UPDATE SET "
            "    count = advisor_mastery_signals.count + 1, "
            "    last_at = NOW()"
        )
        params = (tenant_id, signal_id)
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)

    # ── Axis state ────────────────────────────────────────────────────

    def get_axis_state(self, tenant_id: str) -> dict:
        """Return the tenant's current axis state, defaulting when missing."""
        defaults = {"stage": "New", "maturity": "Pre-Mature", "signals_passing": 0}
        sql = (
            "SELECT stage, maturity, signals_passing "
            "FROM advisor_axis_state WHERE tenant_id = %s"
        )
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (tenant_id,))
                row = cur.fetchone()
                if row is None:
                    return defaults
                state = _row_to_dict(cur, row)
                if state is None:
                    return defaults
                merged = dict(defaults)
                merged.update({k: v for k, v in state.items() if v is not None})
                return merged

    def update_axis_state(self, tenant_id: str, axis: str, value: Any) -> None:
        """Upsert a single axis column.

        ``axis`` is whitelisted to defeat SQL injection — the column name is
        interpolated only after passing the whitelist check.
        """
        if axis not in _ALLOWED_AXES:
            raise ValueError(
                f"Refusing to update unknown axis {axis!r}. "
                f"Allowed: {sorted(_ALLOWED_AXES)}"
            )
        # column name is whitelisted above — safe to interpolate
        sql = (
            f"INSERT INTO advisor_axis_state (tenant_id, {axis}, updated_at) "
            f"VALUES (%s, %s, NOW()) "
            f"ON CONFLICT (tenant_id) DO UPDATE SET "
            f"    {axis} = EXCLUDED.{axis}, updated_at = NOW()"
        )
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (tenant_id, value))

    # ── Snapshots ─────────────────────────────────────────────────────

    def get_latest_snapshot(self, tenant_id: str) -> Optional[dict]:
        sql = (
            "SELECT * FROM advisor_snapshots "
            "WHERE tenant_id = %s "
            "ORDER BY computed_at DESC LIMIT 1"
        )
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (tenant_id,))
                row = cur.fetchone()
                return _row_to_dict(cur, row)

    def store_snapshot(self, tenant_id: str, snapshot: dict) -> None:
        raw_payload = snapshot.get("raw_payload")
        if isinstance(raw_payload, (dict, list)):
            raw_payload = json.dumps(raw_payload)

        sql = (
            "INSERT INTO advisor_snapshots ("
            "    tenant_id, computed_at, maturity, signals_passing, raw_payload, "
            "    next_snapshot_due"
            ") VALUES (%s, COALESCE(%s, NOW()), %s, %s, %s::jsonb, %s)"
        )
        params = (
            tenant_id,
            snapshot.get("computed_at"),
            snapshot.get("maturity"),
            snapshot.get("signals_passing"),
            raw_payload,
            snapshot.get("next_snapshot_due"),
        )
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)

    # ── Threshold settings ────────────────────────────────────────────

    def get_threshold(self, tenant_id: str, metric_id: str) -> Optional[dict]:
        sql = (
            "SELECT low_threshold, high_threshold, target_value, "
            "       set_at, last_revised_at, revision_source, notes "
            "FROM advisor_thresholds "
            "WHERE tenant_id = %s AND metric_id = %s"
        )
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (tenant_id, metric_id))
                row = cur.fetchone()
                return _row_to_dict(cur, row)

    def set_threshold(
        self,
        tenant_id: str,
        metric_id: str,
        low: float,
        high: float,
        target: float,
    ) -> None:
        sql = (
            "INSERT INTO advisor_thresholds ("
            "    tenant_id, metric_id, low_threshold, high_threshold, "
            "    target_value, set_at, last_revised_at"
            ") VALUES (%s, %s, %s, %s, %s, NOW(), NOW()) "
            "ON CONFLICT (tenant_id, metric_id) DO UPDATE SET "
            "    low_threshold = EXCLUDED.low_threshold, "
            "    high_threshold = EXCLUDED.high_threshold, "
            "    target_value = EXCLUDED.target_value, "
            "    last_revised_at = NOW()"
        )
        params = (tenant_id, metric_id, low, high, target)
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)

    # ── Pending event queue ───────────────────────────────────────────

    def claim_pending_events(self, tenant_id: str, limit: int = 50) -> List[dict]:
        """Atomically claim up to ``limit`` unconsumed events.

        Uses ``FOR UPDATE SKIP LOCKED`` via a CTE so two workers never grab the
        same row, then marks them consumed and returns the rows in one round-trip.
        """
        sql = (
            "WITH claimed AS ("
            "    SELECT event_id FROM advisor_event_queue "
            "    WHERE tenant_id = %s AND consumed_at IS NULL "
            "    ORDER BY emitted_at ASC "
            "    FOR UPDATE SKIP LOCKED "
            "    LIMIT %s"
            ") "
            "UPDATE advisor_event_queue q "
            "SET consumed_at = NOW() "
            "FROM claimed "
            "WHERE q.event_id = claimed.event_id "
            "RETURNING q.event_id, q.tenant_id, q.category, q.kind, "
            "          q.pattern_id, q.dedup_key, q.payload, q.emitted_at"
        )
        params = (tenant_id, int(limit))
        with self.db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                rows = cur.fetchall() or []
                if not rows:
                    return []
                cols = [d[0] for d in cur.description] if cur.description else []
                return [dict(zip(cols, row)) for row in rows]


__all__ = ["PostgresRepository"]
