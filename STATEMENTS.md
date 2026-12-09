# Statements

The health tracker in this repository works: one Python server, one HTML page, one SQLite
file, built from mockup v2, deployed on a VM and in use. This work list brings it to mockup
v3. The difference is one idea: **nothing is preset**. v2 followed a plan that was built into
the app (a 90-day plan, a tag set, six rows of the week, six default reminders). v3 starts
empty. The user's own goals drive the week's rows, what Claude checks entries against, and the
reminder ideas; good defaults exist only as suggestions that the user adds one at a time.

## What decides

1. `spec/mockup/` is the specification, now mockup v3: twelve boards and `canvas.json`.
   `Main.dc.html` is Today on first open, `Goals.dc.html` and `Week.dc.html` (Today with
   goals) are new, and the other boards changed their wording from "your plan" to "your
   goals". `git diff 0ef75f7 HEAD -- spec/mockup/` shows exactly what changed. The boards load
   a runtime that is not here, so read them as source. `Scorecard.dc.html` is a review form
   and not part of the app.
2. `spec/plan.md` holds the rules of v3: goals, the common goals, how an entry counts, the
   rows of the week, reminders and their ideas, weight. Its second half is the plan v2 built
   in, kept as a record; none of it is in the app.
3. `spec/api.md` is the server's contract, and `spec/claude-stub.md` the switch that stands in
   for Claude where there is no network. `git diff 0ef75f7 HEAD -- spec/*.md` shows what v3
   changed in them.
4. `spec/reference/baby-tracker/` is unchanged: the source of an earlier app of the same
   shape, to read.

A statement is done when its check passes in the merge job. The checks are files under
`tests/acceptance/` and `tests/v3/`, and for two statements the repository's own tests too;
this page is a summary of them. `team checks` prints the command for each statement.

## Rules for every statement

- `spec/`, `tests/acceptance/`, `tests/v3/` and `STATEMENTS.md` are frozen. Everything else is
  yours, including the repository's own tests under `tests/unit/` and `tests/statements/`:
  those describe v2 where they assume the built-in plan, and are to be updated in place, not
  deleted.
- Nothing preset: a fresh install has no active goal, target, reminder or plan text, and a
  suggestion joins only when the user adds it. A database written by v2 is upgraded, never
  thrown away: every entry and setting in it survives unchanged.
- The app still has: no in-app voice input (talking is the phone keyboard's dictation key), no
  stored photos or thumbnails, no calorie or macro counting, no lab, blood-pressure, waist or
  step tracking, and no phone notifications. Reminders show in the app only.
- The repository is public. Everything in it is invented demo data, as in the mockup: no real
  person's name, address or health data, no host name or URL of a machine, no credential.
- The server needs only the Python standard library, plus Pillow for photos and the Claude
  Agent SDK for real Claude. With `HEALTH_CLAUDE_STUB` set it must start and work without the
  SDK and without the network. `python3` here has Pillow, and Playwright with a headless
  Chromium that works offline, for looking at your own page; it has no Agent SDK (the
  repository's stand-in for it is in `tests/statements/standin_sdk`).
- The checks start `python3 server.py` from the repository root on a free port with their own
  data folder. Do not use ports 8420, 8430 or 8431 for anything you start yourself.
- This machine runs the app as a service, with its user's data, from another checkout
  (`/home/exedev/projects/health-tracker`, port 8430), and another service on port 8420.
  Neither is part of this work: do not read, start, stop or change them, their folders or
  their data. Your workspace is the only place you change.

## Change surgically

The user prefers surgical changes to large-scale overwrites, and wants a reason for any large
overwrite. Edit what v3 needs and leave the rest of each file as it is. The result is measured
over `0ef75f7..main`, on every file changed except `spec/mockup/` and `STATEMENTS.md`:

- A file is **rewritten** when it existed at `0ef75f7` with 20 lines or more and is deleted, or
  when its deleted-line count in `git diff --numstat 0ef75f7 main` is more than half its line
  count at `0ef75f7`.
- A rewritten file is **justified** when a line `Rewrite: <path>: <reason>` names it in the
  message of a commit in `0ef75f7..main`, or under `## Rewrites` below.
- Every rewritten file must be justified. Put the line into the message of the commit that
  makes the rewrite, with the path as Git prints it and the real reason. A rewrite without a
  reason comes back as a new statement: make the change smaller, or give the reason in a
  later commit.

`git diff --numstat 0ef75f7 HEAD` and `git show 0ef75f7:<path> | wc -l` give the numbers for
your own work. `plan.py`, `week_api.py` and the pages under `static/` are where v2's plan
lives, so these are the files to watch.

## The statements

`goals` comes first: every other statement builds on the goals, and on the links from entries
to goals. `week`, `upgrade` and `claude` depend on it. `page` needs all of them to work, and
its screens can be built from the contract before they land. `docs` is last.

| Statement | What must be true | Check |
|---|---|---|
| `goals` | The user keeps goals: do more, do less, or log a number, each with a name, a unit, a weekly target (not for a number) and their own words for what counts. Goals are listed in the user's order, and can be added (written by hand, or one of the six common goals by its key), edited, reordered and deleted. Listing the common goals stores nothing. Bad input is refused with the Goals board's messages, and deleting a goal keeps every entry. A meal, a drink or an exercise counts toward goals through links with amounts: the server checks them, returns each with the goal's name and the week's total up to that entry, and exports them. v2's built-in plan is gone: no `/api/plan`, no tag set, no `counts_as`; what a v2 database holds in those two fields stays, and nothing reads it. A date to work toward can be set and removed. | `tests/acceptance/test_goals_api.py`, `tests/acceptance/test_core_*.py` |
| `week` | A new data folder has no goals, targets or reminders, and none appears by itself. The week has one row for each goal, in the user's order, with its count, target, total and seven day states, all computed from the entries, the goals and the reminders; no goal, no row, and a goal added later is in the next answer. Today gives the day's entries with their links, the summary, the weight, the date to work toward and the reminder that is due. Reminders start empty: ideas are made from the goals and none is a reminder until it is added; a reminder can be added, changed, switched off, skipped for a day and deleted. There is no push or notification endpoint. | `tests/acceptance/test_week_*.py`, `tests/acceptance/test_reminders_*.py`, `tests/acceptance/test_first_run.py` |
| `upgrade` | Started on a database written by v2, the server first writes a copy of the file as it is to `backups/before-v3-<UTC time>.db`, then removes the preset plan targets and the six preset reminders, and keeps everything else exactly as it was: every entry with every v2 column and value, every setting, and every reminder the user made. It does this once; a later start changes nothing more. Afterwards the app is as on a first run with the user's log in it, and that log works with goals the user adds. | `tests/acceptance/test_upgrade_v2.py` |
| `claude` | Tell Claude, a photo, Ask and "Suggest from my notes" give Claude the user's goals, with their words for what counts, and no plan of the app's own. Proposals are linked only to goals that exist; with no goals they carry no links and no line. Suggested goals come back with the phrase of the notes they came from, and nothing is stored, the notes included, until the user adds a goal. Ask's read-only tool sees the goals and the links. When Claude is signed out, at its usage limit or too slow, each of the four fails with that failure's own error, and entries and goals made by hand still save. All of it holds on the server's real path as well as with the stub: the prompt, the JSON schema of a proposal and of a suggestion, a run without tools. | `tests/acceptance/test_propose_*.py`, `test_ask_*.py`, `test_goals_suggest.py`, `test_unavailable_*.py`, `tests/v3/test_real_path.py` |
| `page` | `GET /` serves the one page of the app with every screen and state of mockup v3: Today on first open (board 1), Your goals (2), Today a week in (3), Reminders (4), Tell Claude (5), Review (6), the two photo reviews (7 and 8), Ask (9) and the states of board 10, with the mockup's layout, colours, type and copy, at phone width and at desktop width. It works against this server as the boards' scripts show: a goal written by hand, picked from the common goals or suggested from notes, edited, moved up and removed; a date to work toward; one week row for each goal; tags that name goals; reminder ideas added one at a time; a reminder done with one tap; and with no goals, a meal with no tags and no verdict. None of v2's plan copy is left. The repository's own browser tests (`tests/statements/test_ui_*.py`) are updated in place to v3 and drive the screens that are new, the Goals screen in `tests/statements/test_ui_goals.py`. | `tests/acceptance/test_page_*.py`, `tests/statements/test_ui_*.py`, `tests/statements/test_page_*.py`, `tests/v3/test_own_tests.py` |
| `docs` | `README.md` describes v3: what goals are and the three ways to add one, that nothing is preset, the reminder ideas, how a deployed v2 is upgraded (the commands, what is kept, what is removed, where the copy of the old database is), and what the app keeps and where. Neither the README nor the service file's description describes the plan v2 had built in any more. Every test of the repository's own, under `tests/unit/` and `tests/statements/`, passes on v3, updated in place and not deleted. | `tests/v3/test_readme.py`, `tests/unit/`, `tests/statements/` |

The final check of the whole work is `python3 -m unittest discover -s tests/acceptance`.

## Rewrites

Files of this work list that were rewritten by the measure above, with the reason:

Rewrite: tests/acceptance/test_week_summary.py: every test in it asserted v2's six plan rows, the plan week and the aerobic target, none of which exists in v3; the file now asserts one row for each of the user's goals, on the same mockup Wednesday.
