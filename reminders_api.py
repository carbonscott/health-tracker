"""Reminders: the six plan defaults and the user's own, skips, and the one that is due
(spec/api.md "Reminders"; spec/plan.md "The reminders that come from the plan").

Reminders show in the app only: there is no push, subscription or notification endpoint.

Used by week_api: due_reminder(conn, now) for Today, skipped_days(conn, key, from, to) for the
dinner walk row of the week.
"""

import datetime as dt
import json

import entries
import plan
from web import bad_request, not_found, parse_date, parse_hhmm

SCHEMA = """
CREATE TABLE IF NOT EXISTS reminders (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    key      TEXT UNIQUE,                 -- one of the plan's six keys, NULL for the user's own
    title    TEXT NOT NULL,
    time     TEXT NOT NULL,               -- HH:MM
    days     TEXT NOT NULL,               -- JSON list of weekday numbers, Monday is 0
    enabled  INTEGER NOT NULL DEFAULT 1,
    created  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reminder_skips (
    reminder_id INTEGER NOT NULL REFERENCES reminders(id) ON DELETE CASCADE,
    date        TEXT NOT NULL,            -- YYYY-MM-DD
    PRIMARY KEY (reminder_id, date)
);
"""

TITLE_MAX = 200

# What the reminder card on Today shows for a plan default: a short heading and one line of detail,
# for weeks 1 and 2, then from week 3 (spec/plan.md, "Exercise" and "Diet priorities").
CARD = {
    "walk": ("After-dinner walk",
             "10 to 15 minutes at an easy pace. It blunts the rise in triglycerides and glucose after a meal.",
             None),
    "aerobic": ("Brisk walk or cycling",
                "20 minutes, brisk: you can talk in full sentences but not sing.",
                "30 minutes, brisk: you can talk in full sentences but not sing."),
    "strength": ("Strength circuit",
                 "One round, 10 to 15 reps each: chair squats, push-ups, backpack rows, lunges, glute bridges, a plank.",
                 "2 to 3 rounds, 10 to 15 reps each: chair squats, push-ups, backpack rows, lunges, glute bridges, a plank."),
    "long": ("Longer aerobic session",
             "45 minutes of brisk walking or cycling. How often matters more than how hard.",
             "45 to 60 minutes of brisk walking or cycling. How often matters more than how hard."),
    "fish": ("Fatty fish",
             "About 100 g, or 6 to 8 slices of sashimi: salmon, mackerel, sardines, herring. Two servings a week.",
             None),
    "weigh": ("Weigh in", "Same scale, each morning before breakfast.", None),
}
DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def init_db(conn):
    plan.init_db(conn)
    conn.executescript(SCHEMA)
    stamp = dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    for key, title, _later, days, time in plan.DEFAULT_REMINDERS:
        conn.execute("INSERT OR IGNORE INTO reminders (key, title, time, days, enabled, created) "
                     "VALUES (?, ?, ?, ?, 1, ?)", (key, title, time, json.dumps(days), stamp))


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


def _shape(row, plan_week):
    key = row["key"]
    days = json.loads(row["days"])
    title = plan.reminder_title(key, plan_week) if key else row["title"]
    heading, detail = title, ""
    if key in CARD:
        heading, early, later = CARD[key]
        detail = later if later and (plan_week or 0) >= 3 else early
    return {
        "id": row["id"],
        "key": key,
        "own": key is None,
        "title": title,
        "time": row["time"],
        "days": days,
        "enabled": bool(row["enabled"]),
        "when": "%s, %s" % (days_text(days), _clock(row["time"])),
        "heading": heading,
        "detail": detail,
    }


def _rows(conn):
    """The plan defaults in the plan's order, then the user's own, oldest first."""
    rows = conn.execute("SELECT * FROM reminders").fetchall()
    defaults = sorted((r for r in rows if r["key"]), key=lambda r: plan.DEFAULT_KEYS.index(r["key"])
                      if r["key"] in plan.DEFAULT_KEYS else 99)
    own = sorted((r for r in rows if not r["key"]), key=lambda r: r["id"])
    return defaults + own


def _plan_week(conn, now):
    return plan.plan_week_of(plan.get_start_date(conn), now[:10])


def _row(conn, rid):
    row = conn.execute("SELECT * FROM reminders WHERE id = ?", (int(rid),)).fetchone()
    if row is None:
        not_found("There is no reminder %s." % rid)
    return row


def all_reminders(conn, now):
    week = _plan_week(conn, now)
    return [_shape(r, week) for r in _rows(conn)]


# -- due -------------------------------------------------------------------------------------

def _done_keys(conn, day):
    """The plan keys that the entries of `day` make done."""
    done = set()
    for e in entries.list_entries(conn, day, day):
        if e["kind"] == "weight":
            done.add("weigh")
        elif e["kind"] == "exercise":
            c = e.get("counts_as")
            if c == "dinner_walk":
                done.add("walk")
            elif c == "aerobic":
                done.update(("aerobic", "long"))
            elif c == "strength":
                done.add("strength")
        elif e["kind"] == "meal" and "fatty_fish" in (e.get("tags") or []):
            done.add("fish")
    return done


def _skipped_ids(conn, day):
    return {r[0] for r in conn.execute("SELECT reminder_id FROM reminder_skips WHERE date = ?", (day,))}


def due_reminder(conn, now):
    """The reminder due at `now` ('YYYY-MM-DDTHH:MM'): switched on, scheduled that day, its time
    not after now, neither done nor skipped; of several, the one with the latest time."""
    day, hhmm = now[:10], now[11:16]
    weekday = dt.date.fromisoformat(day).weekday()
    done = _done_keys(conn, day)
    skipped = _skipped_ids(conn, day)
    best = None
    for r in all_reminders(conn, now):
        if not r["enabled"] or weekday not in r["days"] or r["time"] > hhmm:
            continue
        if r["id"] in skipped or (r["key"] and r["key"] in done):
            continue
        if best is None or r["time"] >= best["time"]:
            best = r
    if best is not None:
        best = dict(best, date=day)
    return best


def skipped_days(conn, key, date_from, date_to):
    """The days in [date_from, date_to] on which the plan reminder `key` was skipped."""
    return [r[0] for r in conn.execute(
        "SELECT s.date FROM reminder_skips s JOIN reminders r ON r.id = s.reminder_id "
        "WHERE r.key = ? AND s.date >= ? AND s.date <= ? ORDER BY s.date", (key, date_from, date_to))]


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
    return {"reminders": all_reminders(req.conn, req.now)}


def create_handler(req):
    b = req.body
    title, time, days = _title(b.get("title")), _time(b.get("time")), _days(b.get("days"))
    stamp = dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    cur = req.conn.execute("INSERT INTO reminders (key, title, time, days, enabled, created) VALUES (NULL, ?, ?, ?, 1, ?)",
                           (title, time, json.dumps(days), stamp))
    return 201, _shape(_row(req.conn, cur.lastrowid), _plan_week(req.conn, req.now))


def patch_handler(req):
    row = _row(req.conn, req.params[0])
    b = req.body
    sets, args = [], []
    if "enabled" in b:
        if not isinstance(b["enabled"], bool):
            bad_request("enabled must be true or false.")
        sets.append("enabled = ?")
        args.append(1 if b["enabled"] else 0)
    own_fields = [k for k in ("title", "time", "days") if k in b]
    if own_fields and row["key"]:
        bad_request("A reminder from the plan can only be switched on or off.")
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
    return _shape(_row(req.conn, row["id"]), _plan_week(req.conn, req.now))


def delete_handler(req):
    row = _row(req.conn, req.params[0])
    if row["key"]:
        bad_request("A reminder from the plan cannot be deleted. Switch it off instead.")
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
    return {"ok": True, "date": day, "reminder": _shape(row, _plan_week(req.conn, req.now))}


def unskip_handler(req):
    row = _row(req.conn, req.params[0])
    day = _skip_date(req, req.query.get("date") or req.body.get("date"))
    req.conn.execute("DELETE FROM reminder_skips WHERE reminder_id = ? AND date = ?", (row["id"], day))
    return {"ok": True, "date": day, "reminder": _shape(row, _plan_week(req.conn, req.now))}


ROUTES = [
    ("GET", r"/api/reminders", list_handler),
    ("POST", r"/api/reminders", create_handler),
    ("PATCH", r"/api/reminders/(\d+)", patch_handler),
    ("DELETE", r"/api/reminders/(\d+)", delete_handler),
    ("POST", r"/api/reminders/(\d+)/skip", skip_handler),
    ("DELETE", r"/api/reminders/(\d+)/skip", unskip_handler),
]
