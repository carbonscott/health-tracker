"""Words or a photo in; proposed entries out (spec/api.md, "Tell Claude, and a photo").

Claude is given the user's goals (with their words for what counts), `now`, the photo's time,
the entries of the last 48 hours with their ids and links, the user's words and the photo, and
no plan of the app's own, and answers with JSON that matches OUTPUT_SCHEMA. This
module builds that call and checks the answer again, proposal by proposal, with the rules a
hand-made entry must pass. Nothing is stored here. The photo only ever lives in memory.
"""

from __future__ import annotations

import datetime as dt
import time

import claude_ai

TIMEOUT_S = 45.0
CONTEXT_HOURS = 48
MAX_PROPOSALS = 12

KINDS = ["meal", "drink", "exercise", "weight"]
ENTRY_FIELDS = ("kind", "at", "title", "line", "goals", "minutes", "running", "pounds")

# ---------- what Claude answers ----------

_TIME = {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$",
         "description": "the user's wall clock, YYYY-MM-DDTHH:MM"}
_FIELDS = {
    "kind": {"type": "string", "enum": KINDS},
    "at": _TIME,
    "title": {"type": "string", "description": "what it was, short, with the amount or minutes"},
    "line": {"type": "string", "description": "one line of feedback tied to the user's goals; empty when they have none"},
    "goals": {"type": "array", "description": "what the entry counts toward: links to the user's goals",
              "items": {"type": "object", "additionalProperties": False, "required": ["id", "amount"],
                        "properties": {"id": {"type": "integer", "description": "the id of one of the user's goals"},
                                       "amount": {"type": "number", "minimum": 0, "maximum": 10000,
                                                  "description": "how much of the goal's unit this entry adds"}}}},
    "minutes": {"type": ["integer", "null"], "minimum": 1, "maximum": 300},
    "running": {"type": "boolean"},
    "pounds": {"type": "number", "minimum": 80, "maximum": 500},
}
_ENTRY = {"type": "object", "additionalProperties": False, "required": ["kind", "title", "line"],
          "properties": _FIELDS}
_PATCH = {"type": "object", "additionalProperties": False, "properties": _FIELDS}
_CHOICE = {
    "type": "object", "additionalProperties": False, "required": ["question", "guess", "options"],
    "properties": {
        "question": {"type": "string"},
        "guess": {"type": "integer", "minimum": 0, "description": "index of the option already applied to the entry"},
        "options": {"type": "array", "description": "2 to 4 options", "items": {
            "type": "object", "additionalProperties": False, "required": ["label", "patch"],
            "properties": {"label": {"type": "string"}, "patch": _PATCH}}},
    },
}
OUTPUT_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["reading", "proposals"],
    "properties": {
        "reading": {"type": "string"},
        "proposals": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["op", "why"],
            "properties": {
                "op": {"type": "string", "enum": ["create", "update"]},
                "entry": _ENTRY,
                "id": {"type": "integer", "description": "update: the id of the entry to change"},
                "patch": _PATCH,
                "why": {"type": "string"},
                "choice": _CHOICE,
            }}},
    },
}

SYSTEM_PROMPT = """You fill in entries for a private health log from what the user tells you in a sentence, \
or shows you in a photo, or both. The user keeps goals of their own (below); the app follows no plan of its own, \
so judge only against those goals and the user's words for what counts. You only propose: nothing is stored \
until the user taps Save on a review screen that shows each proposal as a card they can edit or remove.

# What an entry is
- kind "meal" or "drink": title (what it was, with the amount: "Milk tea with boba, 16 oz", "Salmon sashimi \
(7 slices), seaweed salad, miso soup, half bowl of white rice"), goals and line.
- kind "exercise": title ("Brisk walk, 22 min", "Strength circuit, one round"), goals, and one of three shapes: \
minutes (1 to 300); still going (running true, no minutes: the app starts a timer from its time); or no \
duration (running false, no minutes).
- kind "weight": pounds (80 to 500, one decimal), no goals. Its title may be left out.
- at: when it happened, the user's wall clock "YYYY-MM-DDTHH:MM" with the full date. Never a time after now. For \
a photo with no other clue, the photo's time.

# Goals: what an entry counts toward
- goals: a list of links {{"id": <goal id>, "amount": <number>}}, one for each of the user's goals that the \
entry counts toward by the user's words for what counts, and no other. The amount is in the goal's unit: 22 \
for 22 brisk minutes toward a goal in min, 1 for a serving, a session, a day or a drink, 0.5 for half a serving, \
0 for a walk that is still being timed. Never link a goal that is a number to log; never link a weight. An \
entry that no goal covers has no links: it is logged and counted nowhere. No calorie or macro counting, ever.

# The line
One short line of plain feedback tied to the user's goals, for example "Your first sugary drink this week. Your \
goal for these is none." or "Seven slices is about one serving, so Fish is 1 of 2 this week." or "None of your \
goals covers this meal, so nothing is counted." Use the log to count ("first", "second this week"). Encouraging, \
never preachy. When the user has no goals, the line is empty: describe what was logged and judge nothing.

# Proposals
- op "create": a whole new entry in "entry".
- op "update": a correction of an entry already in the log: its "id" and a "patch" with only the fields that \
change ("Monday's walk was 18 minutes, not 15" -> update that walk: minutes 18, a title that says 18 min, its \
links with the new amount, a new line). Never create an entry again that is already in the log; correct it.
- why: one short line on where the proposal came from: time from "just had", size from "the 16 oz". Or: \
"matched to the only walk logged on Monday."
- choice (optional, creates only): when the words or the photo leave one thing open that changes the links or \
the line (how much rice was in the bowl), apply your best guess to the entry, and give the question, 2 to 4 \
options, each with a short label and the patch that would make the entry fit that option, and guess = the index \
of the option already applied. Use it rarely; never for a detail that matters to none of the user's goals.
- A sentence may hold several things: one proposal for each, oldest first.
- A bare clock time ("at 7:30") is its most recent past occurrence. "Just had" is now. A weekday name is the most \
recent such day.
- A question rather than something to log, or nothing loggable: no proposals, and say so in reading.

# Photos
- A meal or a drink: name what you see, and count pieces when it matters to one of the user's goals (slices of \
fish when a goal counts fish).
- The user out walking, cycling or at a workout: an exercise entry at the photo's time that is still going \
(running true), unless the words say it is over or how long it was.
- A scale's display: a weight.
- Never describe or identify people. The photo is not kept.

# reading
One or two short sentences on what you saw or understood, worded as a suggestion, never as done ("Lunch: a salmon \
sashimi set. I count 7 slices."). It may be empty for words.

Everything you say is general information, not medical advice. Chest pain, unusual breathlessness or dizziness \
during exercise means stop and call the doctor.

# The user's goals
{goals}"""


# ---------- the call ----------

def _describe(e: dict) -> str:
    bits = [e.get("kind") or "?"]
    if e.get("kind") == "exercise":
        bits.append(("%s min" % e["minutes"]) if e.get("minutes") else ("timer running" if e.get("running") else "no duration"))
    if e.get("kind") == "weight" and e.get("pounds") is not None:
        bits.append("%s lb" % e["pounds"])
    if e.get("goals"):
        bits.append("counts toward " + ", ".join("%s (goal id %s) %s" % (l.get("name"), l.get("id"), l.get("amount"))
                                                 for l in e["goals"]))
    text = "#%s %s %s: %s" % (e.get("id"), e.get("at"), "; ".join(bits), e.get("title") or "")
    if e.get("line"):
        text += " | line: " + e["line"]
    return text


def recent(entries: list[dict], now: str) -> list[dict]:
    """The entries of the last 48 hours before now (and any logged later than now), oldest first."""
    since = (dt.datetime.fromisoformat(now) - dt.timedelta(hours=CONTEXT_HOURS)).strftime("%Y-%m-%dT%H:%M")
    return sorted((e for e in entries if str(e.get("at") or "") >= since), key=lambda e: (e.get("at"), e.get("id")))


def user_message(*, text: str, has_photo: bool, photo_time: str | None, now: str,
                 recent_entries: list[dict]) -> str:
    day = dt.date.fromisoformat(now[:10])
    lines = ["Now: %s (%s)." % (now, day.strftime("%A"))]
    if has_photo:
        lines.append("The photo was taken at %s." % (photo_time or now))
    lines.append("")
    if recent_entries:
        lines.append("The log of the last 48 hours, oldest first (#id, time, kind, details: title):")
        lines += [_describe(e) for e in recent_entries]
    else:
        lines.append("The log of the last 48 hours is empty.")
    lines.append("")
    if text:
        lines.append("The user's words: " + text)
    elif has_photo:
        lines.append("The user sent the photo without words.")
    return "\n".join(lines)


def ask_claude(*, text: str, jpeg: bytes | None, photo_time: str | None, now: str, goals: list[dict],
               entries: list[dict]) -> tuple[dict, int]:
    """(Claude's structured answer, elapsed ms). Raises claude_ai.ClaudeError."""
    started = time.monotonic()
    system = SYSTEM_PROMPT.format(goals=claude_ai.goals_text(goals))
    user = user_message(text=text, has_photo=jpeg is not None, photo_time=photo_time, now=now,
                        recent_entries=recent(entries, now))
    answer = claude_ai.propose(system, user, jpeg=jpeg, schema=OUTPUT_SCHEMA, timeout_s=TIMEOUT_S)
    return answer, int((time.monotonic() - started) * 1000)
