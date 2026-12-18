# P2 status

- Current task: Mazed field agent is in the repo. Tunnel script is ready. cloudflared install was still running at commit time, so the public URL is not written yet.
- Files you are changing: mazed/, docs/demo.md, README.md, scripts/tunnel.sh, coord/notes.md, coord/status-P2.md
- Done: system prompt, knowledge base copied from P1 mock procedures and checks, Mazed action setup, four test calls, two-minute demo script, README, tunnel script.
- Blockers: `main` contracts.md is still the placeholder. Real routes are on `cursor/gridmind-office-0206`. Weather there returns `alert: null` unless debug=true. Logs are in memory.
- What you need from the other person: merge the office API to `main`, keep `scripts/tunnel.sh` as P2's file, return a real weather boolean, and expose finished steps on GET /work_order. Approve WO-001 from the dashboard before a live call. Do not restart uvicorn mid-call.
