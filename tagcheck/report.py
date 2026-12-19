"""Write the HTML reports: the plan comparison and the inspect view."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .inspector import Inspection, describe_gcs
from .plan import AUTOMATIC_EVENTS
from .validate import Validation

TEMPLATES = Path(__file__).parent / "templates"
ICONS = {
    "pass": "✓", "fail": "✗", "missing": "!", "unplanned": "?",
    "automatic": "·", "error": "✗", "warning": "!",
}
SOURCES = {"ga4-web": "GA4 web", "firebase-app": "Firebase app"}


def _environment() -> Environment:
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(["html"]))
    env.filters["clock"] = lambda t: t.astimezone().strftime("%H:%M:%S") if t else ""
    return env


def _now() -> str:
    return datetime.now().strftime("%d %b %Y %H:%M")


def render_report(validation: Validation, capture_name: str = "", back_link: str = "") -> str:
    v = validation
    counts = {
        "planned": len(v.coverage),
        "passed": sum(c.status == "pass" for c in v.coverage),
        "failed": sum(c.status == "fail" for c in v.coverage),
        "missing": sum(c.status == "missing" for c in v.coverage),
        "errors": len(v.errors),
        "warnings": len(v.warnings),
        "events": len(v.results),
    }
    return _environment().get_template("report.html").render(
        v=v, counts=counts, icons=ICONS, capture=capture_name,
        back_link=back_link, generated=_now(),
    )


def render_inspection(inspection: Inspection, capture_name: str = "", back_link: str = "") -> str:
    return _environment().get_template("inspect.html").render(
        i=inspection, capture=capture_name, back_link=back_link, generated=_now(),
        sources=SOURCES, automatic=AUTOMATIC_EVENTS, gcs=describe_gcs,
    )


def write_report(validation: Validation, out_path: str | Path, capture_name: str = "") -> Path:
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_report(validation, capture_name), encoding="utf-8")
    return out