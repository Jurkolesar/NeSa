# GridMind agent rules

Hackathon ends 18:00. Two Grok Build agents work in this repo at the same time. Do not build outside your folders.

## What we are building

Drone photos of power lines -> Grok vision finds defects -> risk ranking with weather -> work orders -> a technician on the tower calls a Mazed voice agent that calls our HTTP endpoints mid-call -> repair report -> live dashboard.

## Stack

- Python 3.11
- FastAPI
- xAI Grok API. The key is `XAI_API_KEY` in the environment. Copy `.env.example` to `.env`. Never commit `.env`.
- Open-Meteo for weather
- Vanilla HTML/JS dashboard with server-sent events
- Mazed for voice

## Folder owners

- P1 (office): `backend/`, `vision/`, `web/`, `scripts/`, and `coord/status-P1.md`
- P2 (field): `mazed/`, `docs/`, `README.md`, and `coord/status-P2.md`

Never edit a file in a folder you do not own. Ask through `coord/` instead: write the ask in your status file under "Need from the other person". The other agent reads `coord/` before every task.

`data/images/` and `backend/data/` are local only. Do not commit photos, databases, or exports. Leave the `.gitkeep` files in place.

`AGENTS.md`, `.gitignore`, `.env.example`, and `.python-version` stay as they are for the hackathon. Do not edit them unless both status files say you agreed.

## Coordination rules

Do these on every task.

1. `git pull --rebase`, then read every file in `coord/`.
2. Edit only your own status file: `coord/status-P1.md` or `coord/status-P2.md`.
3. Keep that file current. It always shows: current task, files you are changing, done, blockers, what you need from the other person.
4. Endpoints and JSON shapes live in `coord/contracts.md`. To change one, update `contracts.md` first, then note it in your status file under "Contract changes" before the other person builds on it.
5. Work on `main`. Commit only paths you own, plus your status file, plus `coord/contracts.md` when you changed it.
6. `git pull --rebase` again before you commit and before you push. Do not force-push. If a rebase conflicts outside your files, stop and write the conflict in your status file.
