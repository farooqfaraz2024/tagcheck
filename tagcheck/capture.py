"""Detect what kind of capture a file is, and load its events."""
from __future__ import annotations

import json
from pathlib import Path

from .events import Event
from .ga4 import decode_ga4
from .har import load_har
from .logcat import load_logcat


class CaptureError(ValueError):
    """The file can't be read as a capture, or holds no analytics events."""


def load_capture(path: str | Path) -> tuple[list[Event], str]:
    """Return (events, kind) where kind is 'HAR' or 'logcat'."""
    path = Path(path)
    start = path.read_text(encoding="utf-8", errors="replace").lstrip("\ufeff \r\n\t")[:1]

    if start == "[":
        raise CaptureError("This looks like a Charles session file. In Charles, use "
                           "File → Export Session… → HTTP Archive (.har) and upload that.")

    if start == "{":
        try:
            requests = load_har(path)
        except (json.JSONDecodeError, KeyError) as exc:
            raise CaptureError(f"{path.name} is JSON but not a valid HAR file.") from exc
        events = decode_ga4(requests)
        if not events:
            raise CaptureError(f"{path.name} has {len(requests)} requests but no GA4 hits "
                               "(/g/collect). Start recording before the page loads.")
        return events, "HAR"

    events = load_logcat(path)
    if not events:
        raise CaptureError(f"{path.name} has no Firebase events. Turn on verbose logging "
                           "(adb shell setprop log.tag.FA VERBOSE) and capture again.")
    return events, "logcat"
