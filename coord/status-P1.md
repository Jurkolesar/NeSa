# P1 status

- Current task: Operational workspace with no seeded data. P2: read updated operational contract; register towers and technicians before use, dispatch acceptance required for live work. Do not assume WO-001 or TECH-01 exists. Same API base.
- Done (P1 website): Integrated the violet redesign with Elostirion branding, gust warnings and sign-in guidance in web/ and scripts/check_homepage.py. Independent browser verification passed at four viewport sizes; 58 backend and vision tests passed. No changes to the operational workspace or contract.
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
