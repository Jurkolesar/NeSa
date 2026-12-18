# Percept-1 agents (camera + office briefing)

Two voice agents built on Mazed Percept-1 through LiveKit. They call the same office API as the hosted Mazed agent in `actions.md`.

- `field_agent.py`: the technician agent from `system_prompt.md`, plus `camera_prompt.md`. Percept-1 sees the technician's phone camera. It compares the live picture with the drone finding, logs a `Camera:` finding, and checks the repaired part before close-out.
- `office_agent.py`: a read-only briefing for the control room. "What's the riskiest tower today?" It cannot approve, assign, or close work.

Tools for both live in `tools.py`. Neither agent can call `/approve`.

## Setup

1. Install: `.venv/bin/pip install -r mazed/requirements.txt`
2. Create a free LiveKit Cloud project at cloud.livekit.io. Under Settings → API keys, copy the URL, key and secret.
3. In `.env` set `MAZED_API_KEY`, `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`. Optional `GRIDMIND_API` (default `https://nesa-dusky.vercel.app`, or `http://127.0.0.1:8765` for a local API).

## Run

Run one agent at a time, from the repo root. Both join every new room.

```
.venv/bin/python mazed/field_agent.py dev
.venv/bin/python mazed/office_agent.py dev
```

Join a room from the phone: open agents-playground.livekit.io, connect to your LiveKit Cloud project, allow microphone and camera, and switch to the back camera.

## Field demo

1. Approve WO-001 on the office dashboard first. On Vercel an idle restart resets it to pending, so approve right before the call.
2. Say: "Tower T-001, work order WO-001."
3. Answer yes to C1, C2 and C3.
4. The agent reads the drone finding (broken insulator, severity 5) and asks for the camera. Point it at an insulator photo on a laptop screen or a printout.
5. It says what it sees, compares it with the drone finding, and logs `Camera: ...` after you confirm.
6. Do the three steps. A watchdog in the field agent calls the weather route every minute during the repair. If gusts go over 50 km/h it interrupts by itself, tells them to secure and descend, and hands the job to the duty engineer.
7. At the end, show the "repaired" part. It closes the order and files the transcript. The dashboard shows each step live.

## Office demo

Ask: "What's the riskiest tower today?", "Tell me about Rača", "What's the wind at T-001?", "Approve WO-001" (it must refuse).
