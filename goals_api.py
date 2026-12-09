"""HTTP routes for goals, the common goals and the date to work toward (spec/api.md, "Goals").

POST /api/goals/suggest (Suggest from my notes) is the claude crew's: it lives in goals_suggest_api
when that module is there.
"""

import goals
from web import bad_request, parse_date


def init_db(conn):
    goals.init_db(conn)


def list_handler(req):
    return {"goals": goals.list_goals(req.conn)}


def create_handler(req):
    body = {k: v for k, v in req.body.items() if k != "now"}
    return 201, goals.create_goal(req.conn, body, req.today)


def patch_handler(req):
    body = {k: v for k, v in req.body.items() if k not in ("id", "now", "rule", "since")}
    return goals.update_goal(req.conn, req.params[0], body)


def delete_handler(req):
    g = goals.delete_goal(req.conn, req.params[0])
    return {"ok": True, "deleted": g["id"]}


def order_handler(req):
    return {"goals": goals.reorder(req.conn, req.body.get("order"))}


def common_handler(req):
    return {"common": goals.common_goals(req.conn)}


def get_target_date(req):
    return {"target_date": goals.get_target_date(req.conn, req.today)}


def put_target_date(req):
    label, date = req.body.get("label"), req.body.get("date")
    if not isinstance(label, str) or not label.strip() or len(label.strip()) > 60:
        bad_request(goals.TARGET_DATE_MESSAGE)
    day = parse_date(date)
    if day is None:
        bad_request(goals.TARGET_DATE_MESSAGE)
    goals.set_target_date(req.conn, label.strip(), day)
    return {"target_date": goals.get_target_date(req.conn, req.today)}


def delete_target_date(req):
    goals.clear_target_date(req.conn)
    return {"target_date": None}


ROUTES = [
    ("GET", r"/api/goals", list_handler),
    ("POST", r"/api/goals", create_handler),
    ("GET", r"/api/goals/common", common_handler),
    ("PUT", r"/api/goals/order", order_handler),
    ("PATCH", r"/api/goals/(\d+)", patch_handler),
    ("DELETE", r"/api/goals/(\d+)", delete_handler),
    ("GET", r"/api/target-date", get_target_date),
    ("PUT", r"/api/target-date", put_target_date),
    ("DELETE", r"/api/target-date", delete_target_date),
]
