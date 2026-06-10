# embedded-advisor-engine

**An in-app coaching engine that informs without nagging — domain-neutral, embeddable, dependency-free.**

Surfacing a helpful tip is easy. Surfacing the *right* tip, *once*, at the *right* moment — and never the same one twice after a user dismisses it or masters the topic — is the part teams rebuild badly over and over (a flag here, a "seen?" check there, a cooldown bolted on after the support tickets pile up). This package is that part, built once and correct: a small engine that turns a stream of product events into a few well-timed, suppression-governed coaching hints.

`AdvisorEngine.emit_event(event)` runs every event through one pipeline:

1. **Route** — `type(event)` maps to a category; only personas subscribed to `(category, kind)` are consulted.
2. **Evaluate (isolated)** — each persona's `evaluate()` proposes hint candidates; a persona that raises is skipped, never breaking the rest.
3. **Suppress (6 layers, first-match-wins)** — permanent dismissal → mastery threshold → frequency cooldown → (optional `repeat_for_emphasis` bypass) → lifetime show cap → per-persona session cap → global session cap.
4. **Rank** by persona priority, **cap** at the global per-turn volume, **deliver** through every adapter (one broken adapter can't block the others), and **record** the show.

## The moat

Most "in-app guidance" tools give you step 1 (show a tooltip) and leave the discipline — *when not to show it* — to ad-hoc flags scattered across features. Here the discipline is the **structure**: the 6-layer suppression model is a single, ordered, first-match-wins gate that every hint passes through, so a coach **cannot** nag — it is architecturally incapable of re-showing a dismissed hint, exceeding a cooldown, or blowing past a per-session budget. Two more properties make it safe to embed on a hot path: **per-persona isolation** (one bad persona can't poison the engine) and **fail-closed suppression** (if the suppression check itself errors, the hint is withheld, never spammed). Fork it and your product inherits a *governed* nudge system on day one — not a tooltip library you'll spend a quarter taming. See [docs/MOAT.md](docs/MOAT.md).

The engine is **fully domain-neutral**: events, axes (stage/maturity), and personas are all caller-supplied. It ships with one tiny example persona (`TipsPersona`) and a generic example ladder so it runs out of the box, but it carries no product vocabulary of its own.

## Install

```bash
pip install -e .            # the engine needs zero third-party deps (Python 3.9+)
pip install -e ".[postgres]"  # optional: the SQL-backed repository (psycopg)
```

## Quickstart

```python
from datetime import datetime
from embedded_advisor_engine import (
    AdvisorEngine, InMemoryRepository, FileMarkdownAdapter, TipsPersona, SessionEvent,
)

engine = AdvisorEngine(
    personas=[TipsPersona()],                       # swap in your own personas
    repository=InMemoryRepository(current_session_id="session-1"),
    adapters=[FileMarkdownAdapter()],               # swap in your own delivery channel
)

ev = SessionEvent(tenant_id="tenant-A", occurred_at=datetime.utcnow(), kind="session_start")
delivered = engine.emit_event(ev)                   # -> [HintCandidate("tips.stage.New")]
```

A full runnable demo (suppression withholding repeats, a raising persona being isolated, the markdown delivery channel) is in [examples/minimal/quickstart.py](examples/minimal/quickstart.py).

## What's inside

| Piece | Role |
|-------|------|
| `AdvisorEngine` | The pipeline: route → evaluate → suppress → rank → cap → deliver → record. |
| `SuppressionRules` | The 6-layer, first-match-wins suppression model (the moat). |
| `AdvisorPersona` / `HintCandidate` | The persona contract — an isolated `evaluate()` returning hint candidates. `TipsPersona` is the bundled example. |
| `AdvisorAdapter` / `FileMarkdownAdapter` | Swappable delivery-channel ABC + a file/markdown reference adapter. |
| `AdvisorRepository` / `InMemoryRepository` / `JsonFileRepository` | Pluggable persistence (dependency-free by default). `PostgresRepository` is optional, behind a seam. |
| `events` / `axes` | Generic event dataclasses + multi-axis (stage/maturity) derivation helpers. |

See [ARCHITECTURE.md](ARCHITECTURE.md) for the module map + seams, [docs/API.md](docs/API.md) for the reference, and [docs/FORKING.md](docs/FORKING.md) to wire it into your product.

## License

MIT — see [LICENSE](LICENSE).

<!-- POWERWEAVE-SEO:START -->

---

## About Powerweave Skunkworks

**Powerweave Skunkworks** is the **AI R&D division** of [Powerweave Software Services](https://powerweave.com) — a rapid-innovation lab that turns real-world product feedback into working, reusable, open-source building blocks. Working in parallel to the main engineering backlog, a lean, cross-functional team of product and technology specialists (UX, data, software engineering, and AI) fast-tracks high-priority ideas into validated modules ready for full-scale build-out.

**`embedded-advisor-engine`** is one such building block — a **de-domained, MIT-licensed, dependency-light** component extracted from Powerweave's internal R&D and engineered to be forked into any SaaS or enterprise product.

- 🧪 **Powerweave Skunkworks on GitHub** — https://github.com/skunkworks-powerweave
- 🌐 **Powerweave** — https://powerweave.com
- 💼 **Powerweave on LinkedIn** — https://www.linkedin.com/company/powerweave

## About Powerweave

[Powerweave Software Services Pvt. Ltd.](https://powerweave.com) is a digital-transformation company founded in 2001 and headquartered in Mumbai, India. With **25+ years of experience**, **1,700+ professionals**, and **350+ global customers**, Powerweave builds platforms, processes, and teams across **enterprise eCommerce, AI-powered procurement, Microsoft Dynamics ERP, business services, and sustainability** — with a strong focus on **cutting-edge AI automation** that streamlines workflows, reduces manual errors, and accelerates decision-making. Powerweave is **ISO 27001:2013** certified.

**Explore Powerweave**
- 🌐 Website — https://powerweave.com
- 💼 LinkedIn — https://www.linkedin.com/company/powerweave
- 𝕏 Twitter / X — https://twitter.com/powerweave
- ▶️ YouTube — https://www.youtube.com/channel/UCE1t_rg38z4n5BAg29PDZFA
- 📘 Facebook — https://www.facebook.com/PowerweaveSoftwareSolutions/
- 🛒 Enterprise eCommerce — https://www.powerweave.com/solutions/enterprise-ecommerce/
- 📦 AI-Powered Procurement — https://www.powerweave.com/solutions/procurement/
- 🧮 Microsoft Dynamics ERP — https://www.powerweave.com/solutions/microsoft-dynamics-erp/
- 🌱 Snowkap — Sustainability — https://www.snowkap.com/
- 🎨 Powerweave Studio — https://www.powerweavestudio.com/
- 🧑‍💼 About Us & Leadership — https://www.powerweave.com/about-us/
- 🚀 Careers — https://www.powerweave.com/careers/

## Maintainers — Powerweave Skunkworks

- [Rajesh Patel](https://www.linkedin.com/in/rajesh-patel-7ba1164/)
- [Tarun Bhasin](https://www.linkedin.com/in/tarun-bhasin/)
- [Ayadi Mishra](https://www.linkedin.com/in/ayadimishra-climate-adaptation-and-ecosystem-restoration/)
- [Rahil Naik](https://www.linkedin.com/in/rahil-naik-b32244349/)

---
<sub><b>Keywords:</b> coaching · nudge · in-app-guidance · onboarding · suppression · advisor · hints · engagement · Powerweave · Powerweave Skunkworks · AI R&D · open source · MIT · Python · forkable.</sub>

<!-- POWERWEAVE-SEO:END -->
