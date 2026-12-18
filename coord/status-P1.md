# P1 status

- Current task: LiveKit calls, worker page, assignment proposals, close-ups, weather and video. New route contracts published first. Default demo restoration for the hackathon; operational mode isolated via ELO_WORKSPACE=operational. No change to deployed release 9328349 yet.
- What you need from the other person: Could you confirm availability of LiveKit agents named manager, dispatcher and field and the proposed metadata and closeup fields? This checkout has no configured LiveKit credentials.
- Done: No successful production field requests in the hour before cutover. Verified Vercel alias, PostgreSQL startup, 16 public responses and 7 protected routes. No authenticated production mutations, paid analysis or live calls during verification.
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
