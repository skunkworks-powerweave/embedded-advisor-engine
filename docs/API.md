# API reference

```python
from embedded_advisor_engine import (
    AdvisorEngine, emit_event, GLOBAL_VOLUME_CAP,
    AdvisorPersona, HintCandidate,
    SuppressionRules, SuppressionDecision,
    AdvisorRepository, InMemoryRepository, JsonFileRepository,
    AdvisorAdapter, FileMarkdownAdapter,
    TipsPersona,
    LifecycleEvent, ActionEvent, WorkflowEvent,
    DataConditionEvent, SessionEvent, SchemaEvent, make_dedup_key,
    build_engine, set_engine, get_engine, emit_event_global,
)
```

## `AdvisorEngine`

```python
AdvisorEngine(
    personas: list[AdvisorPersona],
    repository: AdvisorRepository,
    adapters: list[AdvisorAdapter],
    suppression: SuppressionRules | None = None,   # defaults to SuppressionRules(repository)
    global_volume_cap: int = GLOBAL_VOLUME_CAP,     # default 3
)
```

### `emit_event(event) -> list[HintCandidate]`

Runs one event through the full pipeline (route → evaluate → suppress → rank →
cap → deliver → record) and returns the delivered hints. Returns `[]` when the
event type is unknown, no persona subscribes, or every candidate is suppressed.
Never raises: persona failures, adapter failures, suppression errors, and
persistence errors are each contained.

### `persona_names() -> list[str]`

The registered persona class names, ordered by priority.

`GLOBAL_VOLUME_CAP` is the module default (`3`) for the per-turn cap.

## `SuppressionRules`

```python
SuppressionRules(repository)
SuppressionRules.GLOBAL_SESSION_CAP  # int, default 3 — override in a subclass

should_suppress(tenant_id, persona, content_key, hint: HintCandidate) -> SuppressionDecision
```

Runs the six layers in order, returning the first to fire:

| Layer | Reason code | Fires when |
|-------|-------------|------------|
| 1 | `user_dismissed_permanently` | `repo.is_dismissed_permanently` is True |
| 2 | `mastery_reached_<n>` | `hint.mastery_signal` set and `repo.count_mastery_signals >= hint.mastery_threshold` |
| 3 | `in_cooldown` | `now - repo.last_shown_at < hint.cooldown` |
| 3.5 | *(bypass)* | `hint.repeat_for_emphasis` True ⇒ skip Layer 4 (Layer 3 still applies) |
| 4 | `max_shows_<n>` | `repo.count_shows >= hint.max_shows` |
| 5 | `persona_session_cap` | `repo.count_session_shows >= hint.session_volume_cap` |
| 6 | `global_session_cap` | `repo.count_session_shows_all >= GLOBAL_SESSION_CAP` |

`SuppressionDecision(suppress: bool, reason: str)` — `reason == "ok"` when not
suppressed.

## `AdvisorPersona` (ABC) + `HintCandidate`

A persona declares `voice` (`"butler" | "coworker" | "copilot"`), `priority`
(int, lower = higher), a `subscriptions` property (`list[(category, kind)]`), and
implements `evaluate(event, axis_state, repository) -> list[HintCandidate]`.
Helper: `axis_gate_passes(gate, axis_state) -> bool`.

`HintCandidate` fields: `content_key`, `persona`, `voice`, `body` (required);
`title`, `cooldown` (`timedelta`), `max_shows`, `session_volume_cap`,
`mastery_signal`, `mastery_threshold`, `references`, `external_sources`,
`metadata`, the four tag fields (`scope` / `signal_type` / `attribution` /
`uncertainty`), and `repeat_for_emphasis`.

`TipsPersona` is a bundled example persona (subscribes to session_start +
task_completed; exposes a `hint_keys` list for tests).

## `AdvisorAdapter` (ABC) + `FileMarkdownAdapter`

`deliver(hint: HintCandidate, tenant_id: str) -> None` is the only method.
`FileMarkdownAdapter(inject_path=None)` appends a markdown block (title + body +
optional references/sources + a generic tag footer) to a file.

## `AdvisorRepository` (ABC) + backends

Sixteen methods across six areas: suppression queries (6), mutations (3), axis
state (2), snapshots (2), thresholds (2), and a pending-event queue (1). See the
ABC docstring for signatures.

- `InMemoryRepository(current_session_id=None)` — pure in-memory; `_save()` is a
  no-op. Also exposes `enqueue_pending_event` for tests/seeding.
- `JsonFileRepository(state_path=None, current_session_id=None)` — persists the
  same dict to one JSON file (load on init, write on mutation; tolerates a
  corrupt file by resetting).
- `PostgresRepository(db_persistence, current_session_id=None)` — optional;
  imports no DB driver. `db_persistence` must expose a `connection()` context
  manager yielding a DB-API-2.0 connection. `update_axis_state` whitelists the
  axis column name to defeat injection.

## Events + axes

Six dataclasses (`LifecycleEvent`, `ActionEvent`, `WorkflowEvent`,
`DataConditionEvent`, `SessionEvent`, `SchemaEvent`) each carry `tenant_id`,
`occurred_at`, `user_id`, `dedup_key`, and a category-specific `kind`. The
`*Kind` vocabularies are generic examples — extend or replace per domain.
`make_dedup_key(tenant_id, kind, target, occurred_at)` gives a minute-floored
SHA-256 for idempotent rapid re-emits.

`axes`: `derive_stage(state, ladder=EXAMPLE_STAGE_LADDER, default=...)`,
`count_signals_passing(metrics, thresholds=EXAMPLE_THRESHOLDS)`,
`derive_maturity(signals_passing, bands=EXAMPLE_MATURITY_BANDS)` — all
data-driven; pass your own ladder/thresholds/bands.

## Bootstrap / singleton

- `build_engine(personas=None, repository=None, adapters=None, *, install_global=False)`
  — default-wires `TipsPersona` + `InMemoryRepository` + `FileMarkdownAdapter`;
  overridable; never raises (returns `None` on wiring failure).
- `set_engine(engine)` / `get_engine()` — manage the process-global singleton.
- `emit_event_global(event)` — emit through the global engine, or `[]` (no-op)
  if none is installed; never raises.
