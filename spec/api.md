# The server's contract

This is what the acceptance suite in `tests/acceptance/` checks, from outside, over HTTP. The
mockup says what the app is; this page fixes the names the checks need. Where this page is
silent, the mockup and `plan.md` decide, and after them you do. Where a board's sample data
and a rule of `plan.md` differ, the rule decides: the boards show the look and the copy.

This is the contract of v3. Nothing is preset: a new data folder holds no goal, no target, no
reminder and no plan text, and whatever the app counts, links or reminds of comes from goals
the user added. The suggestions (the common goals, the reminder ideas) live in the code, not
in the database: in a new data folder no table that holds goals, targets, plans or reminders
has a row. What v2 had and v3 does not is named in the place where it used to be.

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
| `not_found` | 404 | no such entry, goal, reminder or path |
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
| `tags` | list of strings | meal, drink | v2 only: see "What v2 stored" below |
| `counts_as` | string | exercise | v2 only, like `tags` |
| `goals` | list of links | meal, drink, exercise | what the entry counts toward: `[{"id": <goal id>, "amount": <number>}]`, at most one link for each goal; empty when left out |
| `minutes` | integer or null | exercise | 1 to 300, or null |
| `running` | boolean | exercise | true while a timer runs; then `minutes` must be null |
| `pounds` | number | weight | 80 to 500, kept to one decimal |
| `source` | string | all | `typed` (the default), `photo` or `tap`: how the entry was started |
| `ai` | object or null | all | null for an entry made by hand; `{"proposed": true, "edited": <bool>}` for one saved from a proposal. Set only by `POST /api/save` |

An exercise entry therefore has one of three shapes: with minutes; still running
(`running` true, `minutes` null); or no duration (`running` false, `minutes` null). Fields of
another kind may be null or left out in what the server returns.

**Goal links.** A link names a goal of kind `more` or `less` by its `id`, and says how much of
the goal's unit this entry adds: `amount`, a number from 0 to 10000, kept to one decimal
(22 minutes, 1 serving, 1 drink; 0 for a walk that is still being timed, which marks its day
and adds nothing yet). `amount` is 1 when left out. `PATCH` with `goals`
replaces the whole list. In an entry it returns, the server gives each link as

    {"id": 3, "amount": 22, "name": "Brisk walking", "kind": "more", "target": 150, "unit": "min", "week_total": 40}

`name`, `kind`, `target` and `unit` are the goal's. `week_total` is the goal's count for the
Monday-to-Sunday week of the entry, up to and including this entry: the amounts of the links
to that goal of the entries of that week with an earlier `at` (or the same `at` and a smaller
id), plus this one. Of a link in a request only `id` and `amount` are read. When a goal is
deleted, or becomes a `number`, its links are gone; the entries stay. The server returns
`goals` as a list on every meal, drink and exercise (empty when there is no link), in the
user's order of the goals; on a weight it is empty, null or left out.

**What v2 stored.** `tags` and `counts_as` belonged to v2's built-in plan. v3 neither reads nor
writes them: both are ignored in a request, a new entry has none (`tags` empty or left out,
`counts_as` null, `"none"` or left out), and no row, total, link, reminder or prompt uses
them. What a v2 database holds in them stays as it is, and still comes back in the entry and
in the exports, so nothing the user logged is lost.

| Request | Answer |
|---|---|
| `POST /api/entries` with the fields | 201 and the entry |
| `GET /api/entries` | 200 and `{"entries": [...]}`, newest `at` first. `?from=<date>&to=<date>` limits it to those days, both included |
| `GET /api/entries/<id>` | 200 and the entry |
| `PATCH /api/entries/<id>` with some of the fields | 200 and the entry as it now is; the whole entry must still pass the rules |
| `DELETE /api/entries/<id>` | 200 (or 204) |

Refused with `bad_request`: a `kind` outside the four; a missing or empty title on a meal,
drink or exercise; `goals` that is not a list of links, a link to a goal that does not exist
or is of kind `number`, two links to one goal, an `amount` that is not a number from 0 to 10000, any link on a weight;
`minutes` outside 1 to 300; `running` true together with minutes; a weight below 80 or above 500 lb, or no number at all (the message
for the weight is the mockup's: "Enter a weight between 80 and 500 lb."). Nothing is stored
by a refused request. An unknown id is `not_found`.

## Goals

v2 had a built-in plan here (`GET /api/plan` and `PUT /api/plan`: a start date, 90 days, plan
weeks, a retest, an aerobic target). v3 has none of it. Both requests are `not_found`, and
`plan.md` says what became of each rule. In its place the user keeps goals.

A goal: `{"id": 3, "name": "Brisk walking", "kind": "more", "target": 150, "unit": "min", "direction": null, "counts": "Brisk walks, cycling, swimming. Not easy strolls.", "rule": "At least 150 min a week", "since": "2026-12-07"}`.

| Field | Type | Rule |
|---|---|---|
| `id` | integer | set by the server |
| `name` | string | 1 to 60 characters after trimming; no two goals share a name (case ignored) |
| `kind` | string | `more` (do more of it), `less` (do less of it) or `number` (a number you log) |
| `target` | integer or null | `more` and `less`: the weekly target, a whole number from 0 to 10000. `number`: null, whatever was sent |
| `unit` | string | 1 to 20 characters after trimming: `min`, `servings`, `lb` |
| `direction` | string or null | `number`: the way the number should go, `down` (the default), `up` or `either`. `more` and `less`: null, whatever was sent |
| `counts` | string | the user's words for what counts, at most 500 characters; empty when left out |
| `rule` | string | set by the server: the goal in one line, as the Goals board writes it (`plan.md`, "Goals") |
| `since` | date | set by the server: the date of `now` when the goal was added |

| Request | Answer |
|---|---|
| `GET /api/goals` | 200 and `{"goals": [...]}`, in the user's order. A new data folder has none |
| `POST /api/goals` with the fields | 201 and the goal, placed last |
| `POST /api/goals` with `{"common": "<key>"}` | 201 and that common goal, with exactly its fields (below) |
| `PATCH /api/goals/<id>` with some of the fields | 200 and the goal as it now is; the whole goal must still pass the rules |
| `PUT /api/goals/order` with `{"order": [<id>, ...]}` | 200 and `{"goals": [...]}` in the new order |
| `DELETE /api/goals/<id>` | 200 (or 204). Every entry stays. The links to this goal are gone, and a reminder made for it stays as one the user wrote (`goal_id` null, `tap` null) |

Refused with `bad_request`, and nothing is stored or changed: a missing or empty `name`, or a
name another goal has; a `kind` outside the three; on a `more` or `less` goal a `target` that
is missing or is not a whole number from 0 to 10000 (`-1`, `10001`, `2.5`, `"many"`); a
missing or empty `unit`; on a `number` goal a `direction` outside the three; an `order` that does not hold every
goal's id exactly once; a `common` key that does not exist, or whose goal is already there. An
unknown id is `not_found`. The messages are the Goals board's: "Give the goal a name.",
"Enter a whole number from 0 to 10000.", "Enter a unit, such as min or servings." (for a
`number` goal: "Enter a unit, such as lb.").

**Common goals** are suggestions the app carries, six of them (`plan.md`, "Common goals").
`GET /api/goals/common` →
`{"common": [{"key": "brisk", "name": "Brisk walking", "kind": "more", "target": 150, "unit": "min", "direction": null, "counts": "...", "rule": "At least 150 min a week", "added": false}, ...]}`,
in the order of `plan.md`. Listing them stores nothing. `added` is true while a goal of that
name exists (case ignored, here and for a suggestion). A common goal becomes a goal only
through `POST /api/goals` with its key.

**Suggest from my notes.** `POST /api/goals/suggest` with `{"notes": "<the user's words>"}`
asks Claude for goals that fit the notes. Claude is given the notes, the goals that already
exist and the rules of a goal, and answers with JSON of this shape:

    {"goals": [
      {"name": "Sugary drinks", "kind": "less", "target": 0, "unit": "drinks",
       "counts": "Soda, juice, milk tea, sweetened coffee.",
       "from": "Cut the sweet drinks"}
    ]}

`from` is the phrase of the notes that the goal came from. The server checks each one like a
hand-made goal and answers:

    {"suggestions": [
       {"name": "Sugary drinks", "kind": "less", "target": 0, "unit": "drinks", "direction": null,
        "counts": "Soda, juice, milk tea, sweetened coffee.", "rule": "None: 0 drinks a week",
        "from": "Cut the sweet drinks", "added": false}],
     "dropped": 0, "elapsed_ms": 2100}

- A suggestion that breaks a rule of a goal, or has no `from`, is left out, and `dropped`
  counts those. One whose name a goal already has is kept, with `added` true.
- Nothing is stored: no goal, and not the notes. The notes are read once and kept nowhere:
  not in the database, not in the data folder, not in a log. A goal exists only once the user
  adds it, with `POST /api/goals` and the suggestion's fields.
- Empty notes are a `bad_request`. No suggestion at all is not an error: the page shows
  "I found no goal in that." A Claude failure answers with its own error, as everywhere.

**A date to work toward** is optional. `GET /api/target-date` → `{"target_date": null}`, or
`{"target_date": {"label": "Blood test", "date": "2027-03-09", "days_away": 90}}`, where
`days_away` is that date minus the date of `now`, in days (negative once it has passed).
`PUT /api/target-date` with `{"label", "date"}` sets it and answers the same way: a `label` of
1 to 60 characters and a real date, otherwise `bad_request` ("Enter what it is and pick a
date."). `DELETE /api/target-date` removes it and answers `{"target_date": null}`.

## The week

`GET /api/week` →

    {"week_start": "2026-12-07", "today": "2026-12-09",
     "rows": [
       {"goal_id": 3, "name": "Brisk walking", "kind": "more", "unit": "min", "target": 150,
        "count": 40, "total": "40 of 150 min",
        "days": ["on", "none", "on", "none", "none", "plan", "plan"]},
       ... one for each goal ...
     ]}

One row for each goal, in the user's order, and no row while there is no goal. A goal that is
added, changed, moved or deleted is in the next answer. `count`, `total` and the seven day
states are in `plan.md`, "The rows of the week". Everything is computed from the entries, the
goals and the reminders; there is no plan week.

## Today

`GET /api/today` →

    {"date": "2026-12-09",
     "target_date": {"label": "Blood test", "date": "2027-03-09", "days_away": 90} or null,
     "reminder": { ...a reminder... } or null,
     "entries": [ ...the entries of that day, newest first... ],
     "summary": {"meals": 3, "drinks": 1, "moving_minutes": 22},
     "weight": {"pounds": 187.4, "change": -1.2, "first_date": "2026-12-07",
                "series": [{"date": "2026-12-07", "pounds": 188.6}, ...]} or null}

- There is no `plan`. `target_date` is the date to work toward, or null.
- `reminder` is the reminder that is due at `now` (the rule is in `plan.md`), or null.
- `summary.moving_minutes` is the sum of the minutes of that day's exercise entries.
- `weight.pounds` is the latest weight on or before that day; `change` is that weight minus
  the first weight in the log, to one decimal, and `first_date` is the day of that first
  weight; `series` holds the last
  weight of each day up to that day, oldest first. `weight` is null while there is no weight.
- `weight` comes from the weight entries alone, with or without goals. The page shows it as
  the weight card of a `number` goal (`plan.md`, "Weight").
- On a new data folder this is Today on first open: `target_date` null, `reminder` null, no
  entries, `weight` null.

## Reminders

A reminder: `{"id": 3, "title": "Dinner walk", "time": "19:30", "days": [0, 1, 2, 3, 4, 5, 6], "enabled": true, "goal_id": 5, "tap": "Walk after dinner"}`.
`days` are weekday numbers, Monday is 0. `goal_id` is the goal the reminder was made for, and
null for one the user wrote. `tap` is the title of the entry that Done logs with one tap, or
null (`plan.md`, "Reminders"). v2's six plan defaults are gone, and their `key` with them: a
reminder may still carry `"key": null` and `"own": true`, and nothing reads them.

| Request | Answer |
|---|---|
| `GET /api/reminders` | 200 and `{"reminders": [...]}`: the user's reminders, oldest first. A new data folder has none |
| `GET /api/reminders/ideas` | 200 and `{"ideas": [...]}`: reminders the user could add, made from the goals (below). No goals, no ideas |
| `POST /api/reminders` with `{"title", "time", "days"}` | 201 and the new reminder (`enabled` true, `goal_id` null, `tap` null). `days` defaults to every day. An empty title, a time that is not `HH:MM` or a day outside 0 to 6 is a `bad_request` |
| `POST /api/reminders` with `{"goal_id": <id>}` | 201 and a reminder for that goal, with its idea's title, time, days and `tap`. The request may give its own `title`, `time` or `days` instead. `bad_request` for a goal that does not exist, and for a goal without an idea when the title or the time is missing |
| `PATCH /api/reminders/<id>` with some of `title`, `time`, `days`, `enabled` | 200 and the reminder; each field is checked as on `POST`. The change is kept in the database |
| `DELETE /api/reminders/<id>` | 200 (or 204) |
| `POST /api/reminders/<id>/skip` with `{"date": "<date>"}` | 200: the reminder is put away for that day ("Skip tonight") |
| `DELETE /api/reminders/<id>/skip?date=<date>` | 200: the skip is undone |

An idea: `{"goal_id": 5, "goal": "Dinner walk", "title": "Dinner walk", "time": "19:30", "days": [0, 1, 2, 3, 4, 5, 6], "tap": "Walk after dinner", "added": false}`.
There is one for each `more` and each `number` goal, in the goals' order, and none for a
`less` goal; `plan.md`, "Reminders", says what each holds. Listing ideas stores nothing, and
an idea is no reminder until the user adds it. `added` is true while a reminder with that
`goal_id` exists.

No reminder exists until the user adds one. Reminders are shown in the app only: the server
has no push, subscription or notification endpoint, and the page asks for no such permission.

## Tell Claude, and a photo

`POST /api/propose` with `{"text": "<the user's words>"}`, or
`{"photo": "<base64 of a JPEG or PNG>", "photo_time": "<time the photo was taken>"}`, or both
(words that add a detail to a photo). Neither is a `bad_request`.

Claude is given the words or the photo, the user's goals (each with its id, name, kind,
target, unit and words for what counts), `now`, and the entries of the last 48 hours with
their ids and links. It is given no plan of the app's own: no target, tag set, schedule, diet
rule or health condition that the user did not write. (The suite checks this with words of
v2's plan, which must not occur in the prompt text of any call: `triglyceride`, `90-day`,
`retest`, `added_sugar`, `refined_carbs`, `fatty_fish`, `dinner_walk`, `counts_as`.) It
answers with JSON of this shape, and nothing is stored:

    {"reading": "Lunch: a salmon sashimi set. I count 7 slices.",
     "proposals": [
       {"op": "create",
        "entry": {"kind": "drink", "at": "2026-12-09T15:10", "title": "Milk tea with boba, 16 oz",
                  "goals": [{"id": 5, "amount": 1}],
                  "line": "Your first sugary drink this week. Your goal for these is none."},
        "why": "time from \"just had\", size from \"the 16 oz\"."},
       {"op": "update", "id": 12,
        "patch": {"title": "Brisk walk, 18 min", "minutes": 18, "goals": [{"id": 3, "amount": 18}],
                  "line": "Monday now counts 18 minutes toward Brisk walking."},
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

- A proposal that breaks a rule (a kind outside the four, a weight out of range, an update of
  an entry that does not exist) is left out, and `dropped` counts those.
- Links are checked against the goals: a link to a goal that does not exist or is of kind
  `number`, a second link to one goal, a link with a bad amount, or any link on a weight is
  taken off, and the proposal stays. The same holds for the links in an option's patch.
- While there are no goals, every proposal comes back with no links and no verdict, whatever
  Claude answered: the `line` of a new entry is empty, and a patch carries no `line`. Claude
  describes what was logged and judges nothing. A `line` from Claude exists only against the
  user's goals ("None of your goals covers this meal, so nothing is counted." when none
  fits). Lines already in the log, and the line of an entry made by hand, are left alone.
- The entries in the answer carry their links as under "Entries", with `week_total` as it
  would be once this one proposal is saved. A `patch` may carry its links either way.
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
checked like a hand-made entry, its links too. All of them are stored or none is: one bad
change is a `bad_request` (an update of an entry that does not exist may be `not_found`) and
nothing is saved. The page's Undo after Save uses v2's `POST /api/entries/restore`, which this
page does not describe; in v3 it puts an entry's links back as well. Each saved entry gets `ai` = `{"proposed": true, "edited": <edited>}`;
a created one gets the request's `source` (`typed` for words, `photo` for a photo).

## Ask

`POST /api/ask` with `{"question": "...", "history": [{"q": "...", "a": "..."}, ...]}` →
`{"answer": "...", "queries": 4, "elapsed_ms": 6200}`.

- `history` holds the earlier questions of the thread with their answers, oldest first; the
  server passes the last 6 to Claude with the new question, so follow-ups work. An empty
  question is a `bad_request`.
- Claude is given the user's goals with every question (id, name, kind, target, unit, words
  for what counts), and no plan of the app's own, as for a proposal.
- Claude reads the log through one tool that runs one read-only SQL statement on an
  in-memory copy of the log. The tool never touches the database file and refuses anything
  that is not a read. `queries` is how many statements Claude ran.
- The copy has a table `entries` with one row for each entry and at least the columns `id`,
  `kind`, `at` and `title`; a table `goals` with at least `id`, `name`, `kind`, `target` (an
  integer, null for a number), `unit` and `counts`; and a table `entry_goals` with `entry_id`,
  `goal_id` and `amount`, one
  row for each link. The rest of its layout is yours; describe it to Claude. v2's `tags` and
  `counts_as` are not in it.
- Asking changes nothing: the database is the same before and after.

## Export

- `GET /api/export.json` → `{"entries": [ ...every entry, oldest first... ]}`.
- `GET /api/export.csv` → `text/csv`, one header line and one line for each entry, oldest
  first, with the columns
  `id,kind,at,title,tags,line,counts_as,minutes,running,pounds,source,ai_proposed,ai_edited,goals`
  (tags joined with a space; an empty cell where a field does not apply; `goals` holds each
  link as `<goal name>=<amount>`, joined with `; `, such as `Brisk walking=22; Fish=1`, with
  the amount written whole when it is whole and otherwise with one decimal, `2.5`).
- Both exports hold every entry, those of a v2 database with their `tags` and `counts_as` as
  stored.

## The page

`GET /` → the one HTML page of the app (`text/html`). It is installable on a phone: it links a
web app manifest (`<link rel="manifest">`) that names the app, an icon served by this server,
`"display": "standalone"` and a `start_url`. The page and the scripts it loads from
this server hold every screen of the mockup. Each screen is an element that carries
`data-screen`, each state an element that carries `data-state`, with these values:

| `data-screen` | Mockup board |
|---|---|
| `today` | 1 Today, first open, and 3 Today, a week in |
| `goals` | 2 Your goals |
| `reminders` | 4 Reminders |
| `tell` | 5 Tell Claude |
| `review` | 6 Review |
| `photo` | 7 and 8 From a photo |
| `ask` | 9 Ask about your log |

| `data-state` | Where it is in the mockup |
|---|---|
| `first-open` | board 1: Today with nothing logged, no goals and no reminders |
| `no-goals` | board 10, "No goals yet": a meal with nothing to check it against |
| `empty-day` | Empty day |
| `loading` | Loading, then slow |
| `nothing-to-log` | Error: nothing to log |
| `usage-limit` | Error: usage limit |
| `photo-unreadable` | Error: photo unreadable |
| `signed-out` | Error: Claude signed out |
| `offline` | Error: no connection |

`no-goals` and the seven after it are the cards of board 10. v2's `first-run` card, a
questionnaire, is gone: v3 asks nothing at a first run. None of v2's plan is left in the page
or its scripts: not its copy ("This week against the plan", "From your plan", "What do you
drink on a typical day?", "Off plan", "on your plan", "Fasting retest"), and not its data
(`/api/plan`, `counts_as`).

The copy is the mockup's. The page has no microphone button and uses no speech or recording
API: talking is done with the phone keyboard's own dictation key.

## A database from v2

A data folder may hold the `health.db` of v2. The server upgrades it when it starts, once:

1. Before it changes anything, it writes a copy of the database as it is to
   `backups/before-v3-<UTC time, YYYYMMDDTHHMMSSZ>.db`: every table and every row of the v2
   file. The rule of 90 daily snapshots never removes this file, and a later start writes no
   second one. If the copy cannot be written, nothing is changed and the server does not
   start.
2. It removes what v2 preset and the user never chose: every row of `plan_targets` (the table
   may go with them), and the six reminders that carry a plan key (`walk`, `aerobic`,
   `strength`, `long`, `fish`, `weigh`), with their skips.
3. It keeps everything else exactly as it was: every row of `entries`, with every v2 column
   and every value (columns and tables may be added beside them); every row of `settings`
   (the upgrade adds no row of its own, so a mark that it ran belongs elsewhere, such as
   `PRAGMA user_version`; v2's `start_date` stays, and nothing reads it); and every reminder
   the user made, with its id, title, time, days, switch and skips.

After the upgrade the app is as on a first run with the user's log in it: no goals, no date to
work toward, and no reminders but the user's own. A new data folder gets no such copy.
