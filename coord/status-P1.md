# P1 status

- Current task: Purple and black GridMind redesign complete. Dispatcher ready for P2 integration on main. Configure hosting before the live call.
- Done: Simplified bolt logo, selectable tower beacons, zoomable evidence, storm-driven risk, comparison of outage plans and seekable call transcript. Verified all 58 tests and expanded browser checks at four viewport sizes.
- Done: Animated grid, interactive InsPLAD examples, wind slider, scripted dispatcher audio, demo approval and downloadable work pack. No dispatcher or approval API is called by the homepage.
- Done: 57 tests passed. PostgreSQL concurrent booking and single stock decrement verified. Fresh process and desktop/mobile dashboard showed WO-001 acceptance, OUT-1 and reservation; reviewing field F-031 created pending WO-031. No real purchase or switching.
- P2: POST /dispatch is ready. Declines advance the roster; exhaustion triggers office handoff.
- P2: GET /outage_windows/{work_order_id} and POST /book_outage are ready. OUT-1 is West; check fix_by.
- P2: POST /reserve_part and POST /purchase_request are ready. WO-005 accepts an extra fastener request. No purchase is sent.
- P2: POST /report_defect is ready. Field reports wait for office review and survive photo reruns.
- P2: GET /work_order/{id} returns dispatch, outage, part, reservation, purchase_request, steps_done and safety_checks. GET /dashboard with Bearer returns findings, orders, towers.
- Files you are changing: none. Delivered web/{index.html,home.css,home.js,landscape.js,assets/grid.svg}, scripts/check_homepage.py, coord/status-P1.md.
- Done: 58 tests and four Chromium viewport checks passed against the updated backend. As documented in contracts.md, only GET/HEAD for the presentation and listed demo files are public; the dashboard and API keep their access rules.
- Done: 51 tests pass. Auth, resumable steps, latched weather holds, SQLite and PostgreSQL, model-only evaluation, upload progress, cached supplier references and PDF evidence. Verified 24 concurrent PostgreSQL writes and reconnected between field actions, browser approval → simulated call → report/PDF, SSE, mobile and drag/drop. Olostep example.com and Open-Meteo verified. N−1 L01 isolates T-001, L02 stays connected; impact assumptions and unassessed upload states verified. See backend/README.md and coord/contracts.md.
- Blockers: hosted DATABASE_URL and distinct FIELD_API_KEY / OFFICE_API_KEY required on Vercel. Use persistent laptop SQLite for local rehearsal.
- What you need from the other person: P2 send FIELD_API_KEY Bearer on all calls including /dashboard and watchdog. Wire new dispatcher contract and /log_step, resume from GET /work_order, refresh weather before first and last step. Stop on true OR null; office only clears weather holds. Never expose office credentials or /approve.
- P2, please use `/office.html` for dashboard instructions and `/` for the website. The dispatcher recording is simulated.
