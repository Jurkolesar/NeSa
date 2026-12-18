# P1 status

- Current task: Office implementation verified; ready for P2's authenticated live call.
- Files you are changing: coord/contracts.md, backend/, vision/, scripts/ (not tunnel.sh), web/, Python dependencies.
- Done: 51 tests pass. Auth, resumable steps, latched weather holds, SQLite and PostgreSQL, model-only evaluation, upload progress, cached supplier references and PDF evidence. Verified 24 concurrent PostgreSQL writes and reconnected between field actions, browser approval → simulated call → report/PDF, SSE, mobile and drag/drop. Olostep example.com and Open-Meteo verified. N−1 L01 isolates T-001, L02 stays connected; impact assumptions and unassessed upload states verified. See backend/README.md and coord/contracts.md.
- Blockers: missing live xAI credentials, approved supplier URLs, hosted database and authenticated Mazed connection. No deployment or merge authorized.
- What you need from the other person: P2 configure FIELD_API_KEY Bearer header, POST /log_step, resume from GET /work_order, refresh weather before first and last step. Stop on true OR null; office only clears weather holds. Never expose office credentials or /approve. See updated contracts on this branch. Use actual work order IDs, not just WO-001.
