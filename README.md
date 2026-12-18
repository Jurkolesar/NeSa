# Elostirion

Drone photos of power lines go to Grok vision. Defects become a risk rank, then a work order. A technician on the tower talks to a voice agent. The agent calls the office HTTP API during the call, files a repair report, and the dashboard updates live.

## What it does

Three named voice workers share one office API.

The manager greets the control room, summarizes new findings by risk, and proposes who should take each one. It does not approve. A person confirms with the button on the dashboard.

The dispatcher is placed on a call that already names the person and the work order. It briefs the tower, the section, the GPS point, the defect and severity, the part, the outage window, and the deadline, then asks if they accept.

The field agent starts with the current wind and the next 30 minutes. After the safety checks it sends one camera frame for a close-up, says where the problem is, reads the steps, and compares them with the drone finding. If that check is not safe, it hands the job over. A weather watchdog uses the 15 to 30 minute forecast. During a call it tells the technician to climb down. Outside a call it records a weather call for work that is in progress.

## Demo video

Two-minute shot list: [docs/demo.md](docs/demo.md).

## How it works

The API is FastAPI. On this laptop it listens on port 8765. The three workers run here, in LiveKit, and call that API with the field key. They never call the approve route.

Start them together:

```bash
.venv/bin/python mazed/run_all.py
```

Each process registers one name: `field`, `dispatcher`, or `manager`. The room metadata is JSON with `work_order_id` and `person_id`. A weather call also sends `kind` `weather` and a `reason`. The workers read those values. They do not ask for them, and the prompts do not bake in a demo id.

`mazed/test_flow.py` calls the local API in process. It covers proposals, the forecast, the close-up JPEG, weather calls, the dispatcher brief, the watchdog, and the room transcript.

## Mazed field agent

Instructions: [mazed/system_prompt.md](mazed/system_prompt.md) and [mazed/camera_prompt.md](mazed/camera_prompt.md).

On connect the field worker says the wind now and the gusts and rain for the next 30 minutes. The safety checks are still one at a time. `analyze_closeup` takes the current camera frame, as a JPEG, from the technician's video track and posts it to `/closeup`. The worker says the localization, each `what_to_do` step, and the comparison with the drone finding. `safe_to_proceed` false is a handoff.

A return call resumes from `next_step` on the work order.

At the end, `call_transcript` sends the lines captured from the room, plus the close-up result. A summary written by the model is not what gets stored when those lines exist.

## Models and tools

Mazed Percept-1 carries the voice, the camera, and the room transcript. xAI Grok does the office vision. Open-Meteo supplies the forecast behind `/weather_forecast`. The field key is a Bearer token. It can propose, log, hand off, and file a transcript. It cannot approve.

## Human in the loop and failure handling

The office approves a work order before anyone climbs. The manager only proposes an assignment. A failed safety check, a close-up that is not safe, a weather warning, an unsafe request, or a missing forecast hands the job to a person and stops the climb. The worker does not call a missing forecast safe. Tool errors 409, 422, and 403 are spoken as failures, not as saved work.

A weather warning is the first slot 15 to 30 minutes ahead with gusts over 50 km/h or at least 0.2 mm of rain. During the call the field worker interrupts and says to climb down. If nobody is on a call, it posts `/calls` with `kind` `weather` for each job that is `in_progress`. That records the request. The laptop then asks LiveKit to dispatch the field worker when the LiveKit keys are present. The weather call says the warning, records the handoff, files the transcript, and hangs up.

## Data

Inspection images come from the public InsPLAD dataset (CC BY-NC). Towers, technicians, procedures, and work orders are mock. The knowledge base in `mazed/knowledge_base/` matches the office procedure and checklist text. Camera frames sent to `/closeup` are not stored.

## Results

One live Grok run, `grok-4.7`, on the 30-photo labeled sample. The numbers are from the local `backend/data/accuracy.json` written by that run. The hosted demo workspace was not replaced.

26 photos returned a classification. 4 did not (`source` `error`) and sit outside the scored matrix: `insplad-glass-missing-cap.jpg`, `insplad-shackle-rust.jpg`, `insplad-grip-bird-nest.jpg`, `insplad-grip-bird-nest-twigs.jpg`.

Of the scored labeled photos, 18 of 21 match the label exactly (85.7%). The file records eligible 25, failed 4, labeled 21, correct 18. Binary defect detection: 5 defects, 4 caught, 1 false alarm, 1 false negative, precision 0.8, recall 0.8, F1 0.8. Classes: none, broken insulator, corrosion, bird's nest, missing part.

The three labeled misses among the classified photos:

- `insplad-glass-missing-cap-wide.jpg`: label broken insulator, prediction none, confidence 0.78
- `insplad-shackle-good-angle.jpg`: label none, prediction corrosion, confidence 0.66
- `insplad-grip-bird-nest-beam.jpg`: label bird's nest, prediction corrosion, confidence 0.82

A later single retry of `insplad-glass-missing-cap.jpg` did return a valid classification (none, confidence 0.55). The four errors in the batch were one-shot failures, not a rejected key.

## How we used Grok Build

Grok Build wrote the three workers, the room-metadata routing, the close-up capture, the weather watchdog, and the tests against the local API. The shared contract did not yet define propose, close-up, the 30-minute forecast, or weather calls. Those routes were added so the tests had something to call. They do not approve work. Grok Build also ran the 30-photo sample above. It did not place a phone call in that pass, and it did not publish that batch onto the hosted demo workspace.

## Limits and next steps

The contract on `main` is the long field contract, including assignment, close-up, forecast, and weather calls. The hosted app has the database and the API keys, and paid Grok is enabled there. The dashboard people see still shows the demo batch, so the demo orders are still there.

The voice workers run on the laptop. LiveKit URL, key, and secret stay in `.env` and are not committed. This repo does not record a completed phone-camera call. A Cloudflare quick tunnel from this network still cannot open UDP/TCP 7844, so the hosted Mazed canvas is not the path these workers use.

A close-up is not clearance to work unless a classified frame matches the drone finding at confidence 0.6 or more. Four of the thirty sample photos still need another look.

## Team

Office: `backend/`, `vision/`, `web/`, and `scripts/`. Field: `mazed/`, this README, and `docs/`. Shared shapes live in `coord/contracts.md`.
