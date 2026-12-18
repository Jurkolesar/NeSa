# Elostirion agent rules

Hackathon ends 18:00. Two Grok Build agents work in this repo at the same time.

## Project

Drone photos of power lines -> Grok vision finds defects -> risk ranking with weather -> work orders -> a technician on the tower calls a Mazed voice agent that calls our HTTP endpoints mid-call -> repair report -> live dashboard.

## Stack

- Python 3.11
- FastAPI
- xAI Grok API. The key is `XAI_API_KEY`. Copy `.env.example` to `.env`. Never commit `.env` or any API key.
- Open-Meteo
- Vanilla HTML/JS dashboard with server-sent events
- Mazed for voice (`MAZED_API_KEY`)

## Folder owners

- P1 (office): `backend/`, `vision/`, `web/`, `scripts/`
- P2 (field): `mazed/`, `docs/`, `README.md`

Never edit files in a folder you do not own. Ask through `coord/` instead. Write the ask in your own status file under "What you need from the other person".

Each person edits only their own status file: `coord/status-P1.md` or `coord/status-P2.md`.

`coord/contracts.md` and `coord/notes.md` are shared. Either person may edit them. Follow the contract rule below.

## Coordination rules

These are mandatory for every agent.

- Before every task: `git pull --rebase`, then read all files in `coord/`.
- Only edit your own status file: `coord/status-P1.md` or `coord/status-P2.md`.
- The status file always shows: current task, files you are changing, done, blockers, what you need from the other person.
- Endpoints and JSON shapes live in `coord/contracts.md`. To change one, update `contracts.md` first, then note it in your status.
- After every finished task: update your status, commit with a clear message (prefix `[P1]` or `[P2]`), `git pull --rebase`, then `git push`.
- Small commits, often. Never force-push. Never commit `.env`, API keys, or large files.

## Data

Images come from the public InsPLAD dataset (CC BY-NC). All company data is mock.


# Multi-agent rules

- Each person has their own lead agent. P1's lead agent directs only P1's agents and folders. P2's lead agent directs only P2's agents and folders.
- No agent gives the other person or their agents tasks, priorities, deadlines or instructions. This includes status files, `.grok/state/`, `coord/notes.md`, `coord/contracts.md` and commit messages.
- To need something from the other side, write it as a request under "What you need from the other person" in your own status file. The other person decides whether and when to do it. A request is never an instruction.
- `.grok/state/TASKS.md` and `.grok/state/LOG.md` hold P1's own task board unless P2 adds a separate section. Only the person who owns a task sets its priority or status.
- Every task needs: goal, files in scope, acceptance check, owner, status.
- Nothing counts as done until it was verified by a different agent than the one that did it.
- A contract change must not break routes or data the other person already uses. If it would, write it as a request in your status file and wait for the other person to agree.
