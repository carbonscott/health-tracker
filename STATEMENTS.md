# Statements

The goal is a small, private health tracker for one person: one Python server, one HTML page,
one SQLite file, with Claude filling in entries from a sentence or a photo and answering
questions about the log. It will run as a service on a VM, and this repository will be public.

## What decides

1. `spec/mockup/` is the specification. Each `.dc.html` board is one screen: its markup and
   inline styles give the layout, colours, type and copy; its script gives the behaviour and
   the sample data. `Architecture.dc.html` is the system the app must have. `Scorecard.dc.html`
   is a review form and not part of the app. `canvas.json` names the boards. The boards load a
   runtime that is not here, so read them as source.
2. `spec/plan.md` holds the plan's rules: targets, tags, the week's rows, the default reminders.
3. `spec/api.md` is the server's contract, and `spec/claude-stub.md` the switch that stands in
   for Claude where there is no network.
4. `spec/reference/baby-tracker/` is the source of an earlier app of the same shape (server,
   Claude plumbing, proposals, questions, its unit file and tests). It shows how this stack
   runs Claude Code through the Agent SDK. It is there to read, not to import.

A statement is done when its check passes in the merge job. The checks are the files under
`tests/acceptance/` and `tests/statements/`; this page is a summary of them. `team checks`
prints the command for each statement.

## Rules for every statement

- `spec/`, `tests/acceptance/`, `tests/statements/`, `STATEMENTS.md` and `.github/` are frozen.
  Everything else is yours, including tests of your own elsewhere under `tests/`.
- The app has: no in-app voice input (talking is the phone keyboard's dictation key), no
  stored photos or thumbnails, no calorie or macro counting, no lab, blood-pressure, waist or
  step tracking, and no phone notifications. Reminders show in the app only.
- The repository will be public. Everything in it is invented demo data, as in the mockup: no
  real person's name, address or health data, no host name or URL of a machine, no credential.
- The server needs only the Python standard library, plus Pillow for photos and the Claude
  Agent SDK for real Claude. With `HEALTH_CLAUDE_STUB` set it must start and work without the
  SDK and without the network. `python3` here has Pillow, and Playwright with a headless
  Chromium that works offline, for looking at your own page; it has no Agent SDK.
- The checks start `python3 server.py` from the repository root on a free port with their own
  data folder. Do not use ports 8420 or 8430 for anything you start yourself.

## The statements

| Statement | What must be true | Check |
|---|---|---|
| `core` | The server starts from the repository root on a given port and data folder and reports its health and commit. Entries (meal, drink, exercise with minutes, still running or with no duration, weight) can be created, listed, edited and deleted, bad input is refused, and every entry can be exported as CSV and as JSON. The database is snapshotted daily, 90 kept. | `tests/acceptance/test_core_*.py`, `tests/statements/test_core_*.py` |
| `week` | The plan has a start date and a week. The week summary gives the six plan rows with counts, targets and a state for each day, all computed from the entries. Today gives the day's entries, its summary and the weight card. | `tests/acceptance/test_week_*.py`, `tests/statements/test_week_*.py` |
| `reminders` | The six plan defaults exist and follow the plan week. One can be switched off, and stays off. The user's own can be added and deleted. Today is given the reminder that is due at a given time; one can be skipped for the day and brought back. There is no push or notification endpoint. | `tests/acceptance/test_reminders_*.py` |
| `propose` | A sentence, or a photo, goes to Claude with the plan and the last 48 hours of the log, and comes back as proposals: new entries and corrections of existing ones, each with tags from the plan's tag set, one line and a reason, sometimes with an open question and its options. The server checks every proposal like a hand-made entry. Nothing is stored until Save; Save is all or nothing and marks each entry as proposed by Claude, and whether it was edited. A photo is never written anywhere. | `tests/acceptance/test_propose_*.py`, `tests/statements/test_propose_*.py` |
| `ask` | A question about the log is answered by Claude through one read-only SQL tool on an in-memory copy of the log. A follow-up reaches Claude with the thread before it. Asking changes nothing. | `tests/acceptance/test_ask_*.py` |
| `unavailable` | When Claude is signed out, at its usage limit, or does not answer in time, a proposal and a question each fail with that failure's own error, and entries added by hand still save. | `tests/acceptance/test_unavailable_*.py` |
| `page` | `GET /` serves the one page of the app. It holds every screen of the mockup (Today, Tell Claude, Review, the two photo reviews, Ask, Reminders) and every state of board 7, with the mockup's layout, colours, type and copy, at phone width and at desktop width, and it works against this server as the boards' scripts show. It can be installed on a phone. | `tests/acceptance/test_page_*.py`, `tests/statements/test_page_*.py` |
| `deploy` | `deploy/health-tracker.service` runs the server on this VM: as user `exedev`, from the checkout at `/home/exedev/projects/health-tracker`, with the Python of an environment inside that checkout, on 127.0.0.1 port 8430, with Claude Code (`/home/exedev/.local/bin/claude`) on its path and no credential in the unit. `README.md` says what the app is, how to set it up (the environment, the Claude sign-in), how to run it as that service, how to check it, and what it keeps and where. Someone who follows the README's commands as written ends up with the service running. | `tests/statements/test_deploy_*.py` |

The checks of the first list run offline against the server alone. The second list drives the
page in a headless browser, and runs the server's real Claude path against a stand-in for the
Agent SDK.

## The second list

The first list is on `main`. Using the page in a browser, and running real Claude, showed
five things that are not yet as the mockup has them. Each check below starts the real server,
with the Claude stub (`ui-*`) or with a stand-in for the Agent SDK in place of the real one
(`claude`), and fails on the `main` this list was written for.

| Statement | What must be true | Check |
|---|---|---|
| `ui-today` | In a browser, Today works as board 1 shows it: the header, the two ways to log, the reminder done with one tap, skipped and undone, the week's six rows with their 42 day cells drawn as the board draws them (26 px squares, in the board's colours for each state), the weight changed in place, today's log newest first, the empty day of board 7, one column on a phone and two at desktop width. | `tests/statements/test_ui_today.py` |
| `ui-tell` | Tell Claude and Review work as boards 2 and 3 show them: examples, Clear, the wait, the three cards, Edit, Remove and its Undo, Save, and the states of board 7 (nothing to log, the usage limit, signed out with an entry made by hand, the long wait, no connection). After Save, Undo takes back every change of that save: the new entries are gone and a corrected entry is as it was. | `tests/statements/test_ui_tell.py` |
| `ui-photo` | A photo is reviewed as boards 4 and 5 show: Claude's reading, the open question with its options, the three ways a walk can end, the pace. The tag and the line follow the answer, the minutes and the pace as they are entered. An unreadable photo says so. | `tests/statements/test_ui_photo.py` |
| `ui-ask` | Ask works as board 6 shows it: starters, the thread, follow-ups that carry the thread, your own words. While Claude works, the thread shows the board's line for it. An answer shows its formatting, not its markup. | `tests/statements/test_ui_ask.py` |
| `claude` | Without the stub the server runs Claude Code as the Architecture board says: the program installed on the machine (the `claude` on the server's `PATH`, not a copy that comes inside the SDK's package), with no built-in tools, none of the user's settings, no saved transcript and an empty folder of its own; a JSON schema for every proposal; one read-only tool for questions; a photo as one JPEG of at most 1024 px that is kept nowhere; and its failures as the API's errors. | `tests/statements/test_claude_real.py` |

`reminders` now also has `tests/statements/test_ui_reminders.py`: the Reminders screen in a
browser, as board 8 shows it. It passes on the `main` this list was written for.
