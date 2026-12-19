"""Local upload page: drop a capture, see what fires or test it against a plan.

Run:   python -m tagcheck.app
Open:  http://127.0.0.1:8765
Uploads go to a temporary folder that is deleted as soon as the report is made.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from flask import Flask, render_template, request
from werkzeug.utils import secure_filename

from .capture import CaptureError, load_capture
from .inspector import inspect_events
from .plan import PlanError, load_plan
from .report import render_inspection, render_report
from .validate import validate

PLANS = Path(__file__).resolve().parent.parent / "plans"

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 200 * 1024 * 1024      # 200 MB upload limit


def _plans() -> list[str]:
    return sorted(p.name for p in PLANS.glob("*.y*ml"))


def _page(error: str | None = None, status: int = 200):
    return render_template("upload.html", plans=_plans(), error=error), status


def _load_plan(tmp: Path):
    plan_upload = request.files.get("plan_file")
    if plan_upload and plan_upload.filename:
        plan_path = tmp / "plan.yaml"
        plan_upload.save(plan_path)
    else:
        chosen = request.form.get("plan", "")
        if chosen not in _plans():
            raise PlanError("Choose a tracking plan.")
        plan_path = PLANS / chosen
    return load_plan(plan_path)


@app.get("/")
def index():
    return _page()


@app.post("/test")
def test():
    capture = request.files.get("capture")
    if not capture or not capture.filename:
        return _page("Choose a HAR or logcat file first.", 400)
    mode = request.form.get("mode", "inspect")

    try:
        with tempfile.TemporaryDirectory() as tmp:
            capture_path = Path(tmp) / (secure_filename(capture.filename) or "capture")
            capture.save(capture_path)
            events, kind = load_capture(capture_path)
            label = f"{capture.filename} ({kind})"

            if mode == "test":
                validation = validate(events, _load_plan(Path(tmp)))
                return render_report(validation, label, back_link="/")
            return render_inspection(inspect_events(events), label, back_link="/")

    except (CaptureError, PlanError) as exc:
        return _page(str(exc), 400)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8765, debug=False)