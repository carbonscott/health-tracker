"""POST /api/ask: a question about the log, answered by Claude through one read-only SQL tool
on an in-memory copy of the log (spec/api.md, "Ask"). Asking changes nothing."""

from __future__ import annotations

import ask_ai
import claude_ai
import entries
from web import ApiError, bad_request

MAX_QUESTION = 1000
MAX_ANSWER = 4000


def current_plan(conn, now):
    """The GET /api/plan answer, or None when the plan module is not there yet."""
    try:
        import plan
    except ImportError:
        return None
    info = getattr(plan, "get_plan", None) or getattr(plan, "plan_info", None)
    return info(conn, now) if info else None


def clean_history(value) -> list[dict]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise bad_request("history must be a list of earlier questions with their answers.")
    turns = []
    for turn in value:
        if not isinstance(turn, dict) or not isinstance(turn.get("q"), str) or not isinstance(turn.get("a"), str):
            raise bad_request("Each earlier turn of history needs a question q and an answer a.")
        turns.append({"q": turn["q"].strip()[:MAX_QUESTION], "a": turn["a"].strip()[:MAX_ANSWER]})
    return turns


def ask(req):
    body = req.body if isinstance(req.body, dict) else {}
    question = body.get("question")
    if not isinstance(question, str) or not question.strip():
        raise bad_request("Type a question first.")
    question = question.strip()
    if len(question) > MAX_QUESTION:
        raise bad_request("That question is too long (1000 characters at most).")
    history = clean_history(body.get("history"))
    try:
        return ask_ai.answer(question=question, history=history, entries=entries.all_entries(req.conn),
                             plan=current_plan(req.conn, req.now), plan_rules=claude_ai.plan_rules(), now=req.now)
    except claude_ai.ClaudeError as e:
        raise ApiError(e.status, e.code, e.message)


ROUTES = [
    ("POST", r"/api/ask", ask),
]
