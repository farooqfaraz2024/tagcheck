"""Decode GA4 web hits (/g/collect, protocol v2) into Event objects.

Handles single-event hits (event in the URL) and batched hits
(one event per line of the POST body, sharing the URL values).
Detection is by path, so server-side GTM on a custom domain is included.
"""
from __future__ import annotations

from urllib.parse import parse_qsl

from .events import Event, Value
from .har import Request

# Two-letter codes inside an item string: pr1=idSKU1~nmT-shirt~pr25~qt1
ITEM_FIELDS = {
    "id": "item_id", "nm": "item_name", "pr": "price", "qt": "quantity",
    "br": "item_brand", "ca": "item_category", "c2": "item_category2",
    "c3": "item_category3", "c4": "item_category4", "c5": "item_category5",
    "va": "item_variant", "ln": "item_list_name", "li": "item_list_id",
    "lp": "index", "af": "affiliation", "cp": "coupon", "ds": "discount",
    "lo": "location_id",
}
NUMERIC_ITEM_FIELDS = {"price", "quantity", "index", "discount"}

# Standard values GA4 sends with short names instead of ep. parameters.
TOP_LEVEL = {"cu": "currency"}


def is_ga4_hit(req: Request) -> bool:
    return req.path.endswith("/g/collect") and ("v", "2") in req.query


def _number(text: str) -> Value:
    try:
        n = float(text)
    except ValueError:
        return text
    return int(n) if n.is_integer() else n


def _item(text: str) -> dict[str, Value]:
    item: dict[str, Value] = {}
    custom_names: dict[str, str] = {}
    for part in text.split("~"):
        if len(part) < 3:
            continue
        code, value = part[:2], part[2:]
        if code[0] == "k" and code[1].isdigit():      # custom item parameter name
            custom_names[code[1]] = value
        elif code[0] == "v" and code[1].isdigit():    # custom item parameter value
            item[custom_names.get(code[1], code)] = value
        else:
            key = ITEM_FIELDS.get(code, code)
            item[key] = _number(value) if key in NUMERIC_ITEM_FIELDS else value
    return item


def _event(req: Request, pairs: list[tuple[str, str]]) -> Event:
    p = dict(pairs)                                   # later values win
    event = Event(
        time=req.time,
        source="ga4-web",
        name=p.get("en", ""),
        measurement_id=p.get("tid", ""),
        client_id=p.get("cid", ""),
        session_id=p.get("sid", ""),
        page=p.get("dl", ""),
        consent={k: p[k] for k in ("gcs", "gcd") if k in p},
        endpoint=req.host,
    )
    for key, value in pairs:
        if key.startswith("ep."):
            event.params[key[3:]] = value             # text parameter
        elif key.startswith("epn."):
            event.params[key[4:]] = _number(value)    # number parameter
        elif key.startswith("up."):
            event.user_properties[key[3:]] = value
        elif key.startswith("upn."):
            event.user_properties[key[4:]] = _number(value)
        elif key in TOP_LEVEL:
            event.params[TOP_LEVEL[key]] = value
        elif key.startswith("pr") and key[2:].isdigit():
            event.items.append(_item(value))
    return event


def decode_hit(req: Request) -> list[Event]:
    """One request -> one or more events."""
    lines = [line for line in req.body.splitlines() if line.strip()]
    if not lines:                                     # single event in the URL
        batches = [req.query]
    else:                                             # batched: URL values + each line
        batches = [req.query + parse_qsl(line, keep_blank_values=True) for line in lines]
    events = [_event(req, pairs) for pairs in batches]
    return [e for e in events if e.name]


def decode_ga4(requests: list[Request]) -> list[Event]:
    events: list[Event] = []
    for req in requests:
        if is_ga4_hit(req):
            events.extend(decode_hit(req))
    return events
