"""The plan's rules (spec/plan.md) as data and small functions, and the stored start date.

    get_start_date(conn) / set_start_date(conn, date_or_None)
    plan_info(conn, now) -> the body of GET /api/plan
    plan_week_of(start_date, date) -> 0 before the start, else (days since start) // 7 + 1
    aerobic_target(plan_week) -> 100, 150 or 200
    DEFAULT_REMINDERS: the six plan defaults, in the plan's order
    reminder_title(key, plan_week)
"""

import datetime as dt

PLAN_DAYS = 90

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);
"""

# Weekday numbers: Monday is 0.
EVERY_DAY = [0, 1, 2, 3, 4, 5, 6]
AEROBIC_DAYS = [0, 2, 5, 6]        # Mon, Wed, Sun brisk walk or cycling; Sat the longer session
STRENGTH_DAYS = [1, 4]             # Tue, Fri

# spec/plan.md, "The reminders that come from the plan": key, title in weeks 1-2, from week 3, days, time
DEFAULT_REMINDERS = [
    ("walk", "After-dinner walk, 10 to 15 min", "After-dinner walk, 10 to 15 min", EVERY_DAY, "19:30"),
    ("aerobic", "Brisk walk or cycling, 20 min", "Brisk walk or cycling, 30 min", [0, 2, 6], "17:30"),
    ("strength", "Strength circuit, one round", "Strength circuit, 2 to 3 rounds", [1, 4], "18:00"),
    ("long", "Longer aerobic session, 45 min", "Longer aerobic session, 45 to 60 min", [5], "09:00"),
    ("fish", "Fatty fish, 2 servings a week", "Fatty fish, 2 servings a week", [2, 5], "11:30"),
    ("weigh", "Weigh in", "Weigh in", EVERY_DAY, "07:00"),
]
DEFAULT_KEYS = [d[0] for d in DEFAULT_REMINDERS]

MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December"]


def init_db(conn):
    conn.executescript(SCHEMA)


def get_setting(conn, key):
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row[0] if row else None


def set_setting(conn, key, value):
    conn.execute("INSERT INTO settings (key, value) VALUES (?, ?) "
                 "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))


def get_start_date(conn):
    return get_setting(conn, "start_date")


def set_start_date(conn, value):
    set_setting(conn, "start_date", value)


def _date(value):
    return value if isinstance(value, dt.date) else dt.date.fromisoformat(str(value)[:10])


def plan_day_of(start_date, date):
    """Day of the plan (the start date is day 1), 0 before the start, None without a start."""
    if not start_date:
        return None
    days = (_date(date) - _date(start_date)).days
    return days + 1 if days >= 0 else 0


def plan_week_of(start_date, date):
    if not start_date:
        return None
    days = (_date(date) - _date(start_date)).days
    return days // 7 + 1 if days >= 0 else 0


def aerobic_target(plan_week):
    w = plan_week or 1
    if w <= 2:
        return 100
    if w <= 8:
        return 150
    return 200


def retest_text(start_date):
    """'early March' for a start on Dec 7: the start date + 90 days, named loosely."""
    if not start_date:
        return None
    d = _date(start_date) + dt.timedelta(days=PLAN_DAYS)
    part = "early" if d.day <= 10 else "mid" if d.day <= 20 else "late"
    return "%s %s" % (part, MONTHS[d.month - 1])


def retest_date(start_date):
    if not start_date:
        return None
    return (_date(start_date) + dt.timedelta(days=PLAN_DAYS)).isoformat()


def plan_info(conn, now):
    """The body of GET /api/plan for the moment `now` ('YYYY-MM-DDTHH:MM')."""
    start = get_start_date(conn)
    today = now[:10]
    week = plan_week_of(start, today)
    return {
        "start_date": start,
        "week": week,
        "day": plan_day_of(start, today),
        "days": PLAN_DAYS,
        "retest": retest_text(start),
        "retest_date": retest_date(start),
        "aerobic_target": aerobic_target(week),
    }


def reminder_title(key, plan_week):
    for k, early, later, _days, _time in DEFAULT_REMINDERS:
        if k == key:
            return later if (plan_week or 0) >= 3 else early
    return None


get_plan = plan_info      # the name the claude crew calls
