# P1 status

- Current task: Persistent, authenticated technician workflow and measured inspection results.
- Files you are changing: coord/contracts.md, backend/, vision/, scripts/ (not tunnel.sh), web/, Python dependencies.
- Done: API and mock data, 30 credited InsPLAD samples, Grok inspection and reports, live Open-Meteo check, risk ranking, headless runner, live dashboard and server-only Olostep supplier references. One example.com scrape returned HTTP 200 and nonempty Markdown. 26 tests passed. Browser-verified manual review → approval → simulated technician call → report. Setup in backend/README.md.
- Blockers: no local XAI_API_KEY; live Grok calls and measured accuracy still need a configured run.
- What you need from the other person: P2 configure FIELD_API_KEY Bearer header, POST /log_step, resume from GET /work_order, refresh weather before first and last step. Stop on true OR null; office only clears weather holds. Never expose office credentials or /approve. See updated contracts on this branch. Use actual work order IDs, not just WO-001.
