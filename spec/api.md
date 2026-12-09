# The server's contract

This is what the acceptance suite in `tests/acceptance/` checks, from outside, over HTTP. The
mockup says what the app is; this page fixes the names the checks need. Where this page is
silent, the mockup and `plan.md` decide, and after them you do.

## Starting the server

    python3 server.py        # from the repository root

| Variable | Meaning | Default |
|---|---|---|
| `PORT` | port to listen on | 8430 |
| `HOST` | address to listen on | 127.0.0.1 |
| `HEALTH_DATA_DIR` | the data folder; it is created when missing | `data/` in the repository root |
| `HEALTH_CLAUDE_STUB` | path of a stub file that stands in for Claude (see `claude-stub.md`) | not set: real Claude |

The database is one SQLite file, `health.db`, in the data folder. Nothing else in the data
folder or the repository is written by a request, except the database's own side files.

Backups: the server writes a snapshot of the database to `backups/health-YYYY-MM-DD.db` in the
data folder when it starts and once a day after that (the date is the server's own), and keeps
the newest 90 snapshots.

The server needs only the Python standard library to start and to serve everything on this
page when `HEALTH_CLAUDE_STUB` is set, plus Pillow for photos. It must not need the network.

## Conventions

- Requests and responses are JSON (`Content-Type: application/json`), except the page and the
  CSV export.
- **Times are the user's wall clock**, with no zone: `YYYY-MM-DDTHH:MM`. A date is
  `YYYY-MM-DD`. Input may carry seconds; output never does. The page sends the phone's clock.
- **`now`**: every request whose answer depends on the present moment takes `now` (the query
  parameter `now` on a GET, the field `now` in the body otherwise). When it is missing the
  server uses its own clock.
- **Errors**: a status of 400 or above with the body
  `{"error": {"code": "<code>", "message": "<a sentence for the user>"}}`.

| Code | Status | When |
|---|---|---|
| `bad_request` | 400 | input that fails a rule on this page |
| `not_found` | 404 | no such entry, reminder or path |
| `claude_signed_out` | 503 | Claude Code on the server is signed out; the message names `claude auth login` |
| `claude_usage_limit` | 429 | Claude's usage limit is reached |
| `claude_timeout` | 504 | Claude did not answer in time (45 seconds for a proposal) |
| `claude_error` | 502 | any other failure to get an answer from Claude |

A Claude failure never stops the rest: entries added by hand still save.

## Health

`GET /api/health` → `{"ok": true, "commit": "<sha>"}`. `commit` is the commit the repository
is at: the full hash or its first 7 or more characters, or `"unknown"` when the folder is not
a Git checkout that `git` can read.

## Entries

An entry is one thing eaten, drunk or done, or one weight.

| Field | Type | Kinds | Rule |
|---|---|---|---|
| `id` | integer | all | set by the server |
| `kind` | string | all | `meal`, `drink`, `exercise` or `weight` |
| `at` | time | all | when it happened; defaults to `now` |
| `title` | string | all | what it was, 1 to 200 characters; for a weight it may be left out, and the server then writes `Weight, 187.4 lb` |
| `line` | string | all | the one line of feedback; may be empty |
| `tags` | list of strings | meal, drink | from the tag set in `plan.md`; at most one `added_sugar:*` and one `refined_carbs:*` |
| `counts_as` | string | exercise | `aerobic`, `strength`, `dinner_walk` or `none` (the default) |
| `minutes` | integer or null | exercise | 1 to 300, or null |
| `running` | boolean | exercise | true while a timer runs; then `minutes` must be null |
| `pounds` | number | weight | 80 to 500, kept to one decimal |
| `source` | string | all | `typed` (the default), `photo` or `tap`: how the entry was started |
| `ai` | object or null | all | null for an entry made by hand; `{"proposed": true, "edited": <bool>}` for one saved from a proposal. Set only by `POST /api/save` |

An exercise entry therefore has one of three shapes: with minutes; still running
(`running` true, `minutes` null); or no duration (`running` false, `minutes` null). Fields of
another kind may be null or left out in what the server returns.

| Request | Answer |
|---|---|
| `POST /api/entries` with the fields | 201 and the entry |
| `GET /api/entries` | 200 and `{"entries": [...]}`, newest `at` first. `?from=<date>&to=<date>` limits it to those days, both included |
| `GET /api/entries/<id>` | 200 and the entry |
| `PATCH /api/entries/<id>` with some of the fields | 200 and the entry as it now is; the whole entry must still pass the rules |
| `DELETE /api/entries/<id>` | 200 (or 204) |

Refused with `bad_request`: a `kind` outside the four; a missing or empty title on a meal,
drink or exercise; a tag outside the tag set; `minutes` outside 1 to 300; `running` true
together with minutes; a weight below 80 or above 500 lb, or no number at all (the message
for the weight is the mockup's: "Enter a weight between 80 and 500 lb."). Nothing is stored
by a refused request. An unknown id is `not_found`.

## The plan

`GET /api/plan` → `{"start_date": "2026-12-07", "week": 1, "day": 3, "days": 90, "retest": "early March", "aerobic_target": 100}`.

`PUT /api/plan` with `{"start_date": "<date>"}` sets the start date and answers the same way.
`week` and `day` follow `plan.md` for the date of `now`; both are 0 before the start date,
and `start_date`, `week` and `day` are null while no start date has been set.

## The week

`GET /api/week` →

    {"week_start": "2026-12-07", "today": "2026-12-09", "plan_week": 1,
     "rows": [
       {"key": "aerobic", "name": "Aerobic", "count": 40, "target": 100,
        "total": "40 of 100 min",
        "days": ["on", "none", "on", "none", "none", "plan", "plan"]},
       ... five more ...
     ]}

The six rows, their order, counts, targets, `total` texts and the seven day states are in
`plan.md`, "The six rows of the week". Everything is computed from the entries.

## Today

`GET /api/today` →

    {"date": "2026-12-09",
     "plan": { ...as GET /api/plan... },
     "reminder": { ...a reminder... } or null,
     "entries": [ ...the entries of that day, newest first... ],
     "summary": {"meals": 3, "drinks": 1, "moving_minutes": 22},
     "weight": {"pounds": 187.4, "change": -1.2, "series": [{"date": "2026-12-07", "pounds": 188.6}, ...]} or null}

- `reminder` is the reminder that is due at `now` (the rule is in `plan.md`), or null.
- `summary.moving_minutes` is the sum of the minutes of that day's exercise entries.
- `weight.pounds` is the latest weight on or before that day; `change` is that weight minus
  the first weight on or after the plan's start date, to one decimal; `series` holds the last
  weight of each day up to that day, oldest first. `weight` is null while there is no weight.

## Reminders

A reminder: `{"id": 3, "key": "walk", "own": false, "title": "After-dinner walk, 10 to 15 min", "time": "19:30", "days": [0, 1, 2, 3, 4, 5, 6], "enabled": true}`.
`days` are weekday numbers, Monday is 0. `key` is one of the six keys in `plan.md` for a plan
default and null for a reminder the user made (`own` true).

| Request | Answer |
|---|---|
| `GET /api/reminders` | 200 and `{"reminders": [...]}`: the six plan defaults in the order of `plan.md`, then the user's own, oldest first. The titles of the defaults follow the plan week of `now` |
| `PATCH /api/reminders/<id>` with `{"enabled": false}` | 200 and the reminder. The switch is kept in the database |
| `POST /api/reminders` with `{"title", "time", "days"}` | 201 and the new reminder (`own` true, `enabled` true). `days` defaults to every day. An empty title, a time that is not `HH:MM` or a day outside 0 to 6 is a `bad_request` |
| `DELETE /api/reminders/<id>` | 200 for a reminder the user made; `bad_request` for a plan default |
| `POST /api/reminders/<id>/skip` with `{"date": "<date>"}` | 200: the reminder is put away for that day ("Skip tonight") |
| `DELETE /api/reminders/<id>/skip?date=<date>` | 200: the skip is undone |

The six defaults exist from the first start. Reminders are shown in the app only: the server
has no push, subscription or notification endpoint, and the page asks for no such permission.

## Tell Claude, and a photo

`POST /api/propose` with `{"text": "<the user's words>"}`, or
`{"photo": "<base64 of a JPEG or PNG>", "photo_time": "<time the photo was taken>"}`, or both
(words that add a detail to a photo). Neither is a `bad_request`.

Claude is given the words or the photo, the plan, `now`, and the entries of the last 48 hours
with their ids. It answers with JSON of this shape, and nothing is stored:

    {"reading": "Lunch: a salmon sashimi set. I count 7 slices.",
     "proposals": [
       {"op": "create",
        "entry": {"kind": "drink", "at": "2026-12-09T15:10", "title": "Milk tea with boba, 16 oz",
                  "tags": ["added_sugar:high"],
                  "line": "First sweet drink this week. Sugary drinks are the first cut on your plan."},
        "why": "time from \"just had\", size from \"the 16 oz\"."},
       {"op": "update", "id": 12,
        "patch": {"title": "Brisk walk, 18 min", "minutes": 18,
                  "line": "Monday now counts 18 minutes toward this week."},
        "why": "matched to the only walk logged on Monday."}
     ]}

- `create` holds a whole new entry (no `id`, `source` or `ai`); `update` names an existing
  entry and the fields to change. `why` says where each came from. `reading` is one or two
  sentences on what Claude saw; it may be empty for words.
- A `create` may carry `"choice"`: a question the photo or the words left open, with Claude's
  guess already applied to the entry:
  `{"question": "How much rice was in the bowl?", "guess": 1, "options": [{"label": "A few bites", "patch": {...}}, {"label": "Half a bowl", "patch": {...}}, {"label": "A full bowl", "patch": {...}}]}`.
  Picking another option applies its `patch` to the entry, and counts as an edit. There are
  two to four options. An option whose patch would break a rule is left out; when fewer than
  two are left, or the guess is not one of them, the server answers `"choice": null`.

The server checks the answer again, proposal by proposal, with the rules a hand-made entry
must pass, and answers:

    {"reading": "...", "elapsed_ms": 3400, "dropped": 0,
     "proposals": [
       {"op": "create", "entry": {...}, "why": "...", "choice": {...} or null},
       {"op": "update", "id": 12, "patch": {...}, "before": {...the entry as stored...},
        "entry": {...the entry as it would become...}, "why": "..."}
     ]}

- A proposal that breaks a rule (an unknown tag, a weight out of range, an update of an entry
  that does not exist) is left out, and `dropped` counts those.
- A `create` without `at` gets the photo's time when there is a photo, else `now`.
- No proposals at all is not an error: the page shows "I found nothing to log in that", or
  for a photo "I can't tell what this photo shows".
- A photo is read once and discarded. It is never written to disk: not into the data folder,
  not into the repository, not into the database, and not as a thumbnail.

`POST /api/save` stores what the user kept on the review screen:

    {"source": "typed",
     "changes": [
       {"op": "create", "entry": {...}, "edited": false},
       {"op": "update", "id": 12, "patch": {...}, "edited": true}
     ]}

→ 200 and `{"saved": [ ...the entries as stored, in the same order... ]}`. Every change is
checked like a hand-made entry. All of them are stored or none is: one bad change is a
`bad_request` and nothing is saved. Each saved entry gets `ai` = `{"proposed": true, "edited": <edited>}`;
a created one gets the request's `source` (`typed` for words, `photo` for a photo).

## Ask

`POST /api/ask` with `{"question": "...", "history": [{"q": "...", "a": "..."}, ...]}` →
`{"answer": "...", "queries": 4, "elapsed_ms": 6200}`.

- `history` holds the earlier questions of the thread with their answers, oldest first; the
  server passes the last 6 to Claude with the new question, so follow-ups work. An empty
  question is a `bad_request`.
- Claude reads the log through one tool that runs one read-only SQL statement on an
  in-memory copy of the log. The tool never touches the database file and refuses anything
  that is not a read. `queries` is how many statements Claude ran.
- The copy has a table `entries` with one row for each entry and at least the columns `id`,
  `kind`, `at` and `title`. The rest of its layout is yours; describe it to Claude.
- Asking changes nothing: the database is the same before and after.

## Export

- `GET /api/export.json` → `{"entries": [ ...every entry, oldest first... ]}`.
- `GET /api/export.csv` → `text/csv`, one header line and one line for each entry, oldest
  first, with the columns
  `id,kind,at,title,tags,line,counts_as,minutes,running,pounds,source,ai_proposed,ai_edited`
  (tags joined with a space; an empty cell where a field does not apply).

## The page

`GET /` → the one HTML page of the app (`text/html`). It is installable on a phone: it links a
web app manifest (`<link rel="manifest">`) that names the app, an icon served by this server,
`"display": "standalone"` and a `start_url`. The page and the scripts it loads from
this server hold every screen of the mockup. Each screen is an element that carries
`data-screen`, each state of board 7 an element that carries `data-state`, with these values:

| `data-screen` | Mockup board |
|---|---|
| `today` | 1 Today |
| `tell` | 2 Tell Claude |
| `review` | 3 Review |
| `photo` | 4 and 5 From a photo |
| `ask` | 6 Ask about your log |
| `reminders` | 8 Reminders |

| `data-state` | Board 7 card |
|---|---|
| `first-run` | First run |
| `empty-day` | Empty day |
| `loading` | Loading, then slow |
| `nothing-to-log` | Error: nothing to log |
| `usage-limit` | Error: usage limit |
| `photo-unreadable` | Error: photo unreadable |
| `signed-out` | Error: Claude signed out |
| `offline` | Error: no connection |

The copy is the mockup's. The page has no microphone button and uses no speech or recording
API: talking is done with the phone keyboard's own dictation key.
