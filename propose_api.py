"""POST /api/propose and POST /api/save (spec/api.md, "Tell Claude, and a photo").

Propose sends the words and/or the photo to Claude and checks every proposal it answers with by
the rules a hand-made entry must pass; nothing is stored. Save stores what the user kept, all
or nothing, and marks each entry as proposed by Claude.
"""

from __future__ import annotations

import sys

import claude_ai
import entries
import goals
import propose_ai
from web import ApiError, bad_request, parse_time

MAX_TEXT = 2000
SAVE_SOURCES = ("typed", "photo")


def _links_and_line(conn, fields: dict, kind, goal_list: list, *, is_patch: bool) -> dict:
    """Claude's fields with their links checked against the goals: a link that cannot stand is
    taken off, the rest stay. While there are no goals there is no link and no line (a create
    gets an empty line, a patch carries none)."""
    fields = dict(fields)
    if not goal_list:
        fields.pop("goals", None)
        if is_patch:
            fields.pop("line", None)
        else:
            fields["line"] = ""
        return fields
    if "goals" in fields or not is_patch:
        fields["goals"] = goals.check_links(conn, fields.get("goals"), strict=False, kind=kind)
    return fields


def _public(entry: dict) -> dict:
    """An entry as a proposal shows it: the entry's fields, no id, source or ai."""
    return {k: v for k, v in entry.items() if k not in ("id", "source", "ai")}


def _fields(value) -> dict:
    """Only the fields of an entry that Claude may set."""
    if not isinstance(value, dict):
        raise ApiError(400, "bad_request", "not an object")
    return {k: v for k, v in value.items() if k in entries.FIELDS}


# ---------- checking Claude's answer ----------

def check_choice(conn, choice, entry: dict, now: str, goal_list: list):
    """The choice with its rule-breaking options left out, or None (spec/api.md, "choice")."""
    if not isinstance(choice, dict):
        return None
    question, guess, options = choice.get("question"), choice.get("guess"), choice.get("options")
    if not isinstance(question, str) or not question.strip() or not isinstance(options, list):
        return None
    if not isinstance(guess, int) or isinstance(guess, bool):
        return None
    kept, new_guess = [], None
    for i, option in enumerate(options):
        if not isinstance(option, dict) or not isinstance(option.get("label"), str) or not option["label"].strip():
            continue
        try:
            patch = _fields(option.get("patch"))
            patch = _links_and_line(conn, patch, patch.get("kind") or entry.get("kind"), goal_list, is_patch=True)
            entries.validate_entry(dict(entry, **patch), now=now)
        except ApiError:
            continue
        if i == guess:
            new_guess = len(kept)
        kept.append({"label": option["label"].strip(), "patch": patch})
    if new_guess is None or len(kept) < 2:
        return None
    if len(kept) > 4:        # two to four options: keep the guess and the ones nearest the start
        if new_guess >= 4:
            return None
        kept = kept[:4]
    return {"question": question.strip(), "guess": new_guess, "options": kept}


def check_proposal(conn, p, *, default_at: str, now: str, goal_list: list | None = None) -> dict:
    """One proposal, checked like a hand-made entry, its links against the goals. Raises ApiError
    when it breaks a rule."""
    if goal_list is None:
        goal_list = goals.list_goals(conn)
    if not isinstance(p, dict):
        raise ApiError(400, "bad_request", "a proposal must be an object")
    why = p.get("why") if isinstance(p.get("why"), str) else ""
    if p.get("op") == "create":
        fields = _fields(p.get("entry"))
        if fields.get("at") in (None, ""):
            fields["at"] = default_at
        fields = _links_and_line(conn, fields, fields.get("kind"), goal_list, is_patch=False)
        clean = entries.validate_entry(fields, now=now)
        choice = check_choice(conn, p.get("choice"), clean, now, goal_list)
        clean["goals"] = goals.show_links(conn, clean["goals"], clean["at"], goals=goal_list)
        return {"op": "create", "entry": clean, "why": why.strip(), "choice": choice}
    if p.get("op") == "update":
        entry_id = p.get("id")
        if not isinstance(entry_id, int) or isinstance(entry_id, bool):
            raise ApiError(400, "bad_request", "an update needs the id of an entry")
        patch = _fields(p.get("patch"))
        before = entries.get_entry(conn, entry_id)
        patch = _links_and_line(conn, patch, patch.get("kind") or before["kind"], goal_list, is_patch=True)
        if not patch:
            raise ApiError(400, "bad_request", "an update must change something")
        before, after = entries.preview_update(conn, entry_id, patch)
        return {"op": "update", "id": before["id"], "patch": patch, "before": before, "entry": _public(after),
                "why": why.strip()}
    raise ApiError(400, "bad_request", "op must be create or update")


def check_answer(conn, answer: dict, *, default_at: str, now: str) -> dict:
    reading = answer.get("reading") if isinstance(answer, dict) else None
    proposals = answer.get("proposals") if isinstance(answer, dict) else None
    if not isinstance(proposals, list):
        raise ApiError(502, "claude_error", "Claude's answer was not in the expected format. Try again.")
    out, dropped = [], 0
    goal_list = goals.list_goals(conn)
    for p in proposals:
        try:
            out.append(check_proposal(conn, p, default_at=default_at, now=now, goal_list=goal_list))
        except ApiError as e:
            dropped += 1
            print("propose: left out a proposal (%s): %.300r" % (e.message, p), file=sys.stderr, flush=True)
    return {"reading": reading.strip() if isinstance(reading, str) else "", "dropped": dropped, "proposals": out}


# ---------- the routes ----------

def propose(req):
    body = req.body if isinstance(req.body, dict) else {}
    now = req.now
    text = body.get("text")
    if text is None:
        text = ""
    if not isinstance(text, str):
        bad_request("The words must be text.")
    text = text.strip()
    if len(text) > MAX_TEXT:
        bad_request("That is too long for one go (2000 characters at most).")
    photo = body.get("photo")
    jpeg, photo_time = None, None
    if photo not in (None, ""):
        try:
            jpeg = claude_ai.prepare_photo(claude_ai.decode_photo(photo))    # in memory only, never written
        except claude_ai.PhotoError as e:
            bad_request(str(e))
        photo = None
        raw_time = body.get("photo_time")
        if raw_time not in (None, ""):
            photo_time = parse_time(raw_time)
            if photo_time is None:
                bad_request("The photo's time must look like 2026-12-09T12:25.")
        else:
            photo_time = now
    if not text and jpeg is None:
        bad_request("Type or dictate what you ate, drank or did, or add a photo.")
    try:
        answer, elapsed_ms = propose_ai.ask_claude(text=text, jpeg=jpeg, photo_time=photo_time, now=now,
                                                   goals=goals.list_goals(req.conn),
                                                   entries=entries.list_entries(req.conn))
    except claude_ai.ClaudeError as e:
        raise ApiError(e.status, e.code, e.message)
    finally:
        jpeg = None
    result = check_answer(req.conn, answer, default_at=photo_time or now, now=now)
    return {"reading": result["reading"], "elapsed_ms": elapsed_ms, "dropped": result["dropped"],
            "proposals": result["proposals"]}


def save(req):
    """Store every change or none: the request's transaction is rolled back when this raises."""
    body = req.body if isinstance(req.body, dict) else {}
    source = body.get("source")
    if source in (None, ""):
        source = "typed"
    if source not in SAVE_SOURCES:
        bad_request("The source must be typed or photo.")
    changes = body.get("changes")
    if not isinstance(changes, list):
        bad_request("Send the changes to save as a list.")
    saved = []
    for n, change in enumerate(changes, 1):
        if not isinstance(change, dict):
            bad_request("Change %d is not an object." % n)
        edited = change.get("edited", False)
        if not isinstance(edited, bool):
            bad_request("edited must be true or false.")
        ai = {"proposed": True, "edited": edited}
        if change.get("op") == "create":
            fields = change.get("entry")
            if not isinstance(fields, dict):
                bad_request("Change %d has no entry." % n)
            saved.append(entries.create_entry(req.conn, _fields(fields), source=source, ai=ai, now=req.now))
        elif change.get("op") == "update":
            patch = change.get("patch")
            if not isinstance(patch, dict):
                bad_request("Change %d has no patch." % n)
            saved.append(entries.update_entry(req.conn, change.get("id"), _fields(patch), ai=ai))
        else:
            bad_request("Change %d must be a create or an update." % n)
    return {"saved": saved}


ROUTES = [
    ("POST", r"/api/propose", propose),
    ("POST", r"/api/save", save),
]
