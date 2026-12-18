# Percept-1 agents (camera + office briefing)

Three voice agents built on Mazed Percept-1 through LiveKit. They call the same office API as the hosted Mazed agent in `actions.md`.

- `field_agent.py`: the technician agent from `system_prompt.md`, plus `camera_prompt.md`. Percept-1 sees the technician's phone camera. It compares the live picture with the drone finding, logs a `Camera:` finding, and checks the repaired part before close-out.
- `dispatch_agent.py`: after the office approves a job, it offers it to the technician (decline moves it to the next one), books the outage window, and reserves the part or files a purchase request.
- `office_agent.py`: a read-only briefing for the control room. "What's the riskiest tower today?" It cannot approve, assign, or close work.

Tools live in `tools.py`. All three use the field key (`FIELD_API_KEY`, sent as a Bearer header), which the API refuses on `/approve` and every office route. The field agent also files new defects it sees (`report_defect`) and logs each step (`log_step`).

## Setup

1. Install: `.venv/bin/pip install -r mazed/requirements.txt`
2. Create a free LiveKit Cloud project at cloud.livekit.io. Under Settings → API keys, copy the URL, key and secret.
3. In `.env` set `MAZED_API_KEY`, `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, and distinct `FIELD_API_KEY` and `OFFICE_API_KEY`. `GRIDMIND_API` defaults to `http://127.0.0.1:8765`.
4. Start the API with the same keys: `.venv/bin/uvicorn backend.main:app --port 8765 --env-file .env`. The dashboard login is user `office`, password `OFFICE_API_KEY`. The agents run on this laptop, so they reach the local API without a tunnel.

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

## Dispatch demo

Approve a work order on the dashboard. Run `dispatch_agent.py`. Say "This is Martin, TECH-01." Decline once ("I'm on another job"): it moves the job to Eva, TECH-02. Call again as Eva and accept. It books the outage window and reserves the part. WO-001 (West) has window OUT-1 before its fix-by date.

## Office demo

Ask: "What's the riskiest tower today?", "Tell me about Rača", "What's the wind at T-001?", "Approve WO-001" (it must refuse).
