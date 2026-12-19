"""Compare captured events with the tracking plan."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .events import Event, Value
from .inspector import common_params
from .plan import AUTOMATIC_EVENTS, MAX_NAME, SOURCE_PLATFORMS, EventRule, ParamRule, Plan

ERROR, WARNING = "error", "warning"
DUPLICATE_WINDOW = timedelta(seconds=2)
IGNORED_PARAMS = {"debug_mode"}          # checked separately below


@dataclass
class Finding:
    severity: str                         # error | warning
    check: str                            # e.g. missing_param, bad_format
    event: str
    message: str
    param: str = ""
    time: datetime | None = None


@dataclass
class EventResult:
    event: Event
    status: str                           # pass | fail | unplanned | automatic
    findings: list[Finding] = field(default_factory=list)


@dataclass
class Coverage:
    rule: EventRule
    fired: int = 0
    failed: int = 0

    @property
    def status(self) -> str:
        if self.fired == 0:
            return "missing"
        return "fail" if self.failed else "pass"


@dataclass
class Validation:
    plan: Plan
    platform: str
    results: list[EventResult]
    coverage: list[Coverage]
    findings: list[Finding]
    common: dict[str, str] = field(default_factory=dict)   # site-wide parameters

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == ERROR]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == WARNING]

    @property
    def passed(self) -> bool:
        return not self.errors


def _check_value(rule: ParamRule, value: Value, lenient: bool) -> list[tuple[str, str]]:
    """Return (check, message) for every rule the value breaks."""
    is_number = isinstance(value, (int, float)) and not isinstance(value, bool)

    if rule.type == "string":
        if is_number and lenient:
            value = str(value)            # logcat can't tell "25" from 25
        elif not isinstance(value, str):
            return [("wrong_type", f"sent as a number ({value!r}); the plan says text")]
    elif rule.type in ("number", "integer"):
        if not is_number:
            return [("wrong_type", f"sent as text ({value!r}); the plan says {rule.type}")]
        if rule.type == "integer" and not float(value).is_integer():
            return [("wrong_type", f"{value!r} is not a whole number")]
    elif rule.type == "boolean":
        if str(value).lower() not in {"true", "false", "1", "0"}:
            return [("wrong_type", f"{value!r} is not true/false")]

    problems = []
    if rule.allowed is not None and str(value) not in {str(a) for a in rule.allowed}:
        problems.append(("not_allowed", f"{value!r} is not one of {rule.allowed}"))
    if rule.pattern and not rule.pattern.fullmatch(str(value)):
        problems.append(("bad_format", f"{value!r} does not match {rule.pattern.pattern}"))
    if is_number and rule.type in ("number", "integer"):
        if rule.min is not None and value < rule.min:
            problems.append(("out_of_range", f"{value} is below the minimum {rule.min}"))
        if rule.max is not None and value > rule.max:
            problems.append(("out_of_range", f"{value} is above the maximum {rule.max}"))
    return problems


def _check_event(event: Event, rule: EventRule, lenient: bool, common: dict[str, str]) -> list[Finding]:
    found = []
    for name, prule in rule.parameters.items():
        if name not in event.params:
            if prule.required:
                found.append(Finding(ERROR, "missing_param", event.name,
                                     f"required parameter '{name}' was not sent", name, event.time))
            continue
        for check, message in _check_value(prule, event.params[name], lenient):
            found.append(Finding(ERROR, check, event.name, f"{name}: {message}", name, event.time))

    for name in event.params:
        if name not in rule.parameters and name not in IGNORED_PARAMS and name not in common:
            found.append(Finding(WARNING, "unplanned_param", event.name,
                                 f"parameter '{name}' is not in the plan", name, event.time))
    return found


def _duplicate_key(event: Event) -> tuple:
    params = tuple(sorted((k, str(v)) for k, v in event.params.items()))
    return (event.source, event.name, event.page, params, len(event.items))


def validate(events: list[Event], plan: Plan, platform: str | None = None) -> Validation:
    if platform is None:
        platform = SOURCE_PLATFORMS.get(events[0].source, "web") if events else "web"

    events = sorted(events, key=lambda e: e.time)
    common = common_params(events)                       # e.g. all_data, debug_mode
    coverage = {rule.name: Coverage(rule) for rule in plan.expected_on(platform)}
    results: list[EventResult] = []
    findings: list[Finding] = []
    last_seen: dict[tuple, datetime] = {}
    debug: list[Event] = []

    for event in events:
        lenient = event.source == "firebase-app"
        rule = plan.events.get(event.name)

        found = _check_event(event, rule, lenient, common) if rule else []
        if str(event.params.get("debug_mode", "")).lower() in {"true", "1"}:
            debug.append(event)

        key = _duplicate_key(event)
        if key in last_seen and event.time - last_seen[key] <= DUPLICATE_WINDOW:
            found.append(Finding(WARNING, "duplicate", event.name,
                                 "identical event fired twice within 2 seconds (double tagging?)",
                                 time=event.time))
        last_seen[key] = event.time

        if rule:
            status = "fail" if any(f.severity == ERROR for f in found) else "pass"
            if event.name in coverage:
                coverage[event.name].fired += 1
                if status == "fail":
                    coverage[event.name].failed += 1
        elif event.name in AUTOMATIC_EVENTS:
            status = "automatic"
        else:
            status = "unplanned"
            message = "event is not in the tracking plan"
            if len(event.name) >= MAX_NAME:
                message += f"; its name is {len(event.name)} characters, so GA4 has probably cut it off"
            found.append(Finding(WARNING, "unexpected_event", event.name, message, time=event.time))

        results.append(EventResult(event, status, found))
        findings += found

    if debug:                                            # one warning for the whole capture
        findings.insert(0, Finding(WARNING, "debug_mode", debug[0].name,
                                   f"debug_mode is on in {len(debug)} of {len(events)} events; "
                                   "it must be off in production", "debug_mode", debug[0].time))

    for c in coverage.values():
        if c.fired == 0:
            findings.append(Finding(ERROR, "missing_event", c.rule.name,
                                    f"planned for {platform} but never fired: not built yet, or removed"))

    return Validation(plan, platform, results, list(coverage.values()), findings, common)
