"""Answer a question about the log with Claude, which reads the log itself through one tool.

Each question gets a fresh in-memory SQLite copy of the log, made from the entries as the API
returns them, and then locked: the only tool, `sql`, runs one read-only statement on that copy.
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
  plan_day INTEGER,          -- day of the plan (the start date is day 1); NULL before the start or with no start date
  plan_week INTEGER,         -- plan week (days 1-7 are week 1); NULL before the start or with no start date
  title TEXT,                -- what it was, e.g. 'Brisk walk, 22 min' or 'Weight, 187.4 lb'
  line TEXT,                 -- the one line of feedback shown with the entry
  tags TEXT,                 -- meals and drinks: the plan tags, space separated, e.g. 'fatty_fish refined_carbs:small'
  counts_as TEXT,            -- exercise: 'aerobic' | 'strength' | 'dinner_walk' | 'none'
  minutes INTEGER,           -- exercise: minutes; NULL while a timer runs or when no duration was logged
  running INTEGER,           -- exercise: 1 while its timer is still running
  pounds REAL,               -- weight: pounds
  source TEXT,               -- 'typed' | 'photo' | 'tap': how the entry was started
  ai_proposed INTEGER,       -- 1 when Claude proposed it and the user saved it
  ai_edited INTEGER          -- 1 when the user changed Claude's proposal before saving
);
CREATE TABLE entry_tags (    -- one row per tag of a meal or drink: join on entry_id = entries.id
  entry_id INTEGER,
  tag TEXT                   -- one tag of the plan's tag set
);
"""

SYSTEM_PROMPT = """You answer questions about a private health log. One person keeps it while following a \
90-day plan to bring triglycerides down with diet and regular exercise, before a fasting retest. You read the \
log with the `sql` tool.

Now: {now} ({weekday}). Today = '{today}'. This calendar week runs Monday '{week_start}' to Sunday '{week_end}'. \
In SQL use these literals, never SQLite's 'now'.
{plan_line}

The `sql` tool runs ONE read-only SQLite statement (SELECT or WITH ... SELECT) on a copy of the log and returns \
at most {max_rows} rows. Tables:

{schema}
At a glance: {glance}

# The plan's rules
{plan_rules}

How to answer:
- Only from the data. Before you say something is not in the log, check. Compute every number you state in SQL \
(sums of minutes, counts of tagged meals, weights); do not count rows by eye. Use a few aggregate queries \
(1 or 2 for a quick question, at most about 8 for a summary).
- "This week" is the calendar week above unless the person says otherwise. Aerobic minutes are the minutes of \
exercise with counts_as = 'aerobic'; a dinner walk or an easy walk adds nothing to them. A sugary drink is a \
drink tagged added_sugar:some or added_sugar:high. Fatty fish servings are meals tagged fatty_fish.
- Quick questions: 1 to 3 short sentences, answer first, tied to the plan's targets. Summaries (for example \
for a doctor): short markdown with ## headings, bullets and small tables: exercise against the targets, the diet \
priorities (sugary drinks, refined carbs, alcohol, fatty fish, fried food, late meals), weight trend, and a few \
questions for the doctor.
- Markdown only: headings, lists, **bold**, simple tables. No HTML, links or images. Do not mention SQL, tables \
or column names.
- No calorie or macro counting. You are not a doctor: general information, not medical advice; no diagnoses or \
medicine doses. Chest pain, unusual breathlessness or dizziness during exercise means stop and call the doctor."""


# ---------- the copy ----------

def _plan_numbers(date: str, start_date: str | None):
    if not start_date:
        return None, None
    try:
        days = (dt.date.fromisoformat(date) - dt.date.fromisoformat(start_date)).days
    except ValueError:
        return None, None
    if days < 0:
        return None, None
    return days + 1, days // 7 + 1


def build_copy(entries: list[dict], start_date: str | None) -> sqlite3.Connection:
    """A fresh in-memory copy of the log, locked read-only."""
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.executescript(SCHEMA)
    rows, tags = [], []
    for e in entries:
        at = str(e.get("at") or "")
        date, clock = at[:10], at[11:16]
        try:
            day = dt.date.fromisoformat(date)
            weekday, week_start = WEEKDAYS[day.weekday()], (day - dt.timedelta(days=day.weekday())).isoformat()
        except ValueError:
            weekday = week_start = None
        plan_day, plan_week = _plan_numbers(date, start_date)
        entry_tags = [str(t) for t in (e.get("tags") or [])]
        ai = e.get("ai") or {}
        running = e.get("running")
        rows.append((e.get("id"), e.get("kind"), at, date, clock, weekday, week_start, plan_day, plan_week,
                     e.get("title"), e.get("line") or "", " ".join(entry_tags) or None,
                     e.get("counts_as") if e.get("kind") == "exercise" else None,
                     e.get("minutes"), (1 if running else 0) if e.get("kind") == "exercise" else None,
                     e.get("pounds"), e.get("source"),
                     1 if ai.get("proposed") else 0, 1 if ai.get("edited") else 0))
        tags += [(e.get("id"), t) for t in entry_tags]
    conn.executemany("INSERT INTO entries VALUES (%s)" % ",".join("?" * 19), rows)
    conn.executemany("INSERT INTO entry_tags VALUES (?, ?)", tags)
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


def system_prompt(conn, now: str, plan: dict | None, plan_rules: str) -> str:
    day = dt.date.fromisoformat(now[:10])
    week_start = day - dt.timedelta(days=day.weekday())
    if plan and plan.get("start_date"):
        plan_line = ("The plan started on %s (day 1). Today is day %s of %s, plan week %s; this week's aerobic "
                     "target is %s minutes. Fasting retest: %s."
                     % (plan["start_date"], plan.get("day"), plan.get("days", 90), plan.get("week"),
                        plan.get("aerobic_target"), plan.get("retest")))
    else:
        plan_line = "The plan's start date has not been set yet."
    return SYSTEM_PROMPT.format(
        now=now, weekday=WEEKDAYS[day.weekday()], today=day.isoformat(), week_start=week_start.isoformat(),
        week_end=(week_start + dt.timedelta(days=6)).isoformat(), plan_line=plan_line, max_rows=MAX_ROWS,
        schema=SCHEMA, glance=glance(conn), plan_rules=plan_rules.strip())


def user_message(question: str, history: list[dict]) -> str:
    lines = []
    if history:
        lines.append("Earlier in this conversation, oldest first (for context; the log may have changed since):")
        for turn in history:
            lines += ["Q: " + turn["q"], "A: " + turn["a"], ""]
    lines.append("Question: " + question)
    return "\n".join(lines)


# ---------- entry point ----------

def answer(*, question: str, history: list[dict], entries: list[dict], plan: dict | None, plan_rules: str,
           now: str) -> dict:
    """{"answer", "queries", "elapsed_ms"} for one question. Raises claude_ai.ClaudeError."""
    started = time.monotonic()
    conn = build_copy(entries, (plan or {}).get("start_date"))
    try:
        text, queries = claude_ai.ask(system_prompt(conn, now, plan, plan_rules),
                                      user_message(question, history[-HISTORY_TURNS:]),
                                      run_sql=lambda q: run_sql(conn, q))
    finally:
        conn.close()
    return {"answer": text.strip(), "queries": queries, "elapsed_ms": int((time.monotonic() - started) * 1000)}
