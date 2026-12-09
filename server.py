#!/usr/bin/env python3
"""The health tracker's server: one Python process, one SQLite file, one page.

    python3 server.py        # from the repository root

Environment: PORT (8430), HOST (127.0.0.1), HEALTH_DATA_DIR (data/ in the repository root),
HEALTH_CLAUDE_STUB (a stub file that stands in for Claude; see spec/claude-stub.md).

The API lives in the *_api.py modules listed in MODULES; each has ROUTES and may have
init_db(conn). See web.py for what a handler gets and returns.
"""

import datetime as dt
import importlib
import json
import os
import re
import signal
import sqlite3
import subprocess
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from web import ApiError, Raw, Request

ROOT = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("HEALTH_DATA_DIR") or (ROOT / "data")).resolve()
DB_PATH = DATA_DIR / "health.db"
BACKUP_DIR = DATA_DIR / "backups"
KEEP_BACKUPS = 90
HOST = os.environ.get("HOST") or "127.0.0.1"
PORT = int(os.environ.get("PORT") or "8430")
STUB_PATH = os.environ.get("HEALTH_CLAUDE_STUB") or None

# The API modules, in this order. A module whose file does not exist is skipped.
MODULES = ["entries_api", "goals_api", "week_api", "reminders_api", "propose_api", "goals_suggest_api", "ask_api",
           "page_api"]
BODY_LIMIT = 16 * 1024 * 1024      # a photo comes as base64 in the body


# -- the database ------------------------------------------------------------------------------

def connect():
    conn = sqlite3.connect(str(DB_PATH), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


# -- the upgrade from v2 -----------------------------------------------------------------------

SCHEMA_VERSION = 3                 # PRAGMA user_version of a database this version has opened
V2_PRESET_REMINDERS = ("walk", "aerobic", "strength", "long", "fish", "weigh")


def _tables(conn):
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def upgrade_v2():
    """Upgrade a database written by v2, once (spec/api.md, "A database from v2"): first a copy of
    the file as it is to backups/before-v3-<UTC time>.db, then the plan targets and the six preset
    reminders (with their skips) go; everything else stays as it was. A new data folder, or a
    database this version has opened before, is left alone. Raises when the copy fails: then
    nothing is changed and the server does not start."""
    if not DB_PATH.exists():
        return None
    conn = connect()
    try:
        if conn.execute("PRAGMA user_version").fetchone()[0] >= SCHEMA_VERSION:
            return None
        tables = _tables(conn)
        if "entries" not in tables:          # not a database of this app yet
            return None
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        target = BACKUP_DIR / ("before-v3-%s.db" % stamp)
        tmp = BACKUP_DIR / (".before-v3-%s.db.tmp" % stamp)
        dst = sqlite3.connect(str(tmp))
        try:
            conn.backup(dst)
        finally:
            dst.close()
        os.replace(str(tmp), str(target))

        if "plan_targets" in tables:
            conn.execute("DELETE FROM plan_targets")
        if "reminders" in tables:
            marks = ", ".join("?" * len(V2_PRESET_REMINDERS))
            if "reminder_skips" in tables:
                conn.execute("DELETE FROM reminder_skips WHERE reminder_id IN "
                             "(SELECT id FROM reminders WHERE key IN (%s))" % marks, V2_PRESET_REMINDERS)
            conn.execute("DELETE FROM reminders WHERE key IN (%s)" % marks, V2_PRESET_REMINDERS)
        conn.execute("PRAGMA user_version = %d" % SCHEMA_VERSION)
        conn.commit()
        return target
    finally:
        conn.close()


def mark_version():
    conn = connect()
    try:
        conn.execute("PRAGMA user_version = %d" % SCHEMA_VERSION)
        conn.commit()
    finally:
        conn.close()


# -- backups -----------------------------------------------------------------------------------

def snapshot(day=None, replace=True):
    """Write backups/health-YYYY-MM-DD.db (the server's own date) and keep the newest 90."""
    day = day or dt.date.today()
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    target = BACKUP_DIR / ("health-%s.db" % day.isoformat())
    if target.exists() and not replace:
        return target
    tmp = BACKUP_DIR / (".health-%s.db.tmp" % day.isoformat())
    if tmp.exists():
        tmp.unlink()
    src = connect()
    try:
        dst = sqlite3.connect(str(tmp))
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    os.replace(str(tmp), str(target))
    prune()
    return target


def prune():
    names = sorted(p.name for p in BACKUP_DIR.glob("health-*.db")
                   if re.fullmatch(r"health-\d{4}-\d{2}-\d{2}\.db", p.name))
    for name in names[:-KEEP_BACKUPS]:
        try:
            (BACKUP_DIR / name).unlink()
        except OSError:
            pass


def backup_loop():
    while True:
        time.sleep(60)
        try:
            snapshot(replace=False)
        except Exception:                      # a failed snapshot must not stop the server
            traceback.print_exc()


# -- health ------------------------------------------------------------------------------------

def git_commit():
    """The commit the repository is at, or "unknown"."""
    try:
        top = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--show-toplevel"],
                             capture_output=True, text=True, timeout=10)
        head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                              capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    if top.returncode or head.returncode:
        return "unknown"
    if os.path.realpath(top.stdout.strip()) != os.path.realpath(str(ROOT)):
        return "unknown"
    sha = head.stdout.strip()
    return sha if re.fullmatch(r"[0-9a-f]{40}", sha) else "unknown"


def health(req):
    return {"ok": True, "commit": git_commit()}


# -- routing -----------------------------------------------------------------------------------

ROUTES = [("GET", r"/api/health", health)]


def load_modules(conn):
    for name in MODULES:
        try:
            mod = importlib.import_module(name)
        except ModuleNotFoundError as e:
            if e.name == name:
                continue
            raise
        if hasattr(mod, "init_db"):
            mod.init_db(conn)
            conn.commit()
        for method, pattern, handler in getattr(mod, "ROUTES", []):
            ROUTES.append((method.upper(), re.compile(pattern), handler))


def find_route(method, path):
    path_known = False
    for m, pattern, handler in ROUTES:
        if isinstance(pattern, str):
            pattern = re.compile(pattern)
        match = pattern.fullmatch(path)
        if match:
            path_known = True
            if m == method or (method == "HEAD" and m == "GET"):
                return handler, match.groups()
    return None, path_known


class Handler(BaseHTTPRequestHandler):
    server_version = "health-tracker"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (self.log_date_time_string(), fmt % args))

    def do_GET(self):
        self.handle_api("GET")

    def do_HEAD(self):
        self.handle_api("HEAD")

    def do_POST(self):
        self.handle_api("POST")

    def do_PUT(self):
        self.handle_api("PUT")

    def do_PATCH(self):
        self.handle_api("PATCH")

    def do_DELETE(self):
        self.handle_api("DELETE")

    def read_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length > BODY_LIMIT:
            raise ApiError(413, "bad_request", "That is too large to send.")
        raw = self.rfile.read(length) if length else b""
        if not raw.strip():
            return {}
        try:
            body = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ApiError(400, "bad_request", "The request body is not valid JSON.")
        if not isinstance(body, dict):
            raise ApiError(400, "bad_request", "The request body must be a JSON object.")
        return body

    def handle_api(self, method):
        parts = urlsplit(self.path)
        path = parts.path or "/"
        query = {k: v[0] for k, v in parse_qs(parts.query, keep_blank_values=True).items()}
        conn = None
        try:
            body = self.read_body() if method in ("POST", "PUT", "PATCH", "DELETE") else {}
            handler, params = find_route(method, path)
            if handler is None:
                raise ApiError(404, "not_found", "There is nothing at %s." % path)
            conn = connect()
            req = Request(method, path, query, body, params, conn, DATA_DIR, ROOT, STUB_PATH, self.headers)
            result = handler(req)
            conn.commit()
            self.answer(result, head=(method == "HEAD"))
        except ApiError as e:
            if conn is not None:
                conn.rollback()
            self.send_json(e.status, e.body())
        except Exception:
            if conn is not None:
                try:
                    conn.rollback()
                except Exception:
                    pass
            traceback.print_exc()
            self.send_json(500, {"error": {"code": "server_error", "message": "Something went wrong on the server."}})
        finally:
            if conn is not None:
                conn.close()

    def answer(self, result, head=False):
        if isinstance(result, Raw):
            self.send(result.status, result.content_type, result.body, result.headers, head)
            return
        status = 200
        if isinstance(result, tuple):
            status, result = result
        if result is None:
            result = {"ok": True}
        self.send_json(status, result, head)

    def send_json(self, status, obj, head=False):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send(status, "application/json; charset=utf-8", body, {"Cache-Control": "no-store"}, head)

    def send(self, status, content_type, body, headers=None, head=False):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if not head:
            self.wfile.write(body)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    upgrade_v2()
    conn = connect()
    try:
        load_modules(conn)
        conn.commit()
    finally:
        conn.close()
    mark_version()
    snapshot()
    threading.Thread(target=backup_loop, name="backups", daemon=True).start()

    httpd = Server((HOST, PORT), Handler)

    def stop(*_):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    print("health tracker on http://%s:%d (data: %s%s)" % (
        HOST, PORT, DATA_DIR, ", Claude stub" if STUB_PATH else ""), flush=True)
    try:
        httpd.serve_forever()
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
