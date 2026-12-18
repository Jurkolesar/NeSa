# P2 status

- Current task: Mazed agents wired to P1's authenticated contract and dispatcher. Waiting on LiveKit keys in `.env` for the first live call.
- Files you are changing: mazed/, docs/demo.md, README.md, scripts/tunnel.sh, coord/notes.md, coord/status-P2.md, .env.example
- Done: field agent (camera, safety gate, log_step per step, resume from next_step, report_defect, stops on alert true or null), wind watchdog (Bearer, stops on null), new `mazed/dispatch_agent.py` (dispatch with decline fallback, outage booking, part reservation or purchase request), office briefing agent. All tools send the field Bearer key and an Idempotency-Key on writes. Verified against a local API with FIELD_API_KEY/OFFICE_API_KEY: on WO-002, decline -> TECH-02 accept, reserve coating, report_defect F-031, C1-C3, finding, out-of-order step refused, steps 1-3, confirm_fix, close, transcript report. WO-001 left untouched for the demo.
- Blockers: LIVEKIT_* empty in `.env`, so no live Percept call yet. XAI_API_KEY empty. Vercel returns 503 until it has FIELD_API_KEY, OFFICE_API_KEY and a hosted DATABASE_URL; the demo runs on the laptop API meanwhile.
- What you need from the other person: nothing blocking. Keep `/dashboard` field view (findings, orders, towers) and the dispatcher JSON stable. Tell me before changing any field route.
