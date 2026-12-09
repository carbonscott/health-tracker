"""POST /api/goals/suggest: "Suggest from my notes" (spec/api.md, "Goals").

Claude is given the notes, the goals that already exist and the rules of a goal, and answers with
goals that fit the notes, each with the phrase of the notes it came from. The server checks each
one like a hand-made goal. Nothing is stored: no goal, and not the notes, which are read once and
kept nowhere (not in the database, the data folder or a log). The run has a schema and no tools.
"""

from __future__ import annotations

import time

import claude_ai
import goals
from web import ApiError, bad_request

TIMEOUT_S = 45.0
MAX_NOTES = 4000
MAX_SUGGESTIONS = 12

_GOAL = {
    "type": "object", "additionalProperties": False, "required": ["name", "kind", "unit", "counts", "from"],
    "properties": {
        "name": {"type": "string", "description": "short, 1 to 60 characters: 'Sugary drinks'"},
        "kind": {"type": "string", "enum": list(goals.KINDS)},
        "target": {"type": ["integer", "null"], "minimum": 0, "maximum": 10000,
                   "description": "more and less: the weekly target, a whole number; null for a number"},
        "unit": {"type": "string", "description": "1 to 20 characters: 'min', 'servings', 'drinks', 'lb'"},
        "direction": {"type": ["string", "null"], "enum": ["down", "up", "either", None],
                      "description": "number only: the way the number should go"},
        "counts": {"type": "string", "description": "what counts toward the goal, in plain words"},
        "from": {"type": "string", "description": "the phrase of the notes the goal came from, as written there"},
    },
}
OUTPUT_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["goals"],
    "properties": {"goals": {"type": "array", "items": _GOAL}},
}

SYSTEM_PROMPT = """You turn a person's own notes (from a doctor's visit, a coach, or their own thoughts) into goals \
for a private health log. The app follows no plan of its own: the goals you suggest come only from the notes. \
Nothing is added until the person ticks a suggestion.

# A goal
- name: short, 1 to 60 characters ("Sugary drinks", "Fish", "Dinner walk").
- kind: "more" (do more of it, with a weekly target to reach), "less" (do less of it, with a weekly limit; 0 \
means none), or "number" (a number the person logs, such as their weight; no target).
- target: more and less: a whole number from 0 to 10000 per week, in the unit. number: null.
- unit: 1 to 20 characters: "min", "sessions", "days", "servings", "drinks", "lb".
- direction: number only: "down" (lower is better), "up" or "either". Otherwise null.
- counts: one or two short sentences on what counts toward it ("Soda, juice, milk tea, sweetened coffee.").
- from: the phrase of the notes the goal came from, copied as written there ("cut the sweet drinks").

# How to suggest
- One goal for each thing in the notes that can be tracked week by week. Leave out what cannot (an \
appointment, a date, a test result). Nothing that the notes do not say.
- A goal the person already has (below) may be suggested again under the same name when the notes ask for it.
- No calorie or macro counting, no lab values, blood pressure, waist or steps: weight is the only number.
- Notes with nothing to track: an empty list.

Everything you say is general information, not medical advice.

# The goals the person already has
{goals}"""


def user_message(notes: str) -> str:
    return "The notes:\n" + notes


def check_suggestion(item, existing_names: set) -> dict:
    """One suggestion, checked like a hand-made goal. Raises ApiError when it breaks a rule."""
    if not isinstance(item, dict):
        raise ApiError(400, "bad_request", "a suggestion must be an object")
    phrase = item.get("from")
    if not isinstance(phrase, str) or not phrase.strip():
        raise ApiError(400, "bad_request", "a suggestion needs the phrase it came from")
    clean = goals.validate_goal({k: item.get(k) for k in goals.GOAL_FIELDS if k in item})
    clean["rule"] = goals.rule_of(clean)
    clean["from"] = phrase.strip()
    clean["added"] = clean["name"].casefold() in existing_names
    return {k: clean[k] for k in ("name", "kind", "target", "unit", "direction", "counts", "rule", "from", "added")}


def suggest(req):
    body = req.body if isinstance(req.body, dict) else {}
    notes = body.get("notes")
    if not isinstance(notes, str) or not notes.strip():
        bad_request("Paste or type your notes first.")
    notes = notes.strip()
    if len(notes) > MAX_NOTES:
        bad_request("Those notes are too long for one go (4000 characters at most).")
    existing = goals.list_goals(req.conn)
    started = time.monotonic()
    try:
        answer = claude_ai.propose(SYSTEM_PROMPT.format(goals=claude_ai.goals_text(existing)), user_message(notes),
                                   jpeg=None, schema=OUTPUT_SCHEMA, timeout_s=TIMEOUT_S, purpose="goals")
    except claude_ai.ClaudeError as e:
        raise ApiError(e.status, e.code, e.message)
    finally:
        notes = None                         # read once, kept nowhere
    elapsed_ms = int((time.monotonic() - started) * 1000)
    items = answer.get("goals") if isinstance(answer, dict) else None
    if not isinstance(items, list):
        raise ApiError(502, "claude_error", "Claude's answer was not in the expected format. Try again.")
    names = {g["name"].casefold() for g in existing}
    out, dropped = [], 0
    for item in items[:MAX_SUGGESTIONS]:
        try:
            out.append(check_suggestion(item, names))
        except ApiError:
            dropped += 1                     # nothing of it is logged: it may quote the notes
    dropped += max(0, len(items) - MAX_SUGGESTIONS)
    return {"suggestions": out, "dropped": dropped, "elapsed_ms": elapsed_ms}


ROUTES = [
    ("POST", r"/api/goals/suggest", suggest),
]
