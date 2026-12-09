"""The plan, the week against the plan, and Today (spec/api.md "The plan", "The week", "Today";
spec/plan.md "The six rows of the week")."""

import datetime as dt
import importlib

import entries
import plan
from web import bad_request, parse_date


def init_db(conn):
    plan.init_db(conn)


def _reminders():
    """reminders_api when it is there (it gives Today its reminder and the skipped dinner walk)."""
    try:
        return importlib.import_module("reminders_api")
    except ModuleNotFoundError as e:
        if e.name == "reminders_api":
            return None
        raise


# -- the plan --------------------------------------------------------------------------------

def get_plan(req):
    return plan.plan_info(req.conn, req.now)


def put_plan(req):
    body = req.body
    if "start_date" not in body:
        bad_request("Send the plan's start date, like 2026-12-07.")
    value = body["start_date"]
    if value is None:
        plan.set_start_date(req.conn, None)
    else:
        d = parse_date(value)
        if d is None:
            bad_request("The start date must be a date like 2026-12-07.")
        plan.set_start_date(req.conn, d)
    return plan.plan_info(req.conn, req.now)


# -- the week --------------------------------------------------------------------------------

ROW_NAMES = [("aerobic", "Aerobic"), ("strength", "Strength"), ("dinner_walk", "Dinner walk"),
             ("fatty_fish", "Fatty fish"), ("sugary_drinks", "Sugary drinks"), ("alcohol", "Alcohol")]
SUGARY = ("added_sugar:some", "added_sugar:high")


def _counts_for(row, e):
    kind, tags = e["kind"], e.get("tags") or []
    if row in ("aerobic", "strength", "dinner_walk"):
        return kind == "exercise" and e.get("counts_as") == row
    if row == "fatty_fish":
        return kind == "meal" and "fatty_fish" in tags
    if row == "sugary_drinks":
        return kind == "drink" and any(t in tags for t in SUGARY)
    if row == "alcohol":
        return kind in ("meal", "drink") and "alcohol" in tags
    return False


SCHEDULE = {"aerobic": plan.AEROBIC_DAYS, "strength": plan.STRENGTH_DAYS, "dinner_walk": plan.EVERY_DAY}


def week_summary(conn, now):
    today = dt.date.fromisoformat(now[:10])
    monday = today - dt.timedelta(days=today.weekday())
    days = [monday + dt.timedelta(days=i) for i in range(7)]
    start = plan.get_start_date(conn)
    start_d = dt.date.fromisoformat(start) if start else None
    plan_week = plan.plan_week_of(start, today)
    targets = {key: plan.target(conn, key, plan_week) for key, _name in ROW_NAMES}

    log = entries.list_entries(conn, days[0].isoformat(), days[-1].isoformat())
    by_day = {d: [] for d in days}
    for e in log:
        d = dt.date.fromisoformat(e["at"][:10])
        if d in by_day:
            by_day[d].append(e)

    skipped_walk = set()
    rem = _reminders()
    if rem is not None and hasattr(rem, "skipped_days"):
        skipped_walk = set(rem.skipped_days(conn, "walk", days[0].isoformat(), days[-1].isoformat()))

    def in_plan(d):
        return start_d is None or d >= start_d

    rows = []
    for key, name in ROW_NAMES:
        counted = [e for d in days if in_plan(d) for e in by_day[d] if _counts_for(key, e)]
        states = []
        for d in days:
            hits = [e for e in by_day[d] if _counts_for(key, e)]
            if not in_plan(d):
                states.append("none")
            elif key in SCHEDULE:
                if hits:
                    states.append("on")
                elif d.weekday() not in SCHEDULE[key]:
                    states.append("none")
                elif d < today:
                    states.append("missed")
                elif d == today:
                    states.append("missed" if key == "dinner_walk" and d.isoformat() in skipped_walk else "due")
                else:
                    states.append("plan")
            elif key == "fatty_fish":
                states.append("on" if hits else "none")
            else:      # sugary_drinks, alcohol
                if hits:
                    states.append("off")
                elif d < today:
                    states.append("on")
                elif d == today:
                    states.append("due")
                else:
                    states.append("none")

        if key == "aerobic":
            count = sum(e.get("minutes") or 0 for e in counted)
            target = targets["aerobic"]
            total = "%d of %d min" % (count, target)
        elif key == "strength":
            count = len(counted)
            target = targets["strength"]
            total = "%d of %d sessions" % (count, target)
        elif key == "dinner_walk":
            count = len({e["at"][:10] for e in counted})
            target = targets["dinner_walk"]
            total = "%d of %d days" % (count, target)
        elif key == "fatty_fish":
            count = len(counted)
            target = targets["fatty_fish"]
            total = "%d of %d servings" % (count, target)
        elif key == "sugary_drinks":
            count = len(counted)
            target, total = targets["sugary_drinks"], "%d this week" % count
        else:
            count = len(counted)
            target, total = targets["alcohol"], "%d drink%s" % (count, "" if count == 1 else "s")
        rows.append({"key": key, "name": name, "count": count, "target": target, "total": total, "days": states})

    return {"week_start": monday.isoformat(), "today": today.isoformat(), "plan_week": plan_week,
            "days": [d.isoformat() for d in days], "rows": rows}


def get_week(req):
    return week_summary(req.conn, req.now)


# -- today -----------------------------------------------------------------------------------

def weight_card(conn, day, start_date):
    """The weight card for `day` ('YYYY-MM-DD'), or None when there is no weight yet."""
    rows = conn.execute(
        "SELECT at, pounds FROM entries WHERE kind = 'weight' AND pounds IS NOT NULL AND at < ? "
        "ORDER BY at ASC, id ASC",
        ((dt.date.fromisoformat(day) + dt.timedelta(days=1)).isoformat(),)).fetchall()
    if not rows:
        return None
    latest = rows[-1]["pounds"]
    base = None
    if start_date:
        for r in rows:
            if r["at"][:10] >= start_date:
                base = r["pounds"]
                break
    else:
        base = rows[0]["pounds"]
    change = None
    if base is not None:
        change = round(latest - base, 1) + 0.0
    last_of_day = {}
    for r in rows:
        last_of_day[r["at"][:10]] = r["pounds"]
    series = [{"date": d, "pounds": round(p, 1)} for d, p in sorted(last_of_day.items())][-90:]
    return {"pounds": round(latest, 1), "change": change, "series": series}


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
        "plan": plan.plan_info(conn, now),
        "reminder": reminder,
        "entries": day_entries,
        "summary": summary,
        "weight": weight_card(conn, day, plan.get_start_date(conn)),
    }


ROUTES = [
    ("GET", r"/api/plan", get_plan),
    ("PUT", r"/api/plan", put_plan),
    ("GET", r"/api/week", get_week),
    ("GET", r"/api/today", get_today),
]
