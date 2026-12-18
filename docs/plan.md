# Elostirion

Hackathon ends 18:00.

Drone photos of power lines -> Grok vision finds defects -> risk ranking with weather -> work orders -> a technician on the tower calls a Mazed voice agent that calls our HTTP endpoints mid-call -> repair report -> live dashboard.

Images come from the public InsPLAD dataset (CC BY-NC). All company data is mock.

## Owners

- P1 (office): `backend/`, `vision/`, `web/`, `scripts/`
- P2 (field): `mazed/`, `docs/`, `README.md`

## Stack

Python 3.11, FastAPI, xAI Grok API (`XAI_API_KEY`), Open-Meteo, vanilla HTML/JS dashboard with server-sent events, Mazed for voice.
