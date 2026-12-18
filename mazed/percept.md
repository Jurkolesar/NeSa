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

Start the three named workers from the repo root. Each process registers one `agent_name`: `field`, `dispatcher`, or `manager`.

```
.venv/bin/python mazed/run_all.py
```

Dispatch a worker into a room with metadata JSON `{"work_order_id":"...","person_id":"..."}`. A weather call adds `"kind":"weather"` and `"reason"`. The agents read those ids. They do not ask for them.

Join from the phone at agents-playground.livekit.io. Allow the microphone and camera, and use the back camera.

## Field demo

1. Approve the work order on the dashboard, then dispatch the field worker with that order and the technician in the room metadata.
2. On connect the agent says the current wind and the gusts and rain for the next 30 minutes.
3. Answer yes to the three safety checks.
4. It calls analyze_closeup on the current camera frame, says the localization and each what_to_do step, and compares that with the drone finding. If safe_to_proceed is false, it hands the job to the duty engineer.
5. During the call the watchdog reads /weather_forecast. A wind or rain warning 15 to 30 minutes ahead interrupts and tells them to climb down. Outside a call it records a weather call for work that is in progress.
6. At the end it files the room transcript plus the close-up result. It never approves work.

## Dispatch demo

Dispatch the dispatcher with the person and the order in metadata. It opens with the tower, section, GPS, defect, severity, part, earliest outage window, and deadline, then asks if they accept.

## Manager demo

The manager greets, summarizes new findings by risk, and asks who should take each one. It calls propose_assignment, reads the proposals back, and tells the operator to confirm them with the dashboard button. It does not approve.
