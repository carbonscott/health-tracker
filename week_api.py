"""The week and Today (spec/api.md "The week", "Today"; spec/plan.md "The rows of the week").

v2's built-in plan is gone: there is no /api/plan, and the rows of the week are the user's goals."""

import datetime as dt
import importlib

import entries
import goals
import plan
from web import bad_request, parse_date


def init_db(conn):
    plan.init_db(conn)


def _reminders():
    """reminders_api when it is there (it gives Today its reminder and the week its reminder days)."""
    try:
        return importlib.import_module("reminders_api")
    except ModuleNotFoundError as e:
        if e.name == "reminders_api":
            return None
        raise


# -- the week --------------------------------------------------------------------------------

def _day_counts(goal, e):
    """Whether an entry makes its day count for a goal (spec/plan.md, "The rows of the week")."""
    if goal["kind"] == "number":
        return e["kind"] == "weight"
    return any(l["id"] == goal["id"] for l in e.get("goals") or [])


def _amount(goal, e):
    return sum(float(l["amount"]) for l in e.get("goals") or [] if l["id"] == goal["id"])


def latest_weight(conn, day):
    """The latest weight on or before `day`, or None."""
    row = conn.execute("SELECT pounds FROM entries WHERE kind = 'weight' AND pounds IS NOT NULL AND at < ? "
                       "ORDER BY at DESC, id DESC LIMIT 1",
                       ((dt.date.fromisoformat(str(day)[:10]) + dt.timedelta(days=1)).isoformat(),)).fetchone()
    return round(row[0], 1) if row else None


def week_row(goal, days, by_day, today, reminder_days, skipped_today, weight_now):
    kind = goal["kind"]
    since = dt.date.fromisoformat(goal["since"]) if goal.get("since") else None
    states, running = [], 0.0
    for d in days:
        hits = [e for e in by_day[d] if _day_counts(goal, e)]
        running += sum(_amount(goal, e) for e in hits) if kind != "number" else 0
        if since is not None and d < since and not hits:
            states.append("none")
        elif kind == "less":
            if d > today:
                states.append("none")
            elif hits and running > goal["target"]:
                states.append("off")
            else:
                states.append("on")
        elif hits:
            states.append("on")
        elif d.weekday() in reminder_days:
            if d < today:
                states.append("missed")
            elif d == today:
                states.append("missed" if skipped_today else "due")
            else:
                states.append("plan")
        else:
            states.append("none")

    if kind == "number":
        count, target = weight_now, None
        total = "%.1f %s" % (count, goal["unit"]) if count is not None else "Nothing logged"
    else:
        count, target = goals.fmt_number(running), goal["target"]
        if kind == "more":
            total = "%s of %s %s" % (count, target, goal["unit"])
        else:
            total = "%s, limit %s" % (count, target)
    return {"goal_id": goal["id"], "name": goal["name"], "kind": kind, "unit": goal["unit"], "target": target,
            "count": count, "total": total, "days": states}


def week_summary(conn, now):
    today = dt.date.fromisoformat(now[:10])
    monday = today - dt.timedelta(days=today.weekday())
    days = [monday + dt.timedelta(days=i) for i in range(7)]

    log = entries.list_entries(conn, days[0].isoformat(), days[-1].isoformat())
    by_day = {d: [] for d in days}
    for e in reversed(log):          # oldest first
        d = dt.date.fromisoformat(e["at"][:10])
        if d in by_day:
            by_day[d].append(e)

    reminder_days, skipped = {}, set()
    rem = _reminders()
    if rem is not None and hasattr(rem, "goal_reminder_days"):
        reminder_days = rem.goal_reminder_days(conn)
        skipped = rem.skipped_goals(conn, today.isoformat())

    weight_now = latest_weight(conn, today)
    rows = [week_row(g, days, by_day, today, reminder_days.get(g["id"], set()), g["id"] in skipped, weight_now)
            for g in goals.list_goals(conn)]
    return {"week_start": monday.isoformat(), "today": today.isoformat(),
            "days": [d.isoformat() for d in days], "rows": rows}


def get_week(req):
    return week_summary(req.conn, req.now)


# -- today -----------------------------------------------------------------------------------

def weight_card(conn, day):
    """The weight card for `day` ('YYYY-MM-DD'), or None when there is no weight yet."""
    rows = conn.execute(
        "SELECT at, pounds FROM entries WHERE kind = 'weight' AND pounds IS NOT NULL AND at < ? "
        "ORDER BY at ASC, id ASC",
        ((dt.date.fromisoformat(day) + dt.timedelta(days=1)).isoformat(),)).fetchall()
    if not rows:
        return None
    latest = rows[-1]["pounds"]
    base = rows[0]["pounds"]           # the first weight in the log
    change = round(latest - base, 1) + 0.0
    last_of_day = {}
    for r in rows:
        last_of_day[r["at"][:10]] = r["pounds"]
    series = [{"date": d, "pounds": round(p, 1)} for d, p in sorted(last_of_day.items())][-90:]
    return {"pounds": round(latest, 1), "change": change, "first_date": rows[0]["at"][:10], "series": series}


def get_today(req):
    now = req.now
    day = req.query.get("date") or now[:10]
    if parse_date(day) is None:
        bad_request("The date must look like 2026-12-09.")
    conn = req.conn
    day_entries = entries.list_entries(conn, day, day)
    summary = {
        "meals": sum(1 for e in day_entries if e["kind"] == "meal"),
        "drinks": sum(1 for e in day_entries if e["kind"] == "drink"),
        "moving_minutes": sum(e.get("minutes") or 0 for e in day_entries if e["kind"] == "exercise"),
    }
    reminder = None
    rem = _reminders()
    if rem is not None and hasattr(rem, "due_reminder") and day == now[:10]:
        reminder = rem.due_reminder(conn, now)
    return {
        "date": day,
        "now": now,
        "target_date": goals.get_target_date(conn, now[:10]),
        "reminder": reminder,
        "entries": day_entries,
        "summary": summary,
        "weight": weight_card(conn, day),
    }


ROUTES = [
    ("GET", r"/api/week", get_week),
    ("GET", r"/api/today", get_today),
]
