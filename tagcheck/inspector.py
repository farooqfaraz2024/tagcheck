"""Inspect mode: show what a capture fires, with no tracking plan needed."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .events import Event, Value
from .plan import AUTOMATIC_EVENTS, MAX_NAME

MAX_EXAMPLES = 3
DUPLICATE_WINDOW = timedelta(seconds=2)
PLACEHOLDERS = {"", "undefined", "null", "none", "nan", "(not set)", "[object object]"}
CONSENT = {"1": "granted", "0": "denied", "-": "not set"}


@dataclass
class ParamSummary:
    name: str
    seen: int = 0                                     # how many firings sent it
    types: set[str] = field(default_factory=set)      # "text" and/or "number"
    examples: list[str] = field(default_factory=list)


@dataclass
class EventSummary:
    name: str
    automatic: bool = False
    count: int = 0
    first: datetime | None = None
    items: int = 0
    params: dict[str, ParamSummary] = field(default_factory=dict)


@dataclass
class Note:
    event: str
    message: str
    time: datetime | None = None


@dataclass
class Inspection:
    events: list[Event]
    summaries: list[EventSummary]
    notes: list[Note]
    sources: Counter
    measurement_ids: Counter
    endpoints: Counter
    consent: Counter
    pages: Counter
    user_properties: dict[str, list[str]]
    common: dict[str, str] = field(default_factory=dict)   # sent with (almost) every event

    @property
    def param_count(self) -> int:
        return len({p for s in self.summaries for p in s.params})


def describe_gcs(gcs: str) -> str:
    """G1 + ad_storage + analytics_storage, e.g. G110 -> ads granted, analytics denied."""
    if len(gcs) != 4 or not gcs.startswith("G1"):
        return gcs
    return f"ad_storage {CONSENT.get(gcs[2], '?')}, analytics_storage {CONSENT.get(gcs[3], '?')}"


def _type_name(value: Value) -> str:
    return "number" if isinstance(value, (int, float)) and not isinstance(value, bool) else "text"


def _looks_numeric(text: str) -> bool:
    try:
        float(text)
        return True
    except ValueError:
        return False


def _notes(events: list[Event]) -> list[Note]:
    """Problems that need no plan to spot."""
    notes, last_seen, debug = [], {}, []
    for e in events:
        if len(e.name) >= MAX_NAME:
            notes.append(Note(e.name, f"name is {len(e.name)} characters; GA4 cuts names at {MAX_NAME}", e.time))
        if str(e.params.get("debug_mode", "")).lower() in {"true", "1"}:
            debug.append(e)
        for k, v in e.params.items():
            if isinstance(v, str) and v.strip().lower() in PLACEHOLDERS:
                notes.append(Note(e.name, f"{k} has a placeholder value {v!r}", e.time))
            elif k in {"value", "price", "tax", "shipping"} and isinstance(v, str) and _looks_numeric(v):
                notes.append(Note(e.name, f"{k} is sent as text ({v!r}); revenue needs a number", e.time))
        key = (e.source, e.name, e.page, tuple(sorted((k, str(v)) for k, v in e.params.items())))
        if key in last_seen and e.time - last_seen[key] <= DUPLICATE_WINDOW:
            notes.append(Note(e.name, "identical event fired twice within 2 seconds (double tagging?)", e.time))
        last_seen[key] = e.time

    if debug:                                          # one note, not one per event
        notes.insert(0, Note(debug[0].name, f"debug_mode is on in {len(debug)} of {len(events)} "
                                            "events; it must be off in production", debug[0].time))
    return notes

def common_params(events: list[Event], share: float = 0.8) -> dict[str, str]:
    """Parameters sent with at least 80% of events, always with the same value.

    These are site-wide settings in the GA4 configuration tag, not event data,
    so the report shows them once instead of on every row.
    """
    if len({e.name for e in events}) < 2:
        return {}
    seen: dict[str, list[str]] = {}
    for e in events:
        for k, v in e.params.items():
            seen.setdefault(k, []).append(str(v))
    return {k: values[0] for k, values in seen.items()
            if len(values) >= share * len(events) and len(set(values)) == 1}


def inspect_events(events: list[Event]) -> Inspection:
    events = sorted(events, key=lambda e: e.time)
    summaries: dict[str, EventSummary] = {}
    user_props: dict[str, list[str]] = {}

    for e in events:
        s = summaries.setdefault(e.name, EventSummary(e.name, automatic=e.name in AUTOMATIC_EVENTS))
        s.count += 1
        s.first = s.first or e.time
        s.items += len(e.items)
        for k, v in e.params.items():
            p = s.params.setdefault(k, ParamSummary(k))
            p.seen += 1
            p.types.add(_type_name(v))
            if str(v) not in p.examples and len(p.examples) < MAX_EXAMPLES:
                p.examples.append(str(v))
        for k, v in e.user_properties.items():
            values = user_props.setdefault(k, [])
            if str(v) not in values:
                values.append(str(v))

    return Inspection(
        events=events,
        summaries=sorted(summaries.values(), key=lambda s: (s.automatic, s.first)),
        notes=_notes(events),
        sources=Counter(e.source for e in events),
        measurement_ids=Counter(e.measurement_id for e in events if e.measurement_id),
        endpoints=Counter(e.endpoint for e in events if e.endpoint),
        consent=Counter(e.consent["gcs"] for e in events if e.consent.get("gcs")),
        pages=Counter(e.page for e in events if e.page),
        user_properties=user_props,
        common=common_params(events),
    )
