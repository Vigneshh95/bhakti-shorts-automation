# Bhakti Shorts

Makes and uploads Tamil devotional videos by itself, every day, with free tools. The goal is videos that are true to their sources, respectful and worth watching.

This repository is public. Pictures, voices, music and history are in the private `bhakti-shorts-assets`.

## Read first

- Epics films (Mahabharata, Ramayana): the `epics-series` skill, before any code. Its rules win over this file.
- Keys and sign-ins: `docs/SECRETS.md`
- Everything else: the matching part of `README.md`

## Where things are

- `shorts/` makes one Short. `autopilot/` plans, writes and uploads the daily Shorts. `stories/` makes the long story films and the epics.
- Settings are in the `.toml` files, not in code.

## Commands (Windows, from this folder)

- All tests: `.venv\Scripts\python.exe -m pytest tests`
- One test file: `.venv\Scripts\python.exe -m pytest tests/test_epics.py`
- Check the setup: `.venv\Scripts\python.exe -m shorts check` and `.venv\Scripts\python.exe -m autopilot check`
- Make a daily Short without uploading: `preview_short.bat`

## Rules that must never be broken

1. Never print or commit a key, token or sign-in file. `tests/test_no_secrets.py` checks the tracked files.
2. Never upload, publish, or change a public video without the owner's yes. Only the scheduled runs publish by themselves.
3. A change on `main` is live at the next scheduled run. Run the tests first, and ask before you push.
4. Never post twice in a day. The laptop and the cloud share one history through `autopilot/sync.py`; do not go around it.
5. Every script is checked and reviewed before it is used. Never loosen a check to get a video out.
6. Festival dates come from the list in `autopilot.toml`. Never guess one.
7. Free tools only. Ask before anything that costs money. Gemini, Kaggle and Cloudflare limits are shared by all series, so do not use them up on trials.
8. No disrespect to any god, saint, faith or community.

## How to work

- Show a short plan and wait for a yes before a new feature. Small fixes can go ahead.
- Add a test with each fix when code can check it. Show the real test output before saying something is done.
- Look at the pictures and video yourself before saying that they are good.
- Explain things in short, simple English.
