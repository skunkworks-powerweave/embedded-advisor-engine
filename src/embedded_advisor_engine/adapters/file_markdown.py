"""FileMarkdownAdapter — append delivered hints to a markdown file.

A simple, dependency-free delivery channel: each hint becomes a markdown block
(rule + optional title + body + optional references/sources footer + a generic
4-dimension tag footer) appended to a file. A typical pattern is a consumer that
reads, renders, and clears that file at the next session boundary.

This is the reference adapter. A fork writes its own — an HTTP push, a websocket
publish, a notification — by subclassing ``AdvisorAdapter`` and implementing
``deliver``. The tag footer is rendered inline here (no external dependency).
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from embedded_advisor_engine.adapters.base import AdvisorAdapter
from embedded_advisor_engine.personas.base import HintCandidate

# Optional human-friendly labels per persona id. Unlisted ids render verbatim.
_PERSONA_LABELS = {
    "tips": "Tips",
}

_DEFAULT_INJECT_PATH = Path("advisor_chat_inject.md")


def _render_tag_footer(hint: HintCandidate, default_attribution: str) -> str:
    """Render the generic 4-dimension provenance footer, omitting ``n/a`` dims.

    Produces e.g. ``scope: universal | signal: onboarding | by: Tips |
    uncertainty: low``. Returns an empty string when nothing is worth showing.
    """
    parts = []
    scope = getattr(hint, "scope", "n/a")
    signal_type = getattr(hint, "signal_type", "n/a")
    attribution = getattr(hint, "attribution", None) or default_attribution
    uncertainty = getattr(hint, "uncertainty", "n/a")
    if scope and scope != "n/a":
        parts.append(f"scope: {scope}")
    if signal_type and signal_type != "n/a":
        parts.append(f"signal: {signal_type}")
    if attribution:
        parts.append(f"by: {attribution}")
    if uncertainty and uncertainty != "n/a":
        parts.append(f"uncertainty: {uncertainty}")
    return " | ".join(parts)


class FileMarkdownAdapter(AdvisorAdapter):
    """Append-only markdown writer for advisor hints."""

    def __init__(self, inject_path: Optional[Path] = None):
        self.inject_path = Path(inject_path) if inject_path else _DEFAULT_INJECT_PATH
        # Ensure parent directory exists (auto-create on init so deliver never races).
        self.inject_path.parent.mkdir(parents=True, exist_ok=True)

    def deliver(self, hint: HintCandidate, tenant_id: str) -> None:
        label = _PERSONA_LABELS.get(hint.persona, hint.persona)

        # Markdown block order: blank line, rule, optional ### title, body line
        # with persona label, optional references footer, optional sources
        # footer, generic tag footer, trailing blank line.
        lines = ["", "---"]
        if hint.title:
            lines.append(f"### {hint.title}")
        lines.append(f"**{label}**: {hint.body}")
        if hint.references:
            lines.append("")
            lines.append(f"*References: {', '.join(hint.references)}*")
        if hint.external_sources:
            attribution = "; ".join(
                f"{s.get('name', '')} {s.get('year', '')}".strip()
                for s in hint.external_sources
            )
            lines.append(f"*Sources: {attribution}*")

        tag_footer = _render_tag_footer(hint, default_attribution=label)
        if tag_footer:
            lines.append(f"*{tag_footer}*")

        lines.append("")

        # Re-ensure parent dir in case it was removed between init and deliver.
        self.inject_path.parent.mkdir(parents=True, exist_ok=True)
        with self.inject_path.open("a", encoding="utf-8") as f:
            f.write("\n".join(lines))


__all__ = ["FileMarkdownAdapter"]
