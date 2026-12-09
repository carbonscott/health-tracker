"""Shared helpers for the acceptance suite. Standard library only.

The suite starts the real server from the repository root, on a free port, with its own data
folder and with Claude replaced by a stub file (spec/claude-stub.md), and talks to it over
HTTP, as the page does. Run it from the repository root:

    python3 -m unittest discover -s tests/acceptance
"""

import base64
import glob
import json
import os
import shutil
import socket
import sqlite3
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

FIXTURES = Path(__file__).resolve().parent / "fixtures"
V2_DB = FIXTURES / "v2-health.db"              # a database written by v2 (the app at 0ef75f7)
V2_EXPORT = FIXTURES / "v2-export.json"        # what v2 answered to GET /api/export.json on it

# Words of v2's built-in plan. None may occur in the prompt text of a call to Claude (spec/api.md).
PLAN_WORDS = ["triglyceride", "90-day", "retest", "added_sugar", "refined_carbs", "fatty_fish",
              "dinner_walk", "counts_as"]

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # never through a proxy


class Response:
    def __init__(self, status, body, headers, what):
        self.status, self.body, self.headers, self.what = status, body, headers, what

    @property
    def text(self):
        return self.body.decode("utf-8", "replace")

    def json(self):
        try:
            return json.loads(self.body.decode("utf-8"))
        except ValueError:
            raise AssertionError("%s answered %s with a body that is not JSON: %r"
                                 % (self.what, self.status, self.body[:300]))

    def error_code(self):
        """The code of an error answer: {"error": {"code": ..., "message": ...}}."""
        j = self.json()
        err = j.get("error") if isinstance(j, dict) else None
        if not isinstance(err, dict) or not isinstance(err.get("message"), str) or not err["message"].strip():
            raise AssertionError('%s answered %s without {"error": {"code", "message"}}: %r'
                                 % (self.what, self.status, j))
        return err.get("code")

    def error_message(self):
        self.error_code()
        return self.json()["error"]["message"]


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def git_head():
    """The commit the repository is at, or None when git cannot read this folder as a checkout
    of its own (no git, no .git here, or a worktree whose store is out of reach)."""
    try:
        top = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--show-toplevel"],
                             capture_output=True, text=True, timeout=20)
        head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                              capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    if top.returncode or head.returncode:
        return None
    if os.path.realpath(top.stdout.strip()) != os.path.realpath(str(ROOT)):
        return None
    sha = head.stdout.strip()
    return sha if len(sha) == 40 and all(c in "0123456789abcdef" for c in sha) else None


class Server:
    """One run of server.py with its own data folder and stub file."""

    def __init__(self):
        self.tmp = tempfile.mkdtemp(prefix="health-acc-")
        self.data = os.path.join(self.tmp, "data")       # not created here: the server makes it
        self.stub_path = os.path.join(self.tmp, "stub.json")
        self.proc = None
        self.port = None
        self.log_path = os.path.join(self.tmp, "server.log")
        self.stub([])

    # -- life cycle
    def start(self):
        self.port = free_port()
        env = dict(os.environ)
        for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN"):
            env.pop(name, None)
        env.update(PORT=str(self.port), HOST="127.0.0.1", HEALTH_DATA_DIR=self.data,
                   HEALTH_CLAUDE_STUB=self.stub_path, PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1")
        log = open(self.log_path, "ab")
        try:
            self.proc = subprocess.Popen([sys.executable, "server.py"], cwd=str(ROOT), env=env,
                                         stdout=log, stderr=subprocess.STDOUT)
        finally:
            log.close()
        deadline = time.time() + 30
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise AssertionError("`python3 server.py` (run in the repository root) exited with status %s:\n%s"
                                     % (self.proc.returncode, self.log_tail()))
            try:
                if self.get("/api/health", timeout=5).status == 200:
                    return self
            except OSError:
                pass
            time.sleep(0.1)
        self.stop()
        raise AssertionError("the server did not answer GET /api/health within 30 s:\n" + self.log_tail())

    def stop(self):
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(10)
        self.proc = None

    def restart(self):
        self.stop()
        return self.start()

    def close(self):
        self.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def log_tail(self):
        try:
            with open(self.log_path, "rb") as f:
                return f.read()[-1500:].decode("utf-8", "replace")
        except OSError:
            return "(no server log)"

    # -- HTTP
    def request(self, method, path, body=None, timeout=60):
        url = "http://127.0.0.1:%d%s" % (self.port, path)
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = urllib.request.Request(url, data=data, method=method,
                                     headers={"Content-Type": "application/json"} if data is not None else {})
        what = "%s %s" % (method, path)
        try:
            with _OPENER.open(req, timeout=timeout) as r:
                return Response(r.status, r.read(), r.headers, what)
        except urllib.error.HTTPError as e:
            return Response(e.code, e.read(), e.headers, what)

    def get(self, path, timeout=60):
        return self.request("GET", path, timeout=timeout)

    def post(self, path, body=None, timeout=60):
        return self.request("POST", path, {} if body is None else body, timeout=timeout)

    def patch(self, path, body):
        return self.request("PATCH", path, body)

    def put(self, path, body):
        return self.request("PUT", path, body)

    def delete(self, path):
        return self.request("DELETE", path)

    # -- small steps most tests share
    def create(self, entry):
        r = self.post("/api/entries", entry)
        if r.status != 201:
            raise AssertionError("POST /api/entries %r answered %s: %s" % (entry, r.status, r.text[:300]))
        return r.json()

    def entries(self, query=""):
        r = self.get("/api/entries" + query)
        if r.status != 200:
            raise AssertionError("GET /api/entries%s answered %s: %s" % (query, r.status, r.text[:300]))
        got = r.json().get("entries")
        if not isinstance(got, list):
            raise AssertionError('GET /api/entries%s did not answer {"entries": [...]}: %s' % (query, r.text[:300]))
        return got

    # -- goals (spec/api.md, "Goals")
    def goal(self, fields, now=None):
        """Add a goal: its fields, or the key of a common goal."""
        body = {"common": fields} if isinstance(fields, str) else dict(fields)
        if now is not None:
            body["now"] = now
        r = self.post("/api/goals", body)
        if r.status != 201:
            raise AssertionError("POST /api/goals %r answered %s: %s" % (body, r.status, r.text[:300]))
        return r.json()

    def goals(self):
        r = self.get("/api/goals")
        if r.status != 200:
            raise AssertionError("GET /api/goals answered %s: %s" % (r.status, r.text[:300]))
        got = r.json().get("goals")
        if not isinstance(got, list):
            raise AssertionError('GET /api/goals did not answer {"goals": [...]}: %s' % r.text[:300])
        return got

    def week(self, now):
        r = self.get("/api/week?now=" + now)
        if r.status != 200:
            raise AssertionError("GET /api/week answered %s: %s" % (r.status, r.text[:300]))
        w = r.json()
        if not isinstance(w.get("rows"), list):
            raise AssertionError('GET /api/week did not answer {"rows": [...]}: %s' % r.text[:300])
        return w

    def rows(self, now):
        """The rows of the week, by the name of their goal."""
        return {row["name"]: row for row in self.week(now)["rows"]}

    def remind(self, body):
        r = self.post("/api/reminders", body)
        if r.status != 201:
            raise AssertionError("POST /api/reminders %r answered %s: %s" % (body, r.status, r.text[:300]))
        return r.json()

    def seed_db(self, db_file):
        """Put a database file into the data folder before the first start."""
        os.makedirs(self.data, exist_ok=True)
        shutil.copyfile(str(db_file), os.path.join(self.data, "health.db"))

    # -- the Claude stub (spec/claude-stub.md)
    def stub(self, replies):
        tmp = self.stub_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"replies": replies}, f)
        os.replace(tmp, self.stub_path)

    # -- the database file
    def db_files(self):
        return sorted(glob.glob(os.path.join(self.data, "health.db*")))

    def db_dump(self):
        """Every row of every table of <data>/health.db, read from a copy of the file."""
        db = os.path.join(self.data, "health.db")
        if not os.path.isfile(db):
            raise AssertionError("the database file health.db is not in the data folder (%s holds: %s)"
                                 % (self.data, sorted(os.listdir(self.data)) if os.path.isdir(self.data) else "nothing"))
        return dump_db(db)

    def db_query(self, sql):
        """The rows one SELECT gives on a copy of <data>/health.db."""
        return query_db(os.path.join(self.data, "health.db"), sql)


def query_db(db_file, sql, args=()):
    """Run one SELECT on a copy of a database file (with its side files), never on the file itself."""
    copy = tempfile.mkdtemp(prefix="health-acc-db-")
    try:
        for f in glob.glob(str(db_file) + "*"):
            shutil.copy2(f, copy)
        conn = sqlite3.connect(os.path.join(copy, os.path.basename(str(db_file))))
        try:
            return conn.execute(sql, args).fetchall()
        finally:
            conn.close()
    finally:
        shutil.rmtree(copy, ignore_errors=True)


def db_tables(db_file):
    return [r[0] for r in query_db(
        db_file, "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]


def db_columns(db_file, table):
    return [r[1] for r in query_db(db_file, 'PRAGMA table_info("%s")' % table.replace('"', '""'))]


def dump_db(db_file):
    """Every row of every table of a database file, read from a copy of the file."""
    out = []
    for t in db_tables(db_file):
        rows = query_db(db_file, 'SELECT * FROM "%s"' % t.replace('"', '""'))
        out.append((t, sorted(repr(r) for r in rows)))
    return out


def link(goal, amount=1):
    """A link from an entry to a goal, as a request carries it."""
    return {"id": goal["id"], "amount": amount}


def links(entry):
    """The links of an entry the server returned, as (goal name, amount) pairs."""
    return [(l["name"], l["amount"]) for l in (entry.get("goals") or [])]


def plan_word_replies(purpose):
    """Stub replies that are taken only when a word of v2's plan is in the prompt. Put them first."""
    out = []
    for word in PLAN_WORDS:
        mark = "V2 PLAN WORD IN THE PROMPT: " + word
        if purpose == "ask":
            out.append({"for": "ask", "match": [word], "answer": mark})
        elif purpose == "goals":
            out.append({"for": "goals", "match": [word], "structured": {"goals": [
                {"name": mark, "kind": "more", "target": 1, "unit": "x", "counts": "", "from": mark}]}})
        else:
            out.append({"for": "propose", "match": [word], "structured": {"reading": mark, "proposals": []}})
    return out


def png_bytes(width=96, height=64):
    """A small, valid PNG made here: plain coloured bands, no real photo."""
    rows = []
    for y in range(height):
        row = bytearray([0])
        for x in range(width):
            row += bytes(((x * 2 + 40) % 256, (y * 3 + 90) % 256, ((x + y) * 2) % 256))
        rows.append(bytes(row))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))


# A small, valid JPEG (96 x 64, drawn shapes, no real photo), as base64.
JPEG_B64 = (
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAA4KCw0LCQ4NDA0QDw4RFiQXFhQUFiwgIRokNC43NjMuMjI6QVNGOj1OPjIySGJJTlZY"
    "XV5dOEVmbWVabFNbXVn/2wBDAQ8QEBYTFioXFypZOzI7WVlZWVlZWVlZWVlZWVlZWVlZWVlZWVlZWVlZWVlZWVlZWVlZWVlZWVlZ"
    "WVlZWVlZWVn/wAARCABAAGADASIAAhEBAxEB/8QAGwABAAMBAQEBAAAAAAAAAAAAAAMFBgQCBwH/xAAtEAACAgECAwYGAwEAAAAA"
    "AAABAgADBAURITFBBhJRYXGxEzI1c8HRUmORof/EABgBAAMBAQAAAAAAAAAAAAAAAAACAwQB/8QAHxEAAgMAAgMBAQAAAAAAAAAA"
    "AAECAxESIQQUMUFR/9oADAMBAAIRAxEAPwDZxEqtc1Q4FS11bG+wHY/wHjt7Rm8Jt4WsT55fkW5Npsvsaxz1Y8vTwE6tP1XJwGUI"
    "5ekHjUx4beXhz6ROYnM3MSLHvTJx67qzujjceXl6yWOOIiIAInh7ET5mAhLUc7KwJnNW4d4vNPcRE6cExXaFmbWbgSSFCgAnkO6D"
    "+ZtZSdodMfLRcigd62sbMvVl8vMcfXeLJahZLUZKJ6ZWRirAqynYgjYgybDw7820V0IW47Fui+p6SRI03ZZmbTHBJIW0gAnkNgfz"
    "LqQYeMuJiVUJxCDbfxPU/wCyeWXSLLpCRX2fDr3HzHgJLOXMB2Q9BvFm2otopWk5JM5SdzuecRExm47ca0upVjuw/wCiTzjwwfiM"
    "egE7JrrbcezFYkpdCJVRG5CYd9uLj3sGuoqsYDbd0BO0krrSpAlaKiDkqjYCVkQ0MLWJVRDkGFrKh+0GkupU5XA/1v8AqepgJSCU"
    "t0jbY68w2LazpwPDJDDx7jfqfg1nTyeOSB5lG/Ux8RfWgc96z+I3lWvaTWndGV6n4b/qWtViXVJbWe8jqGU7cweU+XTb4H0/G+0v"
    "sI0oqC6O12ysb06IiJEuIiIAIiIAJgJv5gJer9Mvk/giIljKJt8D6fjfaX2ExE2+B9PxvtL7CSt+I0eP9Z//2Q=="
)


def jpeg_bytes():
    return base64.b64decode(JPEG_B64)


def b64(raw):
    return base64.b64encode(raw).decode("ascii")


def repo_files():
    """Every file of the repository folder, without Git's store and Python's caches."""
    found = set()
    for base, dirs, files in os.walk(str(ROOT)):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__")]
        for f in files:
            if not f.endswith(".pyc"):
                found.add(os.path.relpath(os.path.join(base, f), str(ROOT)))
    return found
