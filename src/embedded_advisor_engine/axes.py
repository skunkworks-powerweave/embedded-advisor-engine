"""Axes — derive multi-axis position (stage + maturity) from tenant state.

The engine routes events to personas; personas often want to *gate* a hint on
where the tenant currently is along one or more ordered axes (e.g. "only show
this once they've reached the Active stage", "only nudge a Pre-Mature tenant").
This module computes those axis values from caller-supplied state.

Everything here is domain-neutral and data-driven:

  - ``derive_stage`` walks an ordered ladder of (stage, predicate) rules and
    returns the highest-reached stage. The predicates are caller-supplied
    callables over arbitrary tenant state, so the ladder fits any product.
  - ``count_signals_passing`` / ``derive_maturity`` score a metrics dict against
    a caller-supplied threshold table and map the score to a maturity band.

A small generic example ladder (``EXAMPLE_STAGE_LADDER``) and threshold table
(``EXAMPLE_THRESHOLDS``) are provided so the module is runnable out of the box;
forks are expected to replace them with their own.
"""
from __future__ import annotations

from typing import Any, Callable, List, Mapping, Optional, Sequence, Tuple

# An ordered ladder: (stage_label, predicate). ``derive_stage`` returns the
# label of the *last* rule whose predicate is True, scanning top-to-bottom, so
# higher stages should appear later in the sequence. The final fallback stage
# (returned when no predicate matches) is supplied separately.
StagePredicate = Callable[[Any], bool]
StageRule = Tuple[str, StagePredicate]


# ── Generic example ladder ──────────────────────────────────────────────────
# A simple 4-rung activation ladder over an arbitrary ``state`` object exposing
# integer counters. Replace with your own rungs/predicates.
EXAMPLE_STAGE_LADDER: List[StageRule] = [
    ("Active", lambda s: _count(s, "active_items") >= 1),
    ("Engaged", lambda s: _count(s, "engaged_items") >= 1),
    ("Started", lambda s: _count(s, "started_items") >= 1),
]
EXAMPLE_DEFAULT_STAGE = "New"

# A generic 0..N scorecard. Each entry maps a metric id to (threshold,
# direction) where direction is "above" (>=) or "below" (<=). A ``None`` metric
# value counts as "not measured" and never passes.
EXAMPLE_THRESHOLDS: Mapping[str, Tuple[float, str]] = {
    "retention_rate": (0.85, "above"),
    "activation_rate": (0.60, "above"),
    "time_to_value_days": (30, "below"),
    "satisfaction_score": (30, "above"),
}

# A generic maturity banding over a passing-signal count. ``derive_maturity``
# maps the count to the *last* band whose ``max_inclusive`` it does not exceed.
EXAMPLE_MATURITY_BANDS: Sequence[Tuple[int, str]] = (
    (1, "Pre-Mature"),
    (2, "Developing"),
    (3, "Approaching"),
    (10 ** 9, "Mature"),
)


def _count(state: Any, name: str) -> int:
    """Read an integer counter off ``state`` whether it's a mapping or object.

    Tolerant: a missing counter (or a non-int value) reads as 0, so a partial
    state object never raises.
    """
    if isinstance(state, Mapping):
        value = state.get(name, 0)
    else:
        getter = getattr(state, name, None)
        if callable(getter):
            try:
                value = getter()
            except Exception:
                value = 0
        else:
            value = getattr(state, name, 0)
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def derive_stage(
    state: Any,
    ladder: Sequence[StageRule] = EXAMPLE_STAGE_LADDER,
    default: str = EXAMPLE_DEFAULT_STAGE,
) -> str:
    """Return the *highest-reached* stage for ``state``.

    Scans ``ladder`` top-to-bottom and returns the label of the first rule whose
    predicate is True (rules are ordered highest-stage-first), else ``default``.
    A predicate that raises is treated as "not reached" rather than propagating.
    """
    for label, predicate in ladder:
        try:
            if predicate(state):
                return label
        except Exception:
            continue
    return default


def count_signals_passing(
    metrics: Mapping[str, Optional[float]],
    thresholds: Mapping[str, Tuple[float, str]] = EXAMPLE_THRESHOLDS,
) -> int:
    """Score ``metrics`` against ``thresholds``; ``None`` = not measured = no pass.

    Each threshold is ``(value, direction)`` where ``direction`` is ``"above"``
    (metric >= value passes) or ``"below"`` (metric <= value passes).
    """
    passing = 0
    for sig, (threshold, direction) in thresholds.items():
        value = metrics.get(sig)
        if value is None:
            continue
        if direction == "above" and value >= threshold:
            passing += 1
        elif direction == "below" and value <= threshold:
            passing += 1
    return passing


def derive_maturity(
    signals_passing: int,
    bands: Sequence[Tuple[int, str]] = EXAMPLE_MATURITY_BANDS,
) -> str:
    """Map a passing-signal count to a maturity band.

    ``bands`` is an ordered sequence of ``(max_inclusive, label)`` ascending by
    threshold; returns the label of the first band whose ``max_inclusive`` is
    >= ``signals_passing``. The final band should use a very large
    ``max_inclusive`` to act as the open-ended top band.
    """
    for max_inclusive, label in bands:
        if signals_passing <= max_inclusive:
            return label
    # Fallback (shouldn't happen if the last band is open-ended).
    return bands[-1][1] if bands else "Unknown"


__all__ = [
    "StagePredicate",
    "StageRule",
    "EXAMPLE_STAGE_LADDER",
    "EXAMPLE_DEFAULT_STAGE",
    "EXAMPLE_THRESHOLDS",
    "EXAMPLE_MATURITY_BANDS",
    "derive_stage",
    "count_signals_passing",
    "derive_maturity",
]
