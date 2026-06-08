"""Minimal, runnable end-to-end demo of the in-app advisor engine.

    python examples/minimal/quickstart.py

Shows: an event routing to a subscribed persona and delivering a hint, the
6-layer suppression model withholding a repeat (max-shows + permanent dismissal),
a persona that raises being isolated from the rest, and the file-markdown
delivery channel — all in-process, no third-party dependencies.
"""
from __future__ import annotations

import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import List

from embedded_advisor_engine import (
    ActionEvent,
    AdvisorEngine,
    AdvisorPersona,
    FileMarkdownAdapter,
    HintCandidate,
    InMemoryRepository,
    SessionEvent,
    TipsPersona,
)


class _BrokenPersona(AdvisorPersona):
    """A persona whose evaluate() always raises — must not poison the engine."""

    voice = "butler"
    priority = 2

    @property
    def subscriptions(self):
        return [("session", "session_start")]

    def evaluate(self, event, axis_state, repository):
        raise RuntimeError("this persona is broken — and that's fine")


def main() -> None:
    d = Path(tempfile.mkdtemp())
    inject = d / "advisor_chat_inject.md"

    repo = InMemoryRepository(current_session_id="session-1")
    engine = AdvisorEngine(
        personas=[TipsPersona(), _BrokenPersona()],
        repository=repo,
        adapters=[FileMarkdownAdapter(inject_path=inject)],
    )

    ev = SessionEvent(tenant_id="tenant-A", occurred_at=datetime(2026, 1, 1), kind="session_start")

    r1 = engine.emit_event(ev)
    print(f"1. session_start     -> delivered {[h.content_key for h in r1]} (broken persona isolated)")

    # Second identical turn: the Tips welcome has max_shows=2, so it can show
    # once more — but a permanent dismissal silences it for good.
    repo.record_dismissal("tenant-A", "tips.stage.New", permanent=True)
    r2 = engine.emit_event(ev)
    print(f"2. after dismissal   -> delivered {[h.content_key for h in r2]} (Layer 1 suppression)")

    # A fresh tenant completes an action -> the same persona emits a *pairing*
    # nudge (tenant-A already hit its per-session cap, so we use tenant-B to
    # show the pairing path firing cleanly).
    action = ActionEvent(
        tenant_id="tenant-B", occurred_at=datetime(2026, 1, 1),
        kind="task_completed", target="import",
    )
    r3 = engine.emit_event(action)
    print(f"3. task_completed    -> delivered {[h.content_key for h in r3]} (feature pairing)")

    shown = repo.count_shows("tenant-B", "tips.pair.import->search")
    print(f"4. show recorded     -> count_shows(tenant-B, import->search) = {shown}")

    block = inject.read_text(encoding="utf-8").strip().splitlines()
    print(f"5. markdown channel  -> wrote {len(block)} lines; first hint title: "
          f"{next((l for l in block if l.startswith('###')), '(none)')!r}")


if __name__ == "__main__":
    main()
