# Elostirion

Drone photos of power lines go to Grok vision. Defects become a risk rank, then a work order. A technician on the tower calls a Mazed voice agent. The agent calls the office HTTP API during the call, files a repair report, and the dashboard updates live.

## What it does

The field agent walks one job: identify the tower, read the work order, pass a safety gate, confirm or reject the defect, follow the procedure, watch the weather, and close the order. It stops the job when the office has not released it, when a check fails, when the weather alerts, or when the ask is unsafe.

## Demo video

Two-minute shot list: [docs/demo.md](docs/demo.md).

## How it works

P1 runs FastAPI on port 8765. P2 opens `bash scripts/tunnel.sh` so Mazed, in the cloud, can reach that port. The agent uses the native actions in [mazed/actions.md](mazed/actions.md). It does not call `POST /approve`.

## Mazed field agent

Instructions: [mazed/system_prompt.md](mazed/system_prompt.md).

Call shape: tower and work order, safety checks one at a time, defect or false alarm, procedure steps with a pause for "done", weather checks, handoff to the duty engineer, then confirm, close, and transcript.

A second call on the same order resumes from the last finished step.

## Models and tools

Mazed Percept for the voice agent. xAI Grok for vision on the office side. Open-Meteo for weather when P1's route is live. The field tools are the GET and POST routes in P1's contract.

## Human in the loop and failure handling

The office approves the work order before anyone climbs. A failed safety check, a weather alert, an unsafe request, or an unsure agent calls handoff and stops. The agent never says a missing forecast is safe. Tool errors 409, 422, and 403 are spoken as failures, not as saved work.

## Data

Inspection images come from the public InsPLAD dataset (CC BY-NC). Towers, technicians, procedures, and work orders are mock. The knowledge base in `mazed/knowledge_base/` matches P1's mock procedure and checklist text.

## Results

## How we used Grok Build

P2's Grok Build agent wrote the Mazed instructions, the action setup, the test calls, and the tunnel script from P1's HTTP contract. It did not invent endpoints.

## Limits and next steps

The office contract on `main` is still the placeholder. The routes this agent calls are the ones P1 published on `cursor/gridmind-office-0206`. Weather on that branch is a stub: `alert` is null unless `debug=true`. Work-order logs live in memory, so a restart forgets the checklist. There is no GET for steps already finished, so a return call has to ask the technician.

## Team

P1, office: backend, vision, web, scripts other than the tunnel. P2, field: Mazed agent, this README, and docs.
