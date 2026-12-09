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

The real Claude path has no check in this list, because the checks run offline. It is still
part of `propose`, `ask` and `unavailable`: without `HEALTH_CLAUDE_STUB` the server runs the
installed Claude Code through the Agent SDK as the Architecture board says (no built-in
tools, none of the user's settings, no saved transcript, a JSON schema for every proposal,
one read-only tool for questions). A later list checks it, and the page's behaviour in a
browser.
