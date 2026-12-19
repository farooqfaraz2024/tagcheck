"""Load a tracking plan (the same YAML format as tracking-plan-as-code)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

TYPES = {"string", "number", "integer", "boolean"}

# Sent by GA4 / Firebase on their own. Never "unexpected" unless the plan lists them.
AUTOMATIC_EVENTS = {
    "page_view", "screen_view", "session_start", "first_visit", "first_open",
    "user_engagement", "scroll", "click", "file_download", "form_start",
    "form_submit", "video_start", "video_progress", "video_complete",
    "view_search_results", "app_remove", "app_update", "os_update",
    "notification_receive", "notification_open", "notification_dismiss",
    "notification_foreground",
}

# Which plan platform each capture source represents.
SOURCE_PLATFORMS = {"ga4-web": "web", "firebase-app": "android"}

MAX_NAME = 40       # GA4 limit for event and parameter names
MAX_PARAMS = 25     # GA4 limit for parameters per event


class PlanError(ValueError):
    """The plan file itself is wrong."""


@dataclass
class ParamRule:
    name: str
    type: str = "string"
    required: bool = False
    allowed: list | None = None
    pattern: re.Pattern | None = None
    min: float | None = None
    max: float | None = None
    description: str = ""


@dataclass
class EventRule:
    name: str
    description: str = ""
    trigger: str = ""
    platforms: list[str] = field(default_factory=list)
    parameters: dict[str, ParamRule] = field(default_factory=dict)


@dataclass
class Plan:
    journey: str
    owner: str
    events: dict[str, EventRule]
    warnings: list[str] = field(default_factory=list)

    def expected_on(self, platform: str) -> list[EventRule]:
        """Events the plan says must fire on this platform (no platforms = all)."""
        return [e for e in self.events.values()
                if not e.platforms or platform in e.platforms]


def _param(event: str, name: str, spec: dict | None) -> ParamRule:
    spec = spec or {}
    kind = spec.get("type", "string")
    if kind not in TYPES:
        raise PlanError(f"{event}.{name}: unknown type '{kind}' (use one of {sorted(TYPES)})")

    pattern = spec.get("pattern")
    try:
        compiled = re.compile(pattern) if pattern else None
    except re.error as exc:
        raise PlanError(f"{event}.{name}: bad pattern {pattern!r}: {exc}") from exc

    return ParamRule(
        name=name,
        type=kind,
        required=bool(spec.get("required", False)),
        allowed=spec.get("allowed"),
        pattern=compiled,
        min=spec.get("min"),
        max=spec.get("max"),
        description=spec.get("description", ""),
    )


def load_plan(path: str | Path) -> Plan:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    if not isinstance(data.get("events"), dict) or not data["events"]:
        raise PlanError(f"{path}: no 'events' section found")

    plan = Plan(journey=data.get("journey", Path(path).stem),
                owner=data.get("owner", ""), events={})

    for name, spec in data["events"].items():
        spec = spec or {}
        params = {p: _param(name, p, s)
                  for p, s in (spec.get("parameters") or {}).items()}
        plan.events[name] = EventRule(
            name=name,
            description=spec.get("description", ""),
            trigger=spec.get("trigger", ""),
            platforms=list(spec.get("platforms") or []),
            parameters=params,
        )

        # GA4's own limits: catch them in the plan, before a developer builds it.
        if len(name) > MAX_NAME:
            plan.warnings.append(f"{name}: event name is over {MAX_NAME} characters; GA4 will cut it off")
        if len(params) > MAX_PARAMS:
            plan.warnings.append(f"{name}: {len(params)} parameters; GA4 allows {MAX_PARAMS}")
        for p in params:
            if len(p) > MAX_NAME:
                plan.warnings.append(f"{name}.{p}: parameter name is over {MAX_NAME} characters")

    return plan
