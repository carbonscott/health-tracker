"""Goals: the user's own goals, the six common goals, and the links from entries to goals
(spec/api.md, "Goals" and "Entries"; spec/plan.md, "Goals", "Common goals", "How an entry counts").

Other modules use these functions:

    list_goals(conn) -> the goals, in the user's order
    get_goal(conn, goal_id) -> a goal (raises not_found)
    validate_goal(fields, existing=None) -> a clean goal (no id, rule or since)
    rule_of(goal) -> the goal in one line, as the Goals board writes it
    COMMON: the six common goals, in plan.md's order; common_goals(conn) marks each `added`
    check_links(conn, links, strict=True) -> [{"id", "amount"}]: strict raises bad_request on a bad
        link; strict=False takes bad links off (for Claude's proposals)
    entry_links(conn, entry_id) -> the stored links of an entry, [{"id", "amount"}]
    show_links(conn, links, at, entry_id=None) -> links as an entry returns them, each with the
        goal's name, kind, target, unit and week_total as if the entry were stored at `at`
    set_links(conn, entry_id, links) -> replaces an entry's links
    fmt_number(x) -> 40, 1.5 (a whole number is written whole, otherwise one decimal)

The tables:
    goals (id, name, kind, target, unit, direction, counts, since, position, created)
    entry_goals (entry_id, goal_id, amount), one row for each link
    target_date (id = 1, label, date), the date to work toward, when one is set
"""

import datetime as dt

from web import bad_request, not_found

KINDS = ("more", "less", "number")
DIRECTIONS = ("down", "up", "either")
NAME_MAX = 60
UNIT_MAX = 20
COUNTS_MAX = 500
TARGET_MAX = 10000
AMOUNT_MAX = 10000

NAME_MESSAGE = "Give the goal a name."
TARGET_MESSAGE = "Enter a whole number from 0 to 10000."
UNIT_MESSAGE = "Enter a unit, such as min or servings."
NUMBER_UNIT_MESSAGE = "Enter a unit, such as lb."
TARGET_DATE_MESSAGE = "Enter what it is and pick a date."

SCHEMA = """
CREATE TABLE IF NOT EXISTS goals (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    name      TEXT NOT NULL,
    kind      TEXT NOT NULL,              -- more | less | number
    target    INTEGER,                    -- the weekly target; NULL for a number
    unit      TEXT NOT NULL,
    direction TEXT,                       -- number: down | up | either; NULL otherwise
    counts    TEXT NOT NULL DEFAULT '',   -- the user's words for what counts
    since     TEXT NOT NULL,              -- YYYY-MM-DD, the day it was added
    position  INTEGER NOT NULL,           -- the user's order
    created   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS entry_goals (
    entry_id INTEGER NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
    goal_id  INTEGER NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
    amount   REAL NOT NULL,
    PRIMARY KEY (entry_id, goal_id)
);
CREATE INDEX IF NOT EXISTS entry_goals_goal ON entry_goals (goal_id);
CREATE TABLE IF NOT EXISTS target_date (
    id    INTEGER PRIMARY KEY CHECK (id = 1),
    label TEXT NOT NULL,
    date  TEXT NOT NULL
);
"""

# spec/plan.md, "Common goals", in its order
COMMON = [
    {"key": "brisk", "name": "Brisk walking", "kind": "more", "target": 150, "unit": "min", "direction": None,
     "counts": "Brisk walks, cycling, swimming. Not easy strolls."},
    {"key": "strength", "name": "Strength", "kind": "more", "target": 2, "unit": "sessions", "direction": None,
     "counts": "Weights, bands or a body-weight circuit."},
    {"key": "dinnerwalk", "name": "Dinner walk", "kind": "more", "target": 7, "unit": "days", "direction": None,
     "counts": "A walk of 10 minutes or more after dinner."},
    {"key": "fish", "name": "Fish", "kind": "more", "target": 2, "unit": "servings", "direction": None,
     "counts": "Salmon, sardines, mackerel or trout."},
    {"key": "drinks", "name": "Sugary drinks", "kind": "less", "target": 0, "unit": "drinks", "direction": None,
     "counts": "Soda, juice, milk tea, sweetened coffee."},
    {"key": "weight", "name": "Weight", "kind": "number", "target": None, "unit": "lb", "direction": "down",
     "counts": ""},
]
GOAL_FIELDS = ("name", "kind", "target", "unit", "direction", "counts")


def init_db(conn):
    conn.executescript(SCHEMA)


def fmt_number(x):
    """40 for a whole number, 1.5 otherwise (one decimal)."""
    if x is None:
        return None
    x = round(float(x), 1)
    return int(x) if x.is_integer() else x


def _stamp():
    return dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


# -- a goal ----------------------------------------------------------------------------------

def rule_of(goal):
    """The goal in one line (spec/plan.md, "Goals")."""
    unit = goal["unit"]
    if goal["kind"] == "more":
        return "At least %s %s a week" % (goal["target"], unit)
    if goal["kind"] == "less":
        if not goal["target"]:
            return "None: 0 %s a week" % unit
        return "At most %s %s a week" % (goal["target"], unit)
    better = {"down": " Lower is better.", "up": " Higher is better."}.get(goal.get("direction"), "")
    return "A number you log, in %s.%s" % (unit, better)


def validate_goal(fields, existing=None):
    """The whole goal, checked and cleaned: `fields` over `existing` (for an edit). Raises bad_request."""
    if not isinstance(fields, dict):
        bad_request("A goal must be a JSON object.")
    merged = {}
    if existing:
        merged.update({k: existing.get(k) for k in GOAL_FIELDS})
    for k in GOAL_FIELDS:
        if k in fields:
            merged[k] = fields[k]

    name = merged.get("name")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > NAME_MAX:
        bad_request(NAME_MESSAGE)
    kind = merged.get("kind")
    if kind not in KINDS:
        bad_request("Pick what kind of goal it is: do more, do less, or log a number.")
    clean = {"name": name.strip(), "kind": kind, "target": None, "direction": None}

    if kind in ("more", "less"):
        target = merged.get("target")
        if isinstance(target, float) and target.is_integer():
            target = int(target)
        if not isinstance(target, int) or isinstance(target, bool) or target < 0 or target > TARGET_MAX:
            bad_request(TARGET_MESSAGE)
        clean["target"] = target
    else:
        direction = merged.get("direction")
        if direction is None or direction == "":
            direction = "down"
        if direction not in DIRECTIONS:
            bad_request("The direction is down, up or either.")
        clean["direction"] = direction

    unit = merged.get("unit")
    if not isinstance(unit, str) or not unit.strip():
        bad_request(NUMBER_UNIT_MESSAGE if kind == "number" else UNIT_MESSAGE)
    unit = unit.strip()
    if len(unit) > UNIT_MAX:
        bad_request("The unit is longer than %d characters." % UNIT_MAX)
    clean["unit"] = unit

    counts = merged.get("counts")
    if counts is None:
        counts = ""
    if not isinstance(counts, str):
        bad_request("What counts must be text.")
    counts = counts.strip()
    if len(counts) > COUNTS_MAX:
        bad_request("What counts is longer than %d characters." % COUNTS_MAX)
    clean["counts"] = counts
    return clean


def _row_to_goal(row):
    goal = {"id": row["id"], "name": row["name"], "kind": row["kind"], "target": row["target"],
            "unit": row["unit"], "direction": row["direction"], "counts": row["counts"] or ""}
    goal["rule"] = rule_of(goal)
    goal["since"] = row["since"]
    return goal


def list_goals(conn):
    return [_row_to_goal(r) for r in conn.execute("SELECT * FROM goals ORDER BY position, id")]


def get_goal(conn, goal_id):
    row = None
    try:
        goal_id = int(goal_id)
    except (TypeError, ValueError):
        goal_id = None
    if goal_id is not None:
        row = conn.execute("SELECT * FROM goals WHERE id = ?", (goal_id,)).fetchone()
    if row is None:
        not_found("There is no goal %s." % goal_id)
    return _row_to_goal(row)


def _name_taken(conn, name, except_id=None):
    for r in conn.execute("SELECT id, name FROM goals"):
        if r["id"] != except_id and r["name"].casefold() == name.casefold():
            return True
    return False


def create_goal(conn, fields, today):
    """Check and store a new goal, placed last; `fields` may be {"common": key}."""
    if not isinstance(fields, dict):
        bad_request("A goal must be a JSON object.")
    if "common" in fields:
        key = fields.get("common")
        common = [c for c in COMMON if c["key"] == key]
        if not common:
            bad_request("There is no common goal %r." % (key,))
        fields = {k: common[0][k] for k in GOAL_FIELDS}
        if _name_taken(conn, fields["name"]):
            bad_request("%s is already one of your goals." % fields["name"])
    clean = validate_goal(fields)
    if _name_taken(conn, clean["name"]):
        bad_request("You already have a goal called %s." % clean["name"])
    position = conn.execute("SELECT COALESCE(MAX(position), 0) + 1 FROM goals").fetchone()[0]
    cur = conn.execute(
        "INSERT INTO goals (name, kind, target, unit, direction, counts, since, position, created) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (clean["name"], clean["kind"], clean["target"], clean["unit"], clean["direction"], clean["counts"],
         today, position, _stamp()))
    return get_goal(conn, cur.lastrowid)


def update_goal(conn, goal_id, patch):
    before = get_goal(conn, goal_id)
    clean = validate_goal(patch, existing=before)
    if _name_taken(conn, clean["name"], except_id=before["id"]):
        bad_request("You already have a goal called %s." % clean["name"])
    conn.execute("UPDATE goals SET name=?, kind=?, target=?, unit=?, direction=?, counts=? WHERE id=?",
                 (clean["name"], clean["kind"], clean["target"], clean["unit"], clean["direction"], clean["counts"],
                  before["id"]))
    if clean["kind"] == "number":         # a number counts no links
        conn.execute("DELETE FROM entry_goals WHERE goal_id = ?", (before["id"],))
    return get_goal(conn, before["id"])


def delete_goal(conn, goal_id):
    goal = get_goal(conn, goal_id)
    conn.execute("DELETE FROM entry_goals WHERE goal_id = ?", (goal["id"],))
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'reminders'").fetchone():
        cols = [r[1] for r in conn.execute("PRAGMA table_info(reminders)")]
        if "goal_id" in cols:
            conn.execute("UPDATE reminders SET goal_id = NULL, tap = NULL WHERE goal_id = ?", (goal["id"],))
    conn.execute("DELETE FROM goals WHERE id = ?", (goal["id"],))
    return goal


def reorder(conn, order):
    ids = [r[0] for r in conn.execute("SELECT id FROM goals")]
    if (not isinstance(order, list) or any(not isinstance(i, int) or isinstance(i, bool) for i in order)
            or len(order) != len(ids) or set(order) != set(ids)):
        bad_request("Send the order as every goal's id, each once.")
    for position, goal_id in enumerate(order, 1):
        conn.execute("UPDATE goals SET position = ? WHERE id = ?", (position, goal_id))
    return list_goals(conn)


def common_goals(conn):
    names = {g["name"].casefold() for g in list_goals(conn)}
    out = []
    for c in COMMON:
        item = dict(c)
        item["rule"] = rule_of(c)
        item["added"] = c["name"].casefold() in names
        out.append(item)
    return out


# -- links -----------------------------------------------------------------------------------

def check_shape(links, kind):
    """The links of a request, checked for shape only: [{"id", "amount"}]. Raises bad_request."""
    if links is None:
        return []
    if not isinstance(links, list):
        bad_request("goals must be a list of links: [{\"id\": <goal id>, \"amount\": <number>}].")
    out, seen = [], set()
    for link in links:
        if not isinstance(link, dict):
            bad_request("A link to a goal looks like {\"id\": 3, \"amount\": 1}.")
        goal_id = link.get("id")
        if not isinstance(goal_id, int) or isinstance(goal_id, bool):
            bad_request("A link needs the id of one of your goals.")
        amount = link.get("amount", 1)
        if amount is None:
            amount = 1
        if (not isinstance(amount, (int, float)) or isinstance(amount, bool) or amount != amount
                or amount < 0 or amount > AMOUNT_MAX):
            bad_request("The amount of a link is a number from 0 to 10000.")
        if goal_id in seen:
            bad_request("An entry links to a goal at most once.")
        seen.add(goal_id)
        out.append({"id": goal_id, "amount": fmt_number(amount)})
    if out and kind == "weight":
        bad_request("A weight counts toward no goal through a link.")
    return out


def check_links(conn, links, strict=True, kind=None):
    """Links checked against the goals. strict: raise bad_request on a bad link; otherwise take
    bad links off and keep the rest."""
    if not strict:
        if kind == "weight" or not isinstance(links, list):
            return []
        kept = []
        for link in links:
            try:
                one = check_shape([link], kind)
                one = _check_goals(conn, one)
            except Exception:
                continue
            if one and one[0]["id"] not in {k["id"] for k in kept}:
                kept.append(one[0])
        return kept
    return _check_goals(conn, check_shape(links, kind))


def _check_goals(conn, links):
    if not links:
        return links
    kinds = {r["id"]: r["kind"] for r in conn.execute("SELECT id, kind FROM goals")}
    for link in links:
        if link["id"] not in kinds:
            bad_request("There is no goal %s to count this toward." % link["id"])
        if kinds[link["id"]] == "number":
            bad_request("A goal that is a number you log is not counted through links.")
    return links


def entry_links(conn, entry_id):
    return [{"id": r["goal_id"], "amount": fmt_number(r["amount"])}
            for r in conn.execute("SELECT goal_id, amount FROM entry_goals WHERE entry_id = ?", (entry_id,))]


def set_links(conn, entry_id, links):
    conn.execute("DELETE FROM entry_goals WHERE entry_id = ?", (entry_id,))
    conn.executemany("INSERT INTO entry_goals (entry_id, goal_id, amount) VALUES (?, ?, ?)",
                     [(entry_id, l["id"], l["amount"]) for l in links])


def week_bounds(day):
    """(Monday, the Monday after) of the week that holds `day`, as 'YYYY-MM-DD'."""
    d = dt.date.fromisoformat(str(day)[:10])
    monday = d - dt.timedelta(days=d.weekday())
    return monday.isoformat(), (monday + dt.timedelta(days=7)).isoformat()


def week_total_before(conn, goal_id, at, entry_id=None):
    """The amounts linked to a goal in the week of `at`, from entries before this one: an earlier
    `at`, or the same `at` and a smaller id (every stored one, when entry_id is None). The entry
    itself is left out."""
    lo, hi = week_bounds(at)
    sql = ("SELECT COALESCE(SUM(l.amount), 0) FROM entry_goals l JOIN entries e ON e.id = l.entry_id "
           "WHERE l.goal_id = ? AND e.at >= ? AND e.at < ? AND (e.at < ? OR (e.at = ? AND e.id < ?))")
    args = [goal_id, lo, hi, at, at, entry_id if entry_id is not None else 2 ** 62]
    if entry_id is not None:
        sql += " AND e.id != ?"
        args.append(entry_id)
    return conn.execute(sql, args).fetchone()[0] or 0


def show_links(conn, links, at, entry_id=None, goals=None):
    """Links as an entry returns them, in the user's order of the goals; links to a goal that is
    gone are left out."""
    if not links:
        return []
    goals = goals if goals is not None else list_goals(conn)
    by_id = {l["id"]: l for l in links}
    out = []
    for g in goals:
        link = by_id.get(g["id"])
        if link is None or g["kind"] == "number":
            continue
        total = week_total_before(conn, g["id"], at, entry_id) + float(link["amount"])
        out.append({"id": g["id"], "amount": fmt_number(link["amount"]), "name": g["name"], "kind": g["kind"],
                    "target": g["target"], "unit": g["unit"], "week_total": fmt_number(total)})
    return out


# -- the date to work toward -------------------------------------------------------------------

def get_target_date(conn, today):
    row = conn.execute("SELECT label, date FROM target_date WHERE id = 1").fetchone()
    if row is None:
        return None
    away = (dt.date.fromisoformat(row["date"]) - dt.date.fromisoformat(today[:10])).days
    return {"label": row["label"], "date": row["date"], "days_away": away}


def set_target_date(conn, label, date):
    conn.execute("INSERT INTO target_date (id, label, date) VALUES (1, ?, ?) "
                 "ON CONFLICT(id) DO UPDATE SET label = excluded.label, date = excluded.date", (label, date))


def clear_target_date(conn):
    conn.execute("DELETE FROM target_date")
