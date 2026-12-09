"""Reminders: the user's own, those added from an idea made from a goal, skips, and the one that
is due (spec/api.md "Reminders"; spec/plan.md "Reminders"). A new data folder has none: v2's six
plan defaults are gone, and so is their key.

Reminders show in the app only: there is no push, subscription or notification endpoint.

Used by week_api: due_reminder(conn, now) for Today, goal_reminder_days(conn) and
skipped_goals(conn, day) for the rows of the week.
"""

import datetime as dt
import json

import entries
import goals
import plan
from web import bad_request, not_found, parse_date, parse_hhmm

SCHEMA = """
CREATE TABLE IF NOT EXISTS reminders (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    key      TEXT UNIQUE,                 -- v2's plan key; NULL in v3, and nothing reads it
    title    TEXT NOT NULL,
    time     TEXT NOT NULL,               -- HH:MM
    days     TEXT NOT NULL,               -- JSON list of weekday numbers, Monday is 0
    enabled  INTEGER NOT NULL DEFAULT 1,
    created  TEXT NOT NULL,
    goal_id  INTEGER,                     -- the goal it was made for, NULL for one the user wrote
    tap      TEXT                         -- the title of the entry Done logs with one tap, or NULL
);
CREATE TABLE IF NOT EXISTS reminder_skips (
    reminder_id INTEGER NOT NULL REFERENCES reminders(id) ON DELETE CASCADE,
    date        TEXT NOT NULL,            -- YYYY-MM-DD
    PRIMARY KEY (reminder_id, date)
);
"""

TITLE_MAX = 200

# spec/plan.md, "Reminders": the idea of each common goal (by its name and kind): title, time, days, tap
IDEAS = {
    ("brisk walking", "more"): ("Brisk walk", "17:30", [0, 2, 5, 6], None),
    ("strength", "more"): ("Strength session", "18:00", [1, 4], "Strength session"),
    ("dinner walk", "more"): ("Dinner walk", "19:30", plan.EVERY_DAY, "Walk after dinner"),
    ("fish", "more"): ("Plan a fish meal", "11:30", [2, 5], None),
    ("weight", "number"): ("Weigh in", "07:00", plan.EVERY_DAY, None),
}
DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def init_db(conn):
    plan.init_db(conn)
    conn.executescript(SCHEMA)
    cols = [r[1] for r in conn.execute("PRAGMA table_info(reminders)")]
    for col, decl in (("goal_id", "INTEGER"), ("tap", "TEXT")):      # a v2 database
        if col not in cols:
            conn.execute("ALTER TABLE reminders ADD COLUMN %s %s" % (col, decl))


def idea_for(goal):
    """The reminder idea made from a goal, or None for a `less` goal."""
    if goal["kind"] not in ("more", "number"):
        return None
    title, time, days, tap = IDEAS.get((goal["name"].casefold(), goal["kind"]),
                                       (goal["name"], "18:00", plan.EVERY_DAY, None))
    return {"goal_id": goal["id"], "goal": goal["name"], "title": title, "time": time, "days": list(days), "tap": tap}


def ideas(conn):
    have = {r[0] for r in conn.execute("SELECT DISTINCT goal_id FROM reminders WHERE goal_id IS NOT NULL")}
    out = []
    for g in goals.list_goals(conn):
        idea = idea_for(g)
        if idea is not None:
            idea["added"] = g["id"] in have
            out.append(idea)
    return out


# -- shapes ----------------------------------------------------------------------------------

def _clock(hhmm):
    h, m = int(hhmm[:2]), hhmm[3:]
    return "%d:%s %s" % (h % 12 or 12, m, "PM" if h >= 12 else "AM")


def days_text(days):
    days = sorted(days)
    if days == plan.EVERY_DAY:
        return "Every day"
    if days == [0, 1, 2, 3, 4]:
        return "Weekdays"
    if days == [5, 6]:
        return "Weekends"
    names = [DAY_NAMES[d] for d in days]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _shape(row):
    days = json.loads(row["days"])
    return {
        "id": row["id"],
        "key": None,
        "own": True,
        "title": row["title"],
        "time": row["time"],
        "days": days,
        "enabled": bool(row["enabled"]),
        "goal_id": row["goal_id"],
        "tap": row["tap"],
        "when": "%s, %s" % (days_text(days), _clock(row["time"])),
    }


def _rows(conn):
    """The user's reminders, oldest first."""
    return conn.execute("SELECT * FROM reminders ORDER BY id").fetchall()


def _row(conn, rid):
    row = conn.execute("SELECT * FROM reminders WHERE id = ?", (int(rid),)).fetchone()
    if row is None:
        not_found("There is no reminder %s." % rid)
    return row


def all_reminders(conn, now=None):
    return [_shape(r) for r in _rows(conn)]


# -- due -------------------------------------------------------------------------------------

def _done_goals(conn, day):
    """The goals whose reminders the entries of `day` make done (spec/plan.md, "Reminders"): a
    `more` goal with an entry linked to it, a `number` goal when there is a weight entry."""
    log = entries.list_entries(conn, day, day)
    has_weight = any(e["kind"] == "weight" for e in log)
    linked = {l["id"] for e in log for l in e.get("goals") or []}
    done = set()
    for g in goals.list_goals(conn):
        if (g["kind"] == "more" and g["id"] in linked) or (g["kind"] == "number" and has_weight):
            done.add(g["id"])
    return done


def _skipped_ids(conn, day):
    return {r[0] for r in conn.execute("SELECT reminder_id FROM reminder_skips WHERE date = ?", (day,))}


def due_reminder(conn, now):
    """The reminder due at `now` ('YYYY-MM-DDTHH:MM'): switched on, scheduled that day, its time
    not after now, neither done nor skipped; of several, the one with the latest time."""
    day, hhmm = now[:10], now[11:16]
    weekday = dt.date.fromisoformat(day).weekday()
    done = _done_goals(conn, day)
    skipped = _skipped_ids(conn, day)
    best = None
    for r in all_reminders(conn):
        if not r["enabled"] or weekday not in r["days"] or r["time"] > hhmm:
            continue
        if r["id"] in skipped or (r["goal_id"] is not None and r["goal_id"] in done):
            continue
        if best is None or r["time"] >= best["time"]:
            best = r
    if best is not None:
        best = dict(best, date=day)
    return best


def goal_reminder_days(conn):
    """{goal id: the weekdays on which a reminder made for it is switched on}."""
    out = {}
    for r in all_reminders(conn):
        if r["enabled"] and r["goal_id"] is not None:
            out.setdefault(r["goal_id"], set()).update(r["days"])
    return out


def skipped_goals(conn, day):
    """The goals whose reminder for `day` was skipped: each of their reminders switched on and
    scheduled that day is skipped."""
    weekday = dt.date.fromisoformat(day).weekday()
    skipped = _skipped_ids(conn, day)
    seen = {}
    for r in all_reminders(conn):
        if r["enabled"] and r["goal_id"] is not None and weekday in r["days"]:
            seen[r["goal_id"]] = seen.get(r["goal_id"], True) and r["id"] in skipped
    return {g for g, all_skipped in seen.items() if all_skipped}


# -- handlers --------------------------------------------------------------------------------

def _days(value):
    if value is None:
        return list(plan.EVERY_DAY)
    if not isinstance(value, list) or not value:
        bad_request("Pick the days: weekday numbers from 0 (Monday) to 6 (Sunday).")
    out = set()
    for d in value:
        if not isinstance(d, int) or isinstance(d, bool) or d < 0 or d > 6:
            bad_request("A day is a weekday number from 0 (Monday) to 6 (Sunday).")
        out.add(d)
    return sorted(out)


def _title(value):
    if not isinstance(value, str) or not value.strip():
        bad_request("Say what to be reminded of.")
    value = value.strip()
    if len(value) > TITLE_MAX:
        bad_request("The reminder is longer than %d characters." % TITLE_MAX)
    return value


def _time(value):
    t = parse_hhmm(value)
    if t is None:
        bad_request("The time must look like 08:00.")
    return t


def list_handler(req):
    return {"reminders": all_reminders(req.conn)}


def ideas_handler(req):
    return {"ideas": ideas(req.conn)}


def create_handler(req):
    """A reminder the user wrote, or, with goal_id, one made for a goal from its idea; the
    request's own title, time or days go before the idea's."""
    b = req.body
    goal_id, tap, idea = b.get("goal_id"), None, None
    if goal_id is not None:
        if not isinstance(goal_id, int) or isinstance(goal_id, bool):
            bad_request("There is no such goal to remind you of.")
        found = [g for g in goals.list_goals(req.conn) if g["id"] == goal_id]
        if not found:
            bad_request("There is no such goal to remind you of.")
        idea = idea_for(found[0])
        if idea is not None:
            tap = idea["tap"]
    title = _title(b.get("title")) if b.get("title") is not None or idea is None else idea["title"]
    time = _time(b.get("time")) if b.get("time") is not None or idea is None else idea["time"]
    days = _days(b.get("days")) if b.get("days") is not None or idea is None else list(idea["days"])
    stamp = dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    cur = req.conn.execute("INSERT INTO reminders (key, title, time, days, enabled, created, goal_id, tap) "
                           "VALUES (NULL, ?, ?, ?, 1, ?, ?, ?)", (title, time, json.dumps(days), stamp, goal_id, tap))
    return 201, _shape(_row(req.conn, cur.lastrowid))


def patch_handler(req):
    row = _row(req.conn, req.params[0])
    b = req.body
    sets, args = [], []
    if "enabled" in b:
        if not isinstance(b["enabled"], bool):
            bad_request("enabled must be true or false.")
        sets.append("enabled = ?")
        args.append(1 if b["enabled"] else 0)
    if "title" in b:
        sets.append("title = ?")
        args.append(_title(b["title"]))
    if "time" in b:
        sets.append("time = ?")
        args.append(_time(b["time"]))
    if "days" in b:
        sets.append("days = ?")
        args.append(json.dumps(_days(b["days"])))
    if sets:
        req.conn.execute("UPDATE reminders SET %s WHERE id = ?" % ", ".join(sets), args + [row["id"]])
    return _shape(_row(req.conn, row["id"]))


def delete_handler(req):
    row = _row(req.conn, req.params[0])
    req.conn.execute("DELETE FROM reminder_skips WHERE reminder_id = ?", (row["id"],))
    req.conn.execute("DELETE FROM reminders WHERE id = ?", (row["id"],))
    return {"ok": True, "deleted": row["id"]}


def _skip_date(req, value):
    if value is None or value == "":
        return req.today
    d = parse_date(value)
    if d is None:
        bad_request("The date must look like 2026-12-09.")
    return d


def skip_handler(req):
    row = _row(req.conn, req.params[0])
    day = _skip_date(req, req.body.get("date"))
    req.conn.execute("INSERT OR IGNORE INTO reminder_skips (reminder_id, date) VALUES (?, ?)", (row["id"], day))
    return {"ok": True, "date": day, "reminder": _shape(row)}


def unskip_handler(req):
    row = _row(req.conn, req.params[0])
    day = _skip_date(req, req.query.get("date") or req.body.get("date"))
    req.conn.execute("DELETE FROM reminder_skips WHERE reminder_id = ? AND date = ?", (row["id"], day))
    return {"ok": True, "date": day, "reminder": _shape(row)}


ROUTES = [
    ("GET", r"/api/reminders", list_handler),
    ("GET", r"/api/reminders/ideas", ideas_handler),
    ("POST", r"/api/reminders", create_handler),
    ("PATCH", r"/api/reminders/(\d+)", patch_handler),
    ("DELETE", r"/api/reminders/(\d+)", delete_handler),
    ("POST", r"/api/reminders/(\d+)/skip", skip_handler),
    ("DELETE", r"/api/reminders/(\d+)/skip", unskip_handler),
]
