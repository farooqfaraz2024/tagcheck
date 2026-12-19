"""The common event shape used for both GA4 web hits and Firebase app events."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Union

Value = Union[str, int, float]


@dataclass
class Event:
    time: datetime
    source: str                     # "ga4-web" or "firebase-app"
    name: str                       # event name, e.g. purchase
    params: dict[str, Value] = field(default_factory=dict)
    user_properties: dict[str, Value] = field(default_factory=dict)
    items: list[dict[str, Value]] = field(default_factory=list)
    measurement_id: str = ""        # G-XXXX (web) or app id (app)
    client_id: str = ""
    session_id: str = ""
    page: str = ""                  # page URL (web) or screen name (app)
    consent: dict[str, str] = field(default_factory=dict)
    endpoint: str = ""              # host the hit was sent to
    