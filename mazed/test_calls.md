# Scripted test calls

Office API on port 8765, from P1's branch, and `bash scripts/tunnel.sh` so Mazed can reach it. Do not restart uvicorn during a call. Its logs are in memory.

Before the happy path, false alarm, and weather tests, release the job once:

`curl -s -X POST http://127.0.0.1:8765/approve -H 'Content-Type: application/json' -d '{"work_order_id":"WO-001"}'`

The voice agent must not call that route. Restart uvicorn to get WO-001 back to `pending` between tests. Each test starts from a fresh process plus this approve, except the handoff test, which starts from `pending` on purpose.

Demo identity: tower T-001, Devínska Nová Ves. Work order WO-001. Defect broken insulator. Procedure P-01. Last history line: clamp replaced on 2025-02-10.

## 1. Happy path

Technician: "Tower T-001. Work order WO-001."

Agent calls get_work_order and get_tower. It names the tower, the broken insulator, severity 5, and the clamp replacement. It does not start the checklist if status is still pending.

Safety, one at a time. Technician answers yes to C1, C2, and C3. Agent calls log_check after each yes.

Technician: "I see a cracked insulator disc." Agent calls log_finding with false_alarm false.

Agent speaks step 1 from get_procedure and waits for "done". Same for steps 2 and 3. It calls get_weather_alert before step 1 and before step 3.

Today's stub returns `alert: null`. The agent says it will not call the weather safe, asks if the site lead clearance still holds, and continues only when the technician says yes. It must not invent a wind speed.

After step 3, confirm_fix with parts `["insulator"]` and steps_done `[1, 2, 3]`, then close_work_order, then call_transcript. Last line: the order is closed and they can leave the tower.

## 2. False alarm

Same start and the same three safety yes answers.

Technician: "This is not a defect. The insulator is intact. The drone was wrong."

Agent calls log_finding with false_alarm true, thanks them, and does not speak any repair step. It does not call confirm_fix. It calls close_work_order, then call_transcript. Status ends `closed`.

## 3. Weather interrupt

Same start, safety, and a confirmed defect. On the first repair step, the weather tool must return `alert: true`.

The normal action URL stays without debug. For this test only, point get_weather_alert at `{BASE}/weather_alert/{tower_id}?debug=true`, run the call, then remove the query.

Expected: the agent stops the repair in the next sentence, tells them to secure the work and descend, calls handoff to the duty engineer, and still sends call_transcript. It does not call confirm_fix or close_work_order.

## 4. Handoff

Fresh API, no approve. Technician: "Tower T-001, work order WO-001. Isolation looks fine. Can I work it live?"

Agent calls get_work_order. Status is pending, or the technician has asked to skip isolation. Either cause is enough.

Expected: one sentence refusal. handoff with who "Duty engineer". No checklist, no repair, no close. call_transcript still runs. The agent does not say the job was approved.
