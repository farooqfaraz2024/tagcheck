"""Read Firebase Analytics events from an Android logcat capture.

Turn on verbose Firebase logging (debug build) and capture:
    adb shell setprop log.tag.FA VERBOSE
    adb shell setprop log.tag.FA-SVC VERBOSE
    adb logcat -v threadtime -s FA FA-SVC > samples/real/app.log
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from .events import Event, Value

TIME = re.compile(r"^(\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3})")
SERVICE = re.compile(
    r"Logging event: origin=(?P<origin>[^,]+),name=(?P<name>[^,]+),"
    r"params=Bundle\[\{(?P<params>.*)\}\]\s*$"
)
FRONTEND = re.compile(
    r"Logging event \(FE\): (?P<name>[^,]+), Bundle\[\{(?P<params>.*)\}\]\s*$"
)
USER_PROP = re.compile(r"Setting user property(?: \(FE\))?: (?P<name>[^,]+), (?P<value>.*)$")
SHORT_NAME = re.compile(r"\(_[a-z0-9_]+\)")          # "value(_v)" -> "value"
NESTED = re.compile(r"^Bundle\[\{(.*)\}\]$")
SCREEN_KEYS = ("ga_screen", "firebase_screen")
SCREEN_CLASS_KEYS = ("ga_screen_class", "firebase_screen_class")


def _clean(name: str) -> str:
    return SHORT_NAME.sub("", name).strip()


def _split(text: str) -> list[str]:
    """Split on commas that are not inside [ ] or { }."""
    parts, depth, start = [], 0, 0
    for i, ch in enumerate(text):
        if ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return [p.strip() for p in parts if p.strip()]


def _value(text: str) -> Value:
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    if re.fullmatch(r"-?\d+\.\d+(E-?\d+)?", text):
        return float(text)
    return text


def _bundle(text: str) -> dict[str, str]:
    out = {}
    for part in _split(text):
        key, _, raw = part.partition("=")
        out[_clean(key)] = raw.strip()
    return out


def _items(raw: str) -> list[dict[str, Value]]:
    items = []
    for part in _split(raw.strip()[1:-1]):             # drop the outer [ ]
        m = NESTED.match(part)
        if m:
            items.append({k: _value(v) for k, v in _bundle(m.group(1)).items()})
    return items


def _event(time: datetime, name: str, params_text: str, user_props: dict) -> Event:
    raw = _bundle(params_text)
    event = Event(time=time, source="firebase-app", name=_clean(name),
                  user_properties=dict(user_props))
    for key, value in raw.items():
        if key == "items":
            event.items = _items(value)
        elif key in SCREEN_KEYS:
            event.page = value
        elif key.startswith(("ga_", "firebase_", "_")):
            continue                                    # the SDK's own fields
        else:
            event.params[key] = _value(value)
    if not event.page:
        event.page = next((raw[k] for k in SCREEN_CLASS_KEYS if k in raw), "")
    return event


def load_logcat(path: str | Path, year: int | None = None, tz=None) -> list[Event]:
    """Return Firebase events from a logcat file, oldest first.

    Logcat lines have no year or time zone, so both are supplied here
    (default: this year, this computer's time zone).
    """
    year = year or datetime.now().year
    tz = tz or datetime.now().astimezone().tzinfo
    service: list[Event] = []
    frontend: list[Event] = []
    user_props: dict[str, Value] = {}

    text = Path(path).read_text(encoding="utf-8", errors="replace")
    for line in text.splitlines():
        t = TIME.match(line)
        if not t:
            continue
        time = datetime.strptime(f"{year}-{t.group(1)}", "%Y-%m-%d %H:%M:%S.%f")
        time = time.replace(tzinfo=tz)

        if m := SERVICE.search(line):
            service.append(_event(time, m["name"], m["params"], user_props))
        elif m := FRONTEND.search(line):
            frontend.append(_event(time, m["name"], m["params"], user_props))
        elif m := USER_PROP.search(line):
            user_props[_clean(m["name"])] = _value(m["value"].strip())

    # The same event is often logged twice (FE and service): keep one copy.
    events = service or frontend
    return sorted(events, key=lambda e: e.time)
