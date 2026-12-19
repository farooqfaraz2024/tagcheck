"""Tests for tagcheck. Run with:  pytest -q

They pin down the results of the demo captures, so a change to the engine
can't quietly alter what the reports say. The browser version (docs/index.html)
gives the same findings for the same files.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from tagcheck.capture import CaptureError, load_capture
from tagcheck.events import Event
from tagcheck.ga4 import decode_ga4
from tagcheck.har import load_har
from tagcheck.inspector import common_params, describe_gcs, inspect_events
from tagcheck.plan import PlanError, load_plan
from tagcheck.report import render_inspection, render_report
from tagcheck.validate import validate

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "samples" / "demo"
PLAN = ROOT / "plans" / "recharge.yaml"


@pytest.fixture(scope="module")
def plan():
    return load_plan(PLAN)


def checks(validation):
    return sorted((f.severity, f.check, f.event) for f in validation.findings)


# ----------------------------------------------------------- demo captures
def test_web_demo_finds_the_three_web_bugs(plan):
    v = validate(load_capture(DEMO / "recharge_web.har")[0], plan)
    assert v.platform == "web" and not v.passed
    assert checks(v) == [
        ("error", "not_allowed", "add_payment_info"),
        ("error", "wrong_type", "select_recharge_plan"),
        ("warning", "duplicate", "purchase"),
    ]


def test_fixed_web_demo_passes(plan):
    v = validate(load_capture(DEMO / "recharge_web_fixed.har")[0], plan)
    assert v.passed and not v.findings
    assert [c.status for c in v.coverage] == ["pass"] * 4


def test_android_demo_finds_the_four_app_bugs(plan):
    v = validate(load_capture(DEMO / "recharge_android.log")[0], plan)
    assert v.platform == "android"
    assert checks(v) == [
        ("error", "bad_format", "select_recharge_plan"),
        ("error", "missing_event", "add_payment_info"),      # deleted / never built tag
        ("error", "missing_param", "purchase"),
        ("warning", "unexpected_event", "recharge_done"),
    ]
    assert {c.rule.name: c.status for c in v.coverage}["add_payment_info"] == "missing"


# ------------------------------------------------------------ HAR and GA4
def test_har_masks_tokens_and_phone_numbers():
    api = next(r for r in load_har(DEMO / "recharge_web.har") if "/api/" in r.path)
    assert dict(api.query)["token"] == "[REDACTED]"
    assert dict(api.query)["msisdn"] == "[REDACTED]"
    assert "abc123" not in api.url


def test_batched_hit_becomes_separate_events():
    events = decode_ga4(load_har(DEMO / "recharge_web.har"))
    first_two = [e.name for e in events[:2]]
    assert first_two == ["page_view", "view_recharge_plans"]
    assert events[1].measurement_id == "G-DEMO12345"          # shared URL values copied
    assert events[1].endpoint == "metrics.example-telecom.com"  # server-side GTM domain


def test_ga4_types_and_items():
    events = {e.name: e for e in decode_ga4(load_har(DEMO / "recharge_web.har"))}
    assert events["select_recharge_plan"].params["value"] == "25"   # ep. = text
    purchase = events["purchase"]
    assert purchase.params["value"] == 25                           # epn. = number
    assert purchase.params["currency"] == "AED"                     # cu -> currency
    assert purchase.items[0] == {"item_id": "RCH-025", "item_name": "Recharge 25", "price": 25, "quantity": 1}


# ----------------------------------------------------------------- logcat
def test_logcat_keeps_one_copy_and_reads_screens_and_items():
    events, kind = load_capture(DEMO / "recharge_android.log")
    assert kind == "logcat" and len(events) == 7                    # FE duplicate dropped
    purchase = next(e for e in events if e.name == "purchase")
    assert purchase.page == "RechargeSuccess"
    assert purchase.items[0]["item_id"] == "RCH-025"
    assert purchase.user_properties == {"customer_type": "prepaid"}


# ------------------------------------------------------------- plan rules
def test_broken_plan_gives_a_clear_error(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("events:\n  e:\n    parameters:\n      amount:\n        type: text\n")
    with pytest.raises(PlanError, match="unknown type 'text'"):
        load_plan(bad)


def test_non_capture_file_is_rejected(tmp_path):
    f = tmp_path / "notes.txt"
    f.write_text("just some text\n")
    with pytest.raises(CaptureError, match="no Firebase events"):
        load_capture(f)


# ---------------------------------------------- site-wide params, debug mode
def _site_events():
    t = datetime(2026, 12, 19, tzinfo=timezone.utc)
    names = ["page_view", "view_item", "add_to_cart", "view_cart"]
    return [Event(t + timedelta(seconds=i), "ga4-web", n,
                  {"all_data": "True", "debug_mode": "True", "step": str(i)})
            for i, n in enumerate(names)]


def test_site_wide_parameters_are_reported_once(plan):
    events = _site_events()
    assert common_params(events) == {"all_data": "True", "debug_mode": "True"}
    notes = [n.message for n in inspect_events(events).notes]
    assert notes == ["debug_mode is on in 4 of 4 events; it must be off in production"]
    v = validate(events, plan)
    assert [f.check for f in v.findings].count("debug_mode") == 1
    assert "unplanned_param" not in [f.check for f in v.findings]


def test_consent_string_is_decoded():
    assert describe_gcs("G110") == "ad_storage granted, analytics_storage denied"
    assert describe_gcs("G1--") == "ad_storage not set, analytics_storage not set"


# ------------------------------------------------------------------ reports
def test_reports_escape_html_from_captures(plan):
    events = _site_events()
    events[1].params["label"] = "<script>alert(1)</script>"
    html = render_inspection(inspect_events(events), "x") + render_report(validate(events, plan), "x")
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html
