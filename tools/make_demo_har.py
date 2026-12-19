"""Make mock HAR files of the recharge journey on the website.

    python tools/make_demo_har.py

Writes samples/demo/recharge_web.har (with bugs) and recharge_web_fixed.har.
Mock data only, so both files are safe to publish.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode

SITE = "https://www.example-telecom.com"
COLLECT = "https://metrics.example-telecom.com/g/collect"   # server-side GTM style domain
START = datetime(2026, 12, 19, 10, 0, 0, tzinfo=timezone.utc)

SHARED = {                                                  # sent with every GA4 hit
    "v": "2", "tid": "G-DEMO12345",
    "cid": "1234567890.1766138400", "sid": "1766138400",
    "gcs": "G111", "gcd": "13r3r3r3r5l1",
}


def _stamp(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"


def _entry(t: datetime, method: str, url: str, body: str = "", status: int = 200) -> dict:
    request = {
        "method": method, "url": url, "httpVersion": "HTTP/2",
        # Fake login data, to prove tagcheck never copies headers or cookies.
        "headers": [{"name": "Cookie", "value": "session=DEMO-SECRET"}],
        "cookies": [{"name": "session", "value": "DEMO-SECRET"}],
        "queryString": [],
    }
    if body:
        request["postData"] = {"mimeType": "text/plain;charset=UTF-8", "text": body}
    return {
        "startedDateTime": _stamp(t),
        "time": 35,
        "request": request,
        "response": {"status": status, "headers": [], "content": {"size": 0}},
    }


def _hit(t: datetime, page: str, title: str, events: list[dict]) -> dict:
    """One GA4 request. Several events become a batched POST, one per body line."""
    shared = {**SHARED, "dl": SITE + page, "dt": title}
    if len(events) == 1:
        return _entry(t, "POST", COLLECT + "?" + urlencode({**shared, **events[0]}), status=204)
    body = "\n".join(urlencode(e) for e in events)
    return _entry(t, "POST", COLLECT + "?" + urlencode(shared), body, status=204)


def build(fixed: bool) -> dict:
    def at(seconds: float) -> datetime:
        return START + timedelta(seconds=seconds)

    value = {"epn.value": "25"} if fixed else {"ep.value": "25"}   # bug 1: number sent as text
    payment = "card" if fixed else "credit_card"                    # bug 2: value not allowed
    purchase = {
        "en": "purchase", "ep.transaction_id": "T20261219", "epn.value": "25",
        "cu": "AED", "ep.payment_type": "card",
        "pr1": "idRCH-025~nmRecharge 25~pr25~qt1",
    }

    entries = [
        _entry(at(0), "GET", SITE + "/recharge"),
        _hit(at(1), "/recharge", "Recharge",
             [{"en": "page_view"}, {"en": "view_recharge_plans", "ep.customer_type": "prepaid"}]),
        _entry(at(2), "GET", SITE + "/api/recharge/plans?token=abc123&msisdn=000000000"),
        _hit(at(8), "/recharge", "Recharge",
             [{"en": "select_recharge_plan", "ep.item_id": "RCH-025", **value, "cu": "AED"}]),
        _entry(at(15), "GET", SITE + "/recharge/payment"),
        _hit(at(15.5), "/recharge/payment", "Payment", [{"en": "page_view"}]),
        _hit(at(20), "/recharge/payment", "Payment",
             [{"en": "add_payment_info", "ep.payment_type": payment}]),
        _entry(at(30), "GET", SITE + "/recharge/success"),
        _hit(at(30.5), "/recharge/success", "Recharge successful", [{"en": "page_view"}]),
        _hit(at(31), "/recharge/success", "Recharge successful", [purchase]),
    ]
    if not fixed:                                                   # bug 3: purchase sent twice
        entries.append(_hit(at(31.4), "/recharge/success", "Recharge successful", [purchase]))

    return {"log": {"version": "1.2",
                    "creator": {"name": "tagcheck demo", "version": "1.0"},
                    "pages": [], "entries": entries}}


def main() -> None:
    out = Path(__file__).resolve().parent.parent / "samples" / "demo"
    out.mkdir(parents=True, exist_ok=True)
    for fixed, name in ((False, "recharge_web.har"), (True, "recharge_web_fixed.har")):
        path = out / name
        path.write_text(json.dumps(build(fixed), indent=2), encoding="utf-8")
        print("wrote", path)


if __name__ == "__main__":
    main()
    