# P2 status

- Current task: Mazed field agent is on main. Tunnel script is ready. The quick tunnel cannot stay up here because outbound port 7844 is blocked.
- Files you are changing: mazed/, docs/demo.md, README.md, scripts/tunnel.sh, coord/notes.md, coord/status-P2.md
- Done: system prompt, knowledge base copied from P1 mock procedures and checks, Mazed action setup, four test calls, two-minute demo script, README, tunnel script.
- Blockers: `main` contracts.md is still the placeholder. Real routes are on `cursor/gridmind-office-0206`. Weather there returns `alert: null` unless debug=true. Logs are in memory. Cloudflare quick tunnel cannot dial port 7844 from this network.
- What you need from the other person: merge the office API to `main`, keep `scripts/tunnel.sh` as P2's file, return a real weather boolean, and expose finished steps on GET /work_order. Approve WO-001 from the dashboard before a live call. Do not restart uvicorn mid-call.
