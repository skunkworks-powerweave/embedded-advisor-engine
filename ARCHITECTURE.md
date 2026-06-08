# Architecture

`embedded-advisor-engine` is a small pipeline (`engine.py`) over four pluggable
surfaces: **events** (what happened), **personas** (what to say), **suppression**
(whether to say it), and **adapters + repository** (how to say it and what to
remember). The novel part is the pipeline order — and that the suppression gate
is structural, not optional.

## Module map

| Module | Responsibility |
|--------|----------------|
| `embedded_advisor_engine/engine.py` | `AdvisorEngine` — route → evaluate (isolated) → suppress → rank → cap → deliver → record. The hot path. |
| `embedded_advisor_engine/suppression.py` | `SuppressionRules` (the 6-layer, first-match-wins model) + `SuppressionDecision` + the suppression-side `HintCandidate`. |
| `embedded_advisor_engine/events.py` | The six event dataclasses (`LifecycleEvent`, `ActionEvent`, `WorkflowEvent`, `DataConditionEvent`, `SessionEvent`, `SchemaEvent`) + `make_dedup_key`. Generic vocabularies; extend per domain. |
| `embedded_advisor_engine/axes.py` | Multi-axis derivation: `derive_stage` (ordered predicate ladder), `count_signals_passing` / `derive_maturity` (threshold table). Data-driven; generic examples bundled. |
| `embedded_advisor_engine/personas/base.py` | `AdvisorPersona` ABC + `HintCandidate` (the persona-facing one) + `VALID_VOICES`. |
| `embedded_advisor_engine/personas/tips_persona.py` | `TipsPersona` — the bundled example persona (template registry + `evaluate`). |
| `embedded_advisor_engine/adapters/base.py` | `AdvisorAdapter` ABC (one method: `deliver`). |
| `embedded_advisor_engine/adapters/file_markdown.py` | `FileMarkdownAdapter` — the reference delivery channel + inline tag-footer renderer. |
| `embedded_advisor_engine/repository/base.py` | `AdvisorRepository` ABC (16 methods across 6 concern areas). |
| `embedded_advisor_engine/repository/jsonfile.py` | `InMemoryRepository` (default) + `JsonFileRepository` (persists to one JSON file). Pure stdlib. |
| `embedded_advisor_engine/repository/postgres.py` | `PostgresRepository` — optional SQL backend behind a connection seam (imports no driver). |
| `embedded_advisor_engine/bootstrap.py` | `build_engine` default wiring + the process-global singleton (`set_engine` / `get_engine` / `emit_event_global`). |

## The emit pipeline (the hot path)

```
emit_event(event)
   │
   ├─ 1. _CATEGORY_MAP[type(event)] ── unknown type ⇒ []                          (route)
   │
   ├─ 2. personas where (category, event.kind) ∈ subscriptions ── none ⇒ []
   │
   ├─ 3. axis_state = repository.get_axis_state(tenant)   (one repo hit; errors ⇒ {})
   │
   ├─ 4. for each persona: persona.evaluate(...) ─ raises ⇒ skip that persona ────┐  (isolation)
   │                                                                              │
   ├─ 5. for each candidate: SuppressionRules.should_suppress(...)                │
   │        ├─ Layer 1 dismissed?  ─┐                                             │
   │        ├─ Layer 2 mastery?     ├─ first match ⇒ withhold                     │  (the moat)
   │        ├─ Layer 3 cooldown?    │   (raises ⇒ fail closed, withhold) ─────────┤
   │        ├─ 3.5 repeat_for_emphasis ⇒ skip Layer 4                             │
   │        ├─ Layer 4 max_shows?   │                                             │
   │        ├─ Layer 5 persona session cap?                                       │
   │        └─ Layer 6 global session cap?                                        │
   │                                                                              │
   ├─ 6. survivors.sort(key=priority)   (lower number = higher priority)          │
   ├─ 7. chosen = survivors[: global_volume_cap]                                  │
   └─ 8. for each chosen: every adapter.deliver(...) (one broken adapter ⇒ skip)  │
              then repository.record_hint_shown(...) (best-effort) ───────────────┘
```

Two invariants make this an *engine* rather than a notifier: **every hint passes
the suppression gate** (there is no path that delivers a hint while skipping it),
and **failures are contained** (a raising persona, adapter, or suppression check
degrades to "skip", never to "spam" or "crash").

## Seams (injection points)

| Seam | How to use it |
|------|----------------|
| **Personas** (`personas=[...]`) | Implement `AdvisorPersona.evaluate(event, axis_state, repo) -> list[HintCandidate]` and a `subscriptions` list. Each persona is isolated; ship as many as you like. `TipsPersona` is a worked example. |
| **Repository** (`repository=...`) | Implement `AdvisorRepository` (or subclass `InMemoryRepository`). Defaults to in-memory; `JsonFileRepository` persists to disk; `PostgresRepository` is the optional SQL backend. |
| **Adapters** (`adapters=[...]`) | Implement `AdvisorAdapter.deliver(hint, tenant_id)` for your channel (HTTP push, websocket, notification). `FileMarkdownAdapter` is the reference. |
| **Events** | Emit any of the six dataclasses, or define your own — the engine only needs a class registered in `_CATEGORY_MAP` and a `kind`/`tenant_id`. Extend the `*Kind` vocabularies freely. |
| **Axes** | Supply your own stage ladder (`derive_stage(state, ladder=...)`) and threshold table (`count_signals_passing(metrics, thresholds=...)`); gate hints in a persona via `axis_gate_passes`. |
| **Suppression** (`suppression=...`) | Pass a custom `SuppressionRules` subclass (e.g. a different `GLOBAL_SESSION_CAP`) or rely on the default constructed from the repository. |
| **Postgres driver** | **Optional, out of the core.** `PostgresRepository` imports no driver; the caller injects an object with a `connection()` context manager (psycopg, sqlite3, a fake). `import embedded_advisor_engine` stays dependency-free. |

## Design invariants

- **Suppression is the gate** — there is no code path that delivers a hint while
  bypassing the 6-layer check.
- **First-match-wins** — the suppression layers are ordered; the first to fire
  decides, and its reason code is returned.
- **Failure is contained** — a raising persona, a raising adapter, an erroring
  suppression check, and a failing `record_hint_shown` each degrade to a skip,
  never to a crash or a flood.
- **Offline-exercisable** — zero third-party deps for the engine; the full flow
  runs in-process (see the tests + the example).
