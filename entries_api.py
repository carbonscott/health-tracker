"""HTTP routes for entries and the export (spec/api.md, "Entries" and "Export")."""

import csv
import io

import entries
from web import Raw, bad_request


def init_db(conn):
    entries.init_db(conn)


def _id(req):
    return int(req.params[0])


def list_handler(req):
    date_from = req.query.get("from")
    date_to = req.query.get("to")
    if date_from:
        date_from = entries.check_date(date_from, "from")
    if date_to:
        date_to = entries.check_date(date_to, "to")
    return {"entries": entries.list_entries(req.conn, date_from, date_to)}


def create_handler(req):
    body = req.body
    if not isinstance(body, dict):
        bad_request("An entry must be a JSON object.")
    if "ai" in body and body["ai"] is not None:
        bad_request("Only Save marks an entry as proposed by Claude.")
    now = req.now if body.get("at") in (None, "") else None
    return 201, entries.create_entry(req.conn, body, now=now)


def get_handler(req):
    return entries.get_entry(req.conn, _id(req))


def patch_handler(req):
    body = req.body
    if not isinstance(body, dict):
        bad_request("A change must be a JSON object.")
    body = {k: v for k, v in body.items() if k not in ("id", "ai", "now")}
    return entries.update_entry(req.conn, _id(req), body)


def delete_handler(req):
    e = entries.delete_entry(req.conn, _id(req))
    return {"ok": True, "deleted": e["id"]}


def restore_handler(req):
    """Undo of a Save, all or nothing: {"delete": [ids of the entries it created],
    "restore": [the entries it changed, as they were before]} -> {"deleted": [...], "restored": [...]}."""
    body = req.body
    delete, restore = body.get("delete") or [], body.get("restore") or []
    if not isinstance(delete, list) or not isinstance(restore, list):
        bad_request("delete and restore must be lists.")
    if not delete and not restore:
        bad_request("There is nothing to undo.")
    deleted = [entries.delete_entry(req.conn, i)["id"] for i in delete]
    restored = [entries.restore_entry(req.conn, e) for e in restore]
    return {"deleted": deleted, "restored": restored}


def export_json(req):
    return {"entries": entries.all_entries(req.conn)}


CSV_COLUMNS = ["id", "kind", "at", "title", "tags", "line", "counts_as", "minutes", "running", "pounds",
               "source", "ai_proposed", "ai_edited", "goals"]


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    return v


def export_csv(req):
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\r\n")
    w.writerow(CSV_COLUMNS)
    for e in entries.all_entries(req.conn):
        ai = e.get("ai")
        w.writerow([_cell(x) for x in (
            e["id"], e["kind"], e["at"], e["title"], " ".join(e["tags"] or []), e["line"],
            e["counts_as"], e["minutes"], e["running"], e["pounds"], e["source"],
            bool(ai), (ai["edited"] if ai else None),
            "; ".join("%s=%s" % (l["name"], l["amount"]) for l in e.get("goals") or []))])
    return Raw(200, "text/csv; charset=utf-8", out.getvalue().encode("utf-8"),
               {"Content-Disposition": 'attachment; filename="health-log.csv"'})


ROUTES = [
    ("GET", r"/api/entries", list_handler),
    ("POST", r"/api/entries", create_handler),
    ("POST", r"/api/entries/restore", restore_handler),
    ("GET", r"/api/entries/(\d+)", get_handler),
    ("PATCH", r"/api/entries/(\d+)", patch_handler),
    ("DELETE", r"/api/entries/(\d+)", delete_handler),
    ("GET", r"/api/export\.json", export_json),
    ("GET", r"/api/export\.csv", export_csv),
]
