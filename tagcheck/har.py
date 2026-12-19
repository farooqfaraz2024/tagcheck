"""Read HAR files (Chrome, Proxyman or Charles export) into a clean list of requests.

Only the fields the tool needs are kept. Headers and cookies are never copied,
and token-like URL parameters are masked, so no login data reaches the reports.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

# URL parameters whose values are replaced before anything else sees them.
SENSITIVE_PARAMS = {
    "token", "access_token", "id_token", "refresh_token", "auth", "session",
    "sessionid", "password", "otp", "key", "api_key", "apikey", "msisdn",
}
MASK = "[REDACTED]"


@dataclass
class Request:
    """One network request from the capture."""
    time: datetime
    method: str
    url: str                       # URL with sensitive values masked
    host: str
    path: str
    query: list[tuple[str, str]]   # decoded URL parameters, in order
    body: str                      # request body text ("" if none)
    status: int                    # response status (0 = no response recorded)


def _mask(pairs: list[tuple[str, str]]) -> list[tuple[str, str]]:
    return [(k, MASK if k.lower() in SENSITIVE_PARAMS else v) for k, v in pairs]


def _parse_time(text: str) -> datetime:
    # HAR times look like 2026-12-19T00:30:12.345Z
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def load_har(path: str | Path) -> list[Request]:
    """Return every request in the HAR file, oldest first."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    entries = data.get("log", {}).get("entries", [])

    requests = []
    for entry in entries:
        req = entry.get("request", {})
        parts = urlsplit(req.get("url", ""))
        query = _mask(parse_qsl(parts.query, keep_blank_values=True))
        body = (req.get("postData") or {}).get("text") or ""

        requests.append(Request(
            time=_parse_time(entry["startedDateTime"]),
            method=req.get("method", "GET").upper(),
            url=parts._replace(query=urlencode(query)).geturl(),
            host=parts.hostname or "",
            path=parts.path,
            query=query,
            body=body,
            status=(entry.get("response") or {}).get("status", 0),
        ))

    requests.sort(key=lambda r: r.time)
    return requests
