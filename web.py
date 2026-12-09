"""Shared HTTP plumbing for the health tracker's API modules. Standard library only.

Every *_api.py module exposes ROUTES = [(METHOD, regex, handler), ...]. server.py matches the
regex against the whole path, builds a Request and calls handler(req). A handler returns:

- a dict (sent as 200 JSON), or
- (status, dict) (sent as JSON with that status), or
- Raw(status, content_type, body_bytes, headers) for anything that is not JSON.

Raising ApiError (or calling bad_request / not_found, which raise) answers
{"error": {"code": ..., "message": ...}} with the error's status.
"""

import datetime as dt
import re


class ApiError(Exception):
    """An answer of status >= 400 with {"error": {"code", "message"}}."""

    def __init__(self, status, code, message):
        super().__init__(message)
        self.status = int(status)
        self.code = code
        self.message = message

    def body(self):
        return {"error": {"code": self.code, "message": self.message}}


def bad_request(message):
    """Raise a 400 bad_request. (`raise bad_request(...)` works too.)"""
    raise ApiError(400, "bad_request", message)


def not_found(message="There is no such thing here."):
    """Raise a 404 not_found. (`raise not_found(...)` works too.)"""
    raise ApiError(404, "not_found", message)


class Raw:
    """A non-JSON answer: the page, a script, the CSV export, an icon."""

    def __init__(self, status, content_type, body, headers=None):
        self.status = int(status)
        self.content_type = content_type
        self.body = body if isinstance(body, bytes) else str(body).encode("utf-8")
        self.headers = dict(headers or {})


# -- times ----------------------------------------------------------------------------------

_TIME_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})(?::\d{2}(?:\.\d+)?)?$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_HHMM_RE = re.compile(r"^\d{2}:\d{2}$")


def parse_time(value):
    """'YYYY-MM-DDTHH:MM' (seconds dropped) for a valid wall-clock time, else None."""
    if not isinstance(value, str):
        return None
    m = _TIME_RE.match(value.strip())
    if not m:
        return None
    text = "%sT%s" % (m.group(1), m.group(2))
    try:
        dt.datetime.strptime(text, "%Y-%m-%dT%H:%M")
    except ValueError:
        return None
    return text


def parse_date(value):
    """'YYYY-MM-DD' for a valid date, else None."""
    if not isinstance(value, str) or not _DATE_RE.match(value.strip()):
        return None
    try:
        return dt.date.fromisoformat(value.strip()).isoformat()
    except ValueError:
        return None


def parse_hhmm(value):
    """'HH:MM' for a valid clock time of day, else None."""
    if not isinstance(value, str) or not _HHMM_RE.match(value.strip()):
        return None
    h, m = value.strip().split(":")
    if int(h) > 23 or int(m) > 59:
        return None
    return value.strip()


def clock_now():
    """The server's own wall clock, 'YYYY-MM-DDTHH:MM'."""
    return dt.datetime.now().strftime("%Y-%m-%dT%H:%M")


def to_datetime(text):
    """datetime of a 'YYYY-MM-DDTHH:MM' string."""
    return dt.datetime.strptime(text, "%Y-%m-%dT%H:%M")


# -- the request ----------------------------------------------------------------------------

class Request:
    """What a handler gets.

    .method .path .query (dict of first values) .body (parsed JSON dict, {} when none)
    .params (the regex groups) .now ('YYYY-MM-DDTHH:MM' from ?now= or body "now", else the
    server's clock; a bad value is a bad_request) .today ('YYYY-MM-DD' of .now)
    .conn (sqlite3 connection, row_factory=sqlite3.Row; committed when the handler returns,
    rolled back when it raises) .data_dir (Path) .root (Path of the repository)
    .stub_path (str or None) .headers (the request headers)
    """

    def __init__(self, method, path, query, body, params, conn, data_dir, root, stub_path, headers=None):
        self.method = method
        self.path = path
        self.query = query
        self.body = body
        self.params = params
        self.conn = conn
        self.data_dir = data_dir
        self.root = root
        self.stub_path = stub_path
        self.headers = headers
        self._now = None

    @property
    def now(self):
        if self._now is None:
            raw = self.query.get("now")
            if raw is None and isinstance(self.body, dict):
                raw = self.body.get("now")
            if raw is None or raw == "":
                self._now = clock_now()
            else:
                parsed = parse_time(raw)
                if parsed is None:
                    bad_request("The time `now` must look like 2026-12-09T15:12.")
                self._now = parsed
        return self._now

    @property
    def today(self):
        return self.now[:10]
