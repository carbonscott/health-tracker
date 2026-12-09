"""Entries: the rules every entry must pass, and storing them (spec/api.md, "Entries").

Other modules use these functions: the propose crew to check proposals and to Save, the week
crew to read the log. An entry counts toward the user's goals through its links (`goals`, see
goals.py); v2's `tags` and `counts_as` are neither read nor written, and what a v2 database holds
in them comes back as stored.

    validate_entry(fields, existing=None, now=None) -> clean entry dict (no id/source/ai)
    create_entry(conn, fields, source=None, ai=None, now=None) -> entry dict
    update_entry(conn, entry_id, patch, ai=None) -> entry dict
    restore_entry(conn, entry) -> entry dict, written back exactly as it was (undo of a Save)
    preview_update(conn, entry_id, patch) -> (before, after)   # nothing stored
    get_entry(conn, entry_id) -> entry dict (raises not_found)
    delete_entry(conn, entry_id)
    list_entries(conn, date_from=None, date_to=None) -> newest first
    all_entries(conn) -> oldest first

The table `entries` (one row per entry):
    id INTEGER PRIMARY KEY, kind TEXT, at TEXT 'YYYY-MM-DDTHH:MM', title TEXT, line TEXT,
    tags TEXT (JSON list of tag strings), counts_as TEXT, minutes INTEGER, running INTEGER 0/1,
    pounds REAL, source TEXT, ai_proposed INTEGER 0/1, ai_edited INTEGER 0/1,
    created TEXT, updated TEXT
The links are in the table `entry_goals` (goals.py).
"""

import datetime as dt
import json

import goals
from web import bad_request, clock_now, not_found, parse_date, parse_time

KINDS = ("meal", "drink", "exercise", "weight")
SOURCES = ("typed", "photo", "tap")

WEIGHT_MESSAGE = "Enter a weight between 80 and 500 lb."
FIELDS = ("kind", "at", "title", "line", "goals", "minutes", "running", "pounds")
TITLE_MAX = 200
LINE_MAX = 1000

SCHEMA = """
CREATE TABLE IF NOT EXISTS entries (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    kind        TEXT NOT NULL,
    at          TEXT NOT NULL,
    title       TEXT NOT NULL,
    line        TEXT NOT NULL DEFAULT '',
    tags        TEXT NOT NULL DEFAULT '[]',
    counts_as   TEXT,
    minutes     INTEGER,
    running     INTEGER NOT NULL DEFAULT 0,
    pounds      REAL,
    source      TEXT NOT NULL DEFAULT 'typed',
    ai_proposed INTEGER NOT NULL DEFAULT 0,
    ai_edited   INTEGER NOT NULL DEFAULT 0,
    created     TEXT NOT NULL,
    updated     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS entries_at ON entries (at);
"""


def init_db(conn):
    conn.executescript(SCHEMA)


def weight_title(pounds):
    return "Weight, %.1f lb" % pounds


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def validate_entry(fields, existing=None, now=None):
    """The whole entry, checked and cleaned: `fields` over `existing` (for an edit).

    Returns {"kind", "at", "title", "line", "goals", "minutes", "running", "pounds"} with the
    fields of other kinds set to None. `goals` is checked for its shape only ([{"id", "amount"}]);
    the storing functions check it against the goals. Raises bad_request.
    """
    if not isinstance(fields, dict):
        bad_request("An entry must be a JSON object.")
    merged = {}
    if existing:
        merged.update({k: existing.get(k) for k in FIELDS})
    for k in FIELDS:
        if k in fields:
            merged[k] = fields[k]

    kind = merged.get("kind")
    if kind not in KINDS:
        bad_request("The kind must be meal, drink, exercise or weight.")

    if "at" in fields or not existing:
        raw_at = merged.get("at")
        if raw_at is None or raw_at == "":
            if existing:
                bad_request("An entry needs a time.")
            at = parse_time(now) if now else clock_now()
        else:
            at = parse_time(raw_at)
            if at is None:
                bad_request("The time must look like 2026-12-09T15:10.")
    else:
        at = parse_time(merged.get("at")) or clock_now()

    clean = {"kind": kind, "at": at, "title": None, "line": "", "goals": goals.check_shape(merged.get("goals"), kind),
             "minutes": None, "running": None, "pounds": None}

    line = merged.get("line")
    if line is None:
        line = ""
    if not isinstance(line, str):
        bad_request("The line must be text.")
    line = line.strip()
    if len(line) > LINE_MAX:
        bad_request("The line is longer than %d characters." % LINE_MAX)
    clean["line"] = line

    if kind == "weight":
        pounds = merged.get("pounds")
        if not _is_number(pounds) or pounds != pounds or pounds < 80 or pounds > 500:
            bad_request(WEIGHT_MESSAGE)
        pounds = round(float(pounds), 1)
        clean["pounds"] = pounds
        title = merged.get("title")
        if title is not None and not isinstance(title, str):
            bad_request("The title must be text.")
        title = (title or "").strip()
        old_auto = existing and existing.get("pounds") is not None and \
            existing.get("title") == weight_title(existing["pounds"])
        if not title or ("title" not in fields and old_auto):
            title = weight_title(pounds)
        if len(title) > TITLE_MAX:
            bad_request("The title is longer than %d characters." % TITLE_MAX)
        clean["title"] = title
        return clean

    title = merged.get("title")
    if not isinstance(title, str) or not title.strip():
        bad_request("Say what it was: the title cannot be empty.")
    title = title.strip()
    if len(title) > TITLE_MAX:
        bad_request("The title is longer than %d characters." % TITLE_MAX)
    clean["title"] = title

    if kind in ("meal", "drink"):
        return clean

    # exercise
    minutes = merged.get("minutes")
    if minutes is not None:
        if isinstance(minutes, float) and minutes.is_integer():
            minutes = int(minutes)
        if not isinstance(minutes, int) or isinstance(minutes, bool) or minutes < 1 or minutes > 300:
            bad_request("Minutes must be a whole number from 1 to 300.")
    clean["minutes"] = minutes

    running = merged.get("running")
    if running is None:
        running = False
    if not isinstance(running, bool):
        bad_request("running must be true or false.")
    if running and minutes is not None:
        bad_request("A timer that is still running has no minutes yet.")
    clean["running"] = running
    return clean


# -- storing -------------------------------------------------------------------------------

def row_to_entry(row):
    kind = row["kind"]
    if row["ai_proposed"]:
        ai = {"proposed": True, "edited": bool(row["ai_edited"])}
    else:
        ai = None
    try:
        tags = json.loads(row["tags"] or "[]")
    except ValueError:
        tags = []
    return {
        "id": row["id"],
        "kind": kind,
        "at": row["at"],
        "title": row["title"],
        "line": row["line"] or "",
        "tags": tags if kind in ("meal", "drink") else [],
        "counts_as": row["counts_as"] if kind == "exercise" else None,
        "minutes": row["minutes"] if kind == "exercise" else None,
        "running": bool(row["running"]) if kind == "exercise" else None,
        "pounds": row["pounds"] if kind == "weight" else None,
        "source": row["source"],
        "ai": ai,
    }


def _with_links(conn, entry, goal_list=None):
    """The entry with its links, as an entry is returned (spec/api.md, "Goal links")."""
    if entry["kind"] == "weight":
        entry["goals"] = []
    else:
        entry["goals"] = goals.show_links(conn, goals.entry_links(conn, entry["id"]), entry["at"], entry["id"],
                                          goal_list)
    return entry


def _stamp():
    return dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def _check_ai(ai):
    if ai is None:
        return None
    if not isinstance(ai, dict) or not isinstance(ai.get("edited", False), bool):
        bad_request("ai must be {\"proposed\": true, \"edited\": true or false}.")
    return {"proposed": True, "edited": bool(ai.get("edited", False))}


def create_entry(conn, fields, source=None, ai=None, now=None):
    """Check and store a new entry. `source` defaults to fields["source"], then "typed"."""
    clean = validate_entry(fields, now=now)
    links = goals.check_links(conn, clean["goals"], kind=clean["kind"])
    if source is None:
        source = fields.get("source") if isinstance(fields, dict) else None
        if source is None or source == "":
            source = "typed"
    if source not in SOURCES:
        bad_request("The source must be typed, photo or tap.")
    ai = _check_ai(ai)
    stamp = _stamp()
    cur = conn.execute(
        "INSERT INTO entries (kind, at, title, line, tags, counts_as, minutes, running, pounds, source,"
        " ai_proposed, ai_edited, created, updated) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (clean["kind"], clean["at"], clean["title"], clean["line"], "[]",
         None, clean["minutes"], 1 if clean["running"] else 0, clean["pounds"], source,
         1 if ai else 0, 1 if ai and ai["edited"] else 0, stamp, stamp))
    goals.set_links(conn, cur.lastrowid, links)
    return get_entry(conn, cur.lastrowid)


def get_entry(conn, entry_id):
    row = None
    try:
        entry_id = int(entry_id)
    except (TypeError, ValueError):
        entry_id = None
    if entry_id is not None:
        row = conn.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone()
    if row is None:
        not_found("There is no entry %s." % entry_id)
    return _with_links(conn, row_to_entry(row))


def preview_update(conn, entry_id, patch):
    """(before, after) of an edit, checked, without storing it. `after` carries its links as
    they would be once stored."""
    if not isinstance(patch, dict):
        bad_request("A change must be a JSON object.")
    before = get_entry(conn, entry_id)
    clean = validate_entry(patch, existing=before)
    after = dict(before)
    after.update(clean)
    after["goals"] = goals.show_links(conn, goals.check_links(conn, clean["goals"], kind=clean["kind"]),
                                      after["at"], before["id"])
    if isinstance(patch.get("source"), str) and patch["source"] in SOURCES:
        after["source"] = patch["source"]
    return before, after


def update_entry(conn, entry_id, patch, ai=None):
    """Apply `patch` to an entry; the whole entry must still pass. `ai` marks it as proposed."""
    before, after = preview_update(conn, entry_id, patch)
    if "source" in patch and patch["source"] not in SOURCES:
        bad_request("The source must be typed, photo or tap.")
    ai = _check_ai(ai)
    if ai is None:
        ai = before["ai"]
    conn.execute(
        "UPDATE entries SET kind=?, at=?, title=?, line=?, tags=?, counts_as=?, minutes=?, running=?, pounds=?,"
        " source=?, ai_proposed=?, ai_edited=?, updated=? WHERE id=?",
        (after["kind"], after["at"], after["title"], after["line"], json.dumps(after["tags"]),
         after["counts_as"], after["minutes"], 1 if after["running"] else 0, after["pounds"], after["source"],
         1 if ai else 0, 1 if ai and ai["edited"] else 0, _stamp(), before["id"]))
    goals.set_links(conn, before["id"], [{"id": l["id"], "amount": l["amount"]} for l in after["goals"]])
    return get_entry(conn, before["id"])


def restore_entry(conn, entry):
    """Write an entry back exactly as it was (as get_entry returned it): every field, its id,
    its source, its ai mark and its links (a link to a goal that is gone is left out). Used to undo
    a Save. Raises bad_request when it breaks a rule."""
    if not isinstance(entry, dict):
        bad_request("An entry to restore must be a JSON object.")
    try:
        entry_id = int(entry.get("id"))
    except (TypeError, ValueError):
        bad_request("An entry to restore needs its id.")
    if isinstance(entry.get("id"), bool) or entry_id < 1:
        bad_request("An entry to restore needs its id.")
    clean = validate_entry(entry)
    links = goals.check_links(conn, clean["goals"], strict=False, kind=clean["kind"])
    tags = entry.get("tags") if isinstance(entry.get("tags"), list) else []
    counts_as = entry.get("counts_as") if isinstance(entry.get("counts_as"), str) else None
    source = entry.get("source") or "typed"
    if source not in SOURCES:
        bad_request("The source must be typed, photo or tap.")
    ai = _check_ai(entry.get("ai"))
    stamp = _stamp()
    values = (clean["kind"], clean["at"], clean["title"], clean["line"], json.dumps(tags),
              counts_as, clean["minutes"], 1 if clean["running"] else 0, clean["pounds"], source,
              1 if ai else 0, 1 if ai and ai["edited"] else 0)
    if conn.execute("SELECT 1 FROM entries WHERE id = ?", (entry_id,)).fetchone():
        conn.execute("UPDATE entries SET kind=?, at=?, title=?, line=?, tags=?, counts_as=?, minutes=?, running=?,"
                     " pounds=?, source=?, ai_proposed=?, ai_edited=?, updated=? WHERE id=?",
                     values + (stamp, entry_id))
    else:
        conn.execute("INSERT INTO entries (kind, at, title, line, tags, counts_as, minutes, running, pounds, source,"
                     " ai_proposed, ai_edited, created, updated, id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     values + (stamp, stamp, entry_id))
    goals.set_links(conn, entry_id, links)
    return get_entry(conn, entry_id)


def delete_entry(conn, entry_id):
    e = get_entry(conn, entry_id)
    conn.execute("DELETE FROM entry_goals WHERE entry_id = ?", (e["id"],))
    conn.execute("DELETE FROM entries WHERE id = ?", (e["id"],))
    return e


def list_entries(conn, date_from=None, date_to=None):
    """Entries newest first; date_from/date_to ('YYYY-MM-DD') limit it to those days, both included."""
    sql, args = "SELECT * FROM entries", []
    where = []
    if date_from:
        where.append("at >= ?")
        args.append(date_from)
    if date_to:
        where.append("at < ?")
        args.append((dt.date.fromisoformat(date_to) + dt.timedelta(days=1)).isoformat())
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY at DESC, id DESC"
    goal_list = goals.list_goals(conn)
    return [_with_links(conn, row_to_entry(r), goal_list) for r in conn.execute(sql, args).fetchall()]


def all_entries(conn):
    """Every entry, oldest first."""
    goal_list = goals.list_goals(conn)
    return [_with_links(conn, row_to_entry(r), goal_list)
            for r in conn.execute("SELECT * FROM entries ORDER BY at ASC, id ASC").fetchall()]


def check_date(value, name):
    d = parse_date(value)
    if d is None:
        bad_request("%s must be a date like 2026-12-09." % name)
    return d
