"""Answer a question about the log with Claude, which reads the log itself through one tool.

Each question gets a fresh in-memory SQLite copy of the log, made from the entries and the goals
as the API returns them (with the links between them, and without what v2 stored for its plan),
and then locked: the only tool, `sql`, runs one read-only statement on that copy.
Claude never sees the database file, and nothing it runs can change the log.
"""

from __future__ import annotations

import datetime as dt
import re
import sqlite3
import time

import claude_ai

QUERY_SECONDS = 2.0      # per statement
MAX_ROWS = 200           # rows returned per statement
MAX_CELL = 300           # characters per value in the tool's text
MAX_OUTPUT = 20_000      # characters per tool result
HISTORY_TURNS = 6        # earlier questions of the thread passed to Claude

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

# The copy Claude queries. The comments are the documentation Claude reads (sent in the prompt).
SCHEMA = """\
CREATE TABLE entries (       -- one row per log entry
  id INTEGER PRIMARY KEY,
  kind TEXT,                 -- 'meal' | 'drink' | 'exercise' | 'weight'
  at TEXT,                   -- when it happened, the user's wall clock: 'YYYY-MM-DDTHH:MM'
  date TEXT,                 -- 'YYYY-MM-DD' (the date part of at)
  time TEXT,                 -- 'HH:MM'
  weekday TEXT,              -- 'Monday' ... 'Sunday'
  week_start TEXT,           -- the Monday of the calendar week (Monday to Sunday) that holds date
  title TEXT,                -- what it was, e.g. 'Brisk walk, 22 min' or 'Weight, 187.4 lb'
  line TEXT,                 -- the one line of feedback shown with the entry
  minutes INTEGER,           -- exercise: minutes; NULL while a timer runs or when no duration was logged
  running INTEGER,           -- exercise: 1 while its timer is still running
  pounds REAL,               -- weight: pounds
  source TEXT,               -- 'typed' | 'photo' | 'tap': how the entry was started
  ai_proposed INTEGER,       -- 1 when Claude proposed it and the user saved it
  ai_edited INTEGER          -- 1 when the user changed Claude's proposal before saving
);
CREATE TABLE goals (         -- the user's goals, in the user's order (position)
  id INTEGER PRIMARY KEY,
  position INTEGER,          -- 1 is the first goal in the user's order
  name TEXT,                 -- e.g. 'Brisk walking'
  kind TEXT,                 -- 'more' (do more of it) | 'less' (do less of it) | 'number' (a number to log: the weights)
  target INTEGER,            -- more and less: the weekly target in unit; NULL for a number
  unit TEXT,                 -- e.g. 'min', 'servings', 'drinks', 'lb'
  direction TEXT,            -- number: 'down' | 'up' | 'either', the way the number should go; NULL otherwise
  counts TEXT,               -- the user's own words for what counts toward the goal
  rule TEXT,                 -- the goal in one line, e.g. 'At least 150 min a week'
  since TEXT                 -- 'YYYY-MM-DD', the day the goal was added
);
CREATE TABLE entry_goals (   -- one row per link: what an entry counts toward. join entry_id = entries.id, goal_id = goals.id
  entry_id INTEGER,
  goal_id INTEGER,
  amount REAL                -- how much of the goal's unit the entry adds (22 brisk minutes, 1 serving, 1 drink)
);
"""

SYSTEM_PROMPT = """You answer questions about a private health log. One person keeps it, with goals of \
their own (below); the app follows no plan of its own, so measure only against those goals. You read the log \
with the `sql` tool.

Now: {now} ({weekday}). Today = '{today}'. This calendar week runs Monday '{week_start}' to Sunday '{week_end}'. \
In SQL use these literals, never SQLite's 'now'.

The `sql` tool runs ONE read-only SQLite statement (SELECT or WITH ... SELECT) on a copy of the log and returns \
at most {max_rows} rows. Tables:

{schema}
At a glance: {glance}

# The user's goals
{goals}

How to answer:
- Only from the data. Before you say something is not in the log, check. Compute every number you state in SQL \
(sums of amounts and minutes, counts, weights); do not count rows by eye. Use a few aggregate queries \
(1 or 2 for a quick question, at most about 8 for a summary).
- "This week" is the calendar week above unless the person says otherwise. A goal's count for a week is the sum \
of the amounts in entry_goals of that week's entries linked to it; an entry with no link counts toward nothing. \
A goal of kind 'number' is the weights: the weight entries.
- Quick questions: 1 to 3 short sentences, answer first, tied to the user's goals. With no goals, describe what \
was logged and judge nothing. Summaries (for example for a doctor): short markdown with ## headings, bullets and \
small tables: each goal against its target, the weight trend, and a few questions for the doctor.
- Markdown only: headings, lists, **bold**, simple tables. No HTML, links or images. Do not mention SQL, tables \
or column names.
- No calorie or macro counting. You are not a doctor: general information, not medical advice; no diagnoses or \
medicine doses. Chest pain, unusual breathlessness or dizziness during exercise means stop and call the doctor."""


# ---------- the copy ----------

def build_copy(entries: list[dict], goals: list[dict]) -> sqlite3.Connection:
    """A fresh in-memory copy of the log and the goals, locked read-only."""
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.executescript(SCHEMA)
    rows, links = [], []
    for e in entries:
        at = str(e.get("at") or "")
        date, clock = at[:10], at[11:16]
        try:
            day = dt.date.fromisoformat(date)
            weekday, week_start = WEEKDAYS[day.weekday()], (day - dt.timedelta(days=day.weekday())).isoformat()
        except ValueError:
            weekday = week_start = None
        ai = e.get("ai") or {}
        running = e.get("running")
        rows.append((e.get("id"), e.get("kind"), at, date, clock, weekday, week_start,
                     e.get("title"), e.get("line") or "",
                     e.get("minutes"), (1 if running else 0) if e.get("kind") == "exercise" else None,
                     e.get("pounds"), e.get("source"),
                     1 if ai.get("proposed") else 0, 1 if ai.get("edited") else 0))
        links += [(e.get("id"), l.get("id"), l.get("amount")) for l in (e.get("goals") or [])]
    conn.executemany("INSERT INTO entries VALUES (%s)" % ",".join("?" * 15), rows)
    conn.executemany("INSERT INTO goals VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     [(g["id"], n, g["name"], g["kind"], g.get("target"), g["unit"], g.get("direction"),
                       g.get("counts") or "", g.get("rule"), g.get("since")) for n, g in enumerate(goals, 1)])
    conn.executemany("INSERT INTO entry_goals VALUES (?, ?, ?)", links)
    conn.commit()
    lock(conn)
    return conn


def lock(conn: sqlite3.Connection) -> None:
    """Make the connection read-only for good: reads only, no PRAGMA, ATTACH or writes, small limits."""
    conn.execute("PRAGMA query_only = ON")
    conn.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
    conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1_000_000)
    conn.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 20_000)
    allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}

    def authorize(action, arg1, arg2, db_name, source):
        if action == sqlite3.SQLITE_FUNCTION and arg2 == "load_extension":
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY

    conn.set_authorizer(authorize)


LEADING_COMMENTS = re.compile(r"^(\s*(--[^\n]*|/\*.*?\*/))*", re.S)


def run_sql(conn: sqlite3.Connection, query: str, seconds: float = QUERY_SECONDS) -> tuple[str, bool]:
    """Run one read-only statement; (compact text for Claude, is_error)."""
    query = str(query or "").strip().rstrip(";").strip()
    if not LEADING_COMMENTS.sub("", query).lstrip(" \t\r\n(").lower().startswith(("select", "with", "values")):
        return "Not allowed: the log is read-only; only one SELECT (or WITH ... SELECT) statement works.", True
    deadline = time.monotonic() + seconds
    conn.set_progress_handler(lambda: time.monotonic() > deadline, 1000)
    try:
        cur = conn.execute(query)
        rows = cur.fetchmany(MAX_ROWS + 1)
        cols = [d[0] for d in cur.description or []]
        cur.close()
    except (sqlite3.Error, sqlite3.Warning, OverflowError, ValueError) as e:
        if "interrupted" in str(e):
            return "Query stopped: it ran longer than %g s. Simplify it." % seconds, True
        if "not authorized" in str(e) or "authorization denied" in str(e):
            return "Not allowed: the log is read-only; only SELECT statements work.", True
        return "SQL error: %s" % e, True
    finally:
        conn.set_progress_handler(None, 0)
    if not rows:
        return " | ".join(cols) + "\n(no rows)", False
    lines = [" | ".join(cols)] + [" | ".join(_cell(v) for v in row) for row in rows[:MAX_ROWS]]
    if len(rows) > MAX_ROWS:
        lines.append("(stopped at %d rows: aggregate or add LIMIT)" % MAX_ROWS)
    text = "\n".join(lines)
    if len(text) > MAX_OUTPUT:
        text = text[:MAX_OUTPUT] + "\n(output cut: select fewer columns or rows)"
    return text, False


def _cell(v) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, float):
        return ("%.2f" % v).rstrip("0").rstrip(".")
    if isinstance(v, bytes):
        return "<%d bytes>" % len(v)
    s = " ".join(str(v).split())
    return s if len(s) <= MAX_CELL else s[:MAX_CELL] + "..."


# ---------- the prompt ----------

def glance(conn: sqlite3.Connection) -> str:
    n, first, last = conn.execute("SELECT count(*), min(at), max(at) FROM entries").fetchone()
    if not n:
        return "the log is empty."
    kinds = dict(conn.execute("SELECT kind, count(*) FROM entries GROUP BY kind").fetchall())
    parts = ["%d entries from %s to %s: %d meals, %d drinks, %d exercise, %d weights."
             % (n, first, last, kinds.get("meal", 0), kinds.get("drink", 0), kinds.get("exercise", 0),
                kinds.get("weight", 0))]
    for title, at in conn.execute("SELECT title, at FROM entries WHERE running = 1 ORDER BY at"):
        parts.append("Timer running: %s since %s." % (title, at))
    return " ".join(parts)


def system_prompt(conn, now: str, goals: list[dict]) -> str:
    day = dt.date.fromisoformat(now[:10])
    week_start = day - dt.timedelta(days=day.weekday())
    return SYSTEM_PROMPT.format(
        now=now, weekday=WEEKDAYS[day.weekday()], today=day.isoformat(), week_start=week_start.isoformat(),
        week_end=(week_start + dt.timedelta(days=6)).isoformat(), max_rows=MAX_ROWS,
        schema=SCHEMA, glance=glance(conn), goals=claude_ai.goals_text(goals))


def user_message(question: str, history: list[dict]) -> str:
    lines = []
    if history:
        lines.append("Earlier in this conversation, oldest first (for context; the log may have changed since):")
        for turn in history:
            lines += ["Q: " + turn["q"], "A: " + turn["a"], ""]
    lines.append("Question: " + question)
    return "\n".join(lines)


# ---------- entry point ----------

def answer(*, question: str, history: list[dict], entries: list[dict], goals: list[dict], now: str) -> dict:
    """{"answer", "queries", "elapsed_ms"} for one question. Raises claude_ai.ClaudeError."""
    started = time.monotonic()
    conn = build_copy(entries, goals)
    try:
        text, queries = claude_ai.ask(system_prompt(conn, now, goals),
                                      user_message(question, history[-HISTORY_TURNS:]),
                                      run_sql=lambda q: run_sql(conn, q))
    finally:
        conn.close()
    return {"answer": text.strip(), "queries": queries, "elapsed_ms": int((time.monotonic() - started) * 1000)}
