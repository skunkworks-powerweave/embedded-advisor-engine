# Forking this into your product

The engine is built to be embedded. You supply three things: your personas, your
delivery adapter(s), and (optionally) a persistence backend. Everything else is
already wired.

## 1. Emit events from your code paths

Use the bundled event dataclasses, or define your own. The engine routes on
`type(event)` + `event.kind`, so an event just needs a `tenant_id`, an
`occurred_at`, and a `kind`.

```python
from datetime import datetime
from embedded_advisor_engine import ActionEvent, emit_event_global

emit_event_global(ActionEvent(
    tenant_id=current_tenant, occurred_at=datetime.utcnow(),
    kind="task_completed", target="import",
))
```

`emit_event_global` is a no-op until you install an engine — so you can sprinkle
emits into hooks/handlers without guarding each call site.

## 2. Write your personas

A persona subscribes to `(category, kind)` tuples and implements `evaluate`,
returning `HintCandidate`s. Set per-hint suppression knobs (`cooldown`,
`max_shows`, `session_volume_cap`, `mastery_signal`) to control how often it can
fire.

```python
from datetime import timedelta
from embedded_advisor_engine import AdvisorPersona, HintCandidate

class OnboardingCoach(AdvisorPersona):
    voice = "coworker"          # "butler" | "coworker" | "copilot"
    priority = 2                # lower = higher priority when several fire

    @property
    def subscriptions(self):
        return [("session", "session_start"), ("workflow", "stage_completed")]

    def evaluate(self, event, axis_state, repository):
        if axis_state.get("stage") != "New":
            return []
        return [HintCandidate(
            content_key="onboarding.first_step",
            persona="onboarding", voice=self.voice,
            title="Welcome", body="Start here: connect your first data source.",
            cooldown=timedelta(days=7), max_shows=2, session_volume_cap=1,
            mastery_signal="onboarding_complete",   # suppresses once mastered
        )]
```

Keep each persona's `evaluate` self-contained — the engine isolates failures, so
a bug in one persona won't take down the others, but a persona that returns junk
will still emit junk. Gate on axis position via `self.axis_gate_passes({"stage":
["New"]}, axis_state)`.

## 3. Choose a delivery adapter

`FileMarkdownAdapter` is the reference. Your product almost certainly wants its
own — an HTTP push, a websocket frame, a notification row:

```python
from embedded_advisor_engine import AdvisorAdapter

class WebSocketAdapter(AdvisorAdapter):
    def __init__(self, hub): self.hub = hub
    def deliver(self, hint, tenant_id):
        self.hub.publish(tenant_id, {"title": hint.title, "body": hint.body})
```

The engine isolates adapters, so registering a flaky one can't block the others.

## 4. Choose a persistence backend

The default `InMemoryRepository` keeps state in process; `JsonFileRepository`
persists it to one file. For production scale, implement `AdvisorRepository`
against your store, or use the optional `PostgresRepository`:

```python
# pip install -e ".[postgres]"
from embedded_advisor_engine.repository.postgres import PostgresRepository

# `db` is any object with a `connection()` context manager yielding a
# DB-API-2.0 connection (psycopg, etc.). The repo imports no driver itself.
repo = PostgresRepository(db, current_session_id=session_id)
```

The session id is what powers the per-session suppression caps (Layers 5–6);
pass it so "this session" counters are correct.

## 5. Wire it up

```python
from embedded_advisor_engine import AdvisorEngine, set_engine

engine = AdvisorEngine(
    personas=[OnboardingCoach(), ...],
    repository=repo,
    adapters=[WebSocketAdapter(hub)],
    global_volume_cap=3,        # max hints delivered per turn
)
set_engine(engine)             # now emit_event_global routes through it
```

## What NOT to change

- Don't add a delivery path that skips `SuppressionRules` — "every hint passes
  the gate" is the point of the whole library.
- Don't reorder the suppression layers without understanding first-match-wins
  (dismissal must precede cooldown; the `repeat_for_emphasis` bypass must apply
  to *only* the lifetime show-cap layer, never to cooldown).
- Don't make `evaluate` do I/O that can hang — it's on the emit hot path. Read
  what you need from the injected `repository` and return quickly.
