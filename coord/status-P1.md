# P1 status

- Current task (P1 dashboard): Complete. Match the violet website and use operational records by default on Vercel. Local rehearsal defaults and explicit ELO_WORKSPACE settings preserved per contracts.md. Files: backend/{storage,field,test_workspace,test_live}.py, backend/README.md, web/ dashboard and call UI, scripts/check_homepage.py, coord/.
- Done: 106 backend/vision tests and four browser sizes passed. Independent browser verification covered initially empty resources, registration → upload → manual review → persisted approval, mobile layout and unavailable-call controls. No paid inference or real calls. No new blockers or requests.
- Done: the quick call panel no longer floats over mobile proposals, and the merged public walkthrough and office both loaded without HTTP or console errors. Setup and rehearsal steps in backend/README.md. Earlier QA and deployment entries below are historical.
- Done: 104 backend/vision checks and 13 Mazed checks passed. Manager and technician browser joins verified over private LiveKit RTC with simulated devices. Manager proposal → approval → dispatcher → field video and mute verified. Wrong technician now rejected on both /calls and /dispatch until a decline. Real voice worker and Grok calls not exercised.
- Integration: `main`'s manager proposal, JPEG comparison, voice forecast, watchdog weather request, people, ring and answer formats retained alongside office calls. Dashboard approval is still required. Verified the 13 Mazed checks and 25 focused compatibility tests. The new worker page takes a private invitation instead of the office password.
- What you need from the other person: Could we verify the live microphone / camera session with `mazed/run_all.py` on the same LiveKit project? The watchdog owns the dispatch into `weather-{work_order_id}` for its own requests.

- Done: weather monitoring also covers departure for 30 minutes after a fixed/closed report. Full proposal → dispatch → repair → report → weather call test passed without reopening the job. Integrating main's field wire formats and the website update.

- Done: /pipeline and office upload accept a single MP4, MOV or WebM up to 3 MiB. 1 fps with frame_time 0–29 s, standard inference cache and paid opt-in. 27 checks passed, including real MP4/WebM decoding, repeated clips and frame limits. Bundled FFmpeg fallback also passed all three video tests.

- Done: /pipeline dispatches one manager call per committed batch with newly detected Grok defects. Replays, demo fixtures and unclassified media don't call. Unavailable LiveKit leaves results intact. 18 integration checks passed.

- Browser QA: approval → TECH-01 ring, manager ring and private invitation verified. Local signalling succeeded but ICE failed with loopback-only media. Added persistent join error and support for opening a worker invitation during a ring.

- Done: GET /weather_forecast/{tower_id} for field and office; office POST /weather_watch checks accepted active jobs while the dashboard is open. One field-agent job with kind weather per new adverse period. 31 checks passed, Open-Meteo returned a valid 15-minute series for T-001. No change to /weather_alert or clearance.

- Done: /closeup, office evidence gallery and PDF photo appendix. 35 tests including a worker-scoped snapshot → transcript → PDF passed with a stubbed xAI response. Set XAI_API_KEY and ELO_ALLOW_PAID=1 for inference.

- Done: LiveKit calls, worker page, assignment proposals, close-ups, weather and video. New route contracts published first. Default demo restoration for the hackathon; operational mode isolated via ELO_WORKSPACE=operational.
- Done: POST /propose_assignment (Bearer), /approve_assignment (office only), dashboard decision panel and retryable per-order dispatch. 15 proposal, dispatch and scoped-call checks passed. A proposal cannot accept work on a technician's behalf.
- Done: Worker invitation page and manager ring event intake. Verified actual room and explicit manager job metadata on isolated local LiveKit server, plus 21 field/call tests. No connected voice worker or cloud call verified.
- Done: Demo default and append-only uploads, POST /calls and /worker_access, scoped GET /call_token and /events. Tested 34 cases including actual LiveKit SDK token grants, mocked network dispatch, worker isolation, failure handling and field compatibility. Browser clients require LIVEKIT_PUBLIC_URL as their public WSS endpoint.
- What you need from the other person: Could you confirm availability of LiveKit agents named manager, dispatcher and field and the proposed metadata and closeup fields? This checkout has no configured LiveKit credentials.
- Done: No successful production field requests in the hour before cutover. Verified Vercel alias, PostgreSQL startup, 16 public responses and 7 protected routes. No authenticated production mutations, paid analysis or live calls during verification.
- Done (public website): Combined the violet walkthrough with main's dashboard and field updates. The office reuses the compact static landscape without public demo controls. Verified 68 backend and vision tests, motion and browser checks at four sizes, and both canvas layers in an empty operational workspace. Files: web/{index.html,home.css,home.js,assets/grid.svg,landscape.js}, scripts/check_homepage.py. No website blockers or contract changes.
- Done: 65 tests, desktop/mobile checks and PostgreSQL persistence. Office starts empty. Resources → Towers, Technicians, Windows and Stock register operational data; sample runs and simulated calls cannot write to this workspace. Prior tables preserved separately.
- P2: use actual registered IDs, never assume WO-001 or TECH-01 exists. Field dashboard still returns orders/findings/towers. Dispatch acceptance required before logging work. A 409 on unknown stock means ask office to enter a count. Coordinate active calls before cutover. Earlier notes below refer to historical rehearsal data.
- Done: Production verified all 16 public paths, audio range playback support, PostgreSQL startup and authentication challenges on /office.html, /dashboard, /events, /app.js and /work_order/WO-001.
- Done: 58 tests passed. Verified interactive tower inspection, wind scoring, audio transcript seeking, mock work pack, mobile navigation and office handoff. The new / is public; /office.html remains protected with HTTP Basic. Cancelled sign-in shows guidance. No field route changes.
- Done: Vercel production startup verified PostgreSQL. Public presentation contract and access tests imported from the website branch; all operational routes remain authenticated on Vercel.
- Done: 57 tests passed. PostgreSQL concurrent booking and single stock decrement verified. Fresh process and desktop/mobile dashboard showed WO-001 acceptance, OUT-1 and reservation; reviewing field F-031 created pending WO-031. No real purchase or switching.
- P2: POST /dispatch is ready. Declines advance the roster; exhaustion triggers office handoff.
- P2: GET /outage_windows/{work_order_id} and POST /book_outage are ready. OUT-1 is West; check fix_by.
- P2: POST /reserve_part and POST /purchase_request are ready. WO-005 accepts an extra fastener request. No purchase is sent.
- P2: POST /report_defect is ready. Field reports wait for office review and survive photo reruns.
- P2: GET /work_order/{id} returns dispatch, outage, part, reservation, purchase_request, steps_done and safety_checks. GET /dashboard with Bearer returns findings, orders, towers.
- Files you are changing: coord/contracts.md, backend/, vision/, scripts/ (not tunnel.sh), web/, Python dependencies.
- Done: 51 tests pass. Auth, resumable steps, latched weather holds, SQLite and PostgreSQL, model-only evaluation, upload progress, cached supplier references and PDF evidence. Verified 24 concurrent PostgreSQL writes and reconnected between field actions, browser approval → simulated call → report/PDF, SSE, mobile and drag/drop. Olostep example.com and Open-Meteo verified. N−1 L01 isolates T-001, L02 stays connected; impact assumptions and unassessed upload states verified. See backend/README.md and coord/contracts.md.
- Blockers: Five production variables present in NeSa. Real call still requires P2's LiveKit credentials.
- What you need from the other person: P2 send FIELD_API_KEY Bearer on all calls including /dashboard and watchdog. Wire new dispatcher contract and /log_step, resume from GET /work_order, refresh weather before first and last step. Stop on true OR null; office only clears weather holds. Never expose office credentials or /approve.
