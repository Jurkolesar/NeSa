# GridMind · P1 HTTP contract for Mazed

Single demo workspace, JSON in/out, timestamps ISO 8601 UTC. Run
`uvicorn backend.main:app --port 8765` from the repo root. Examples below
are complete successful bodies (values vary). Start with `WO-001`, `T-001`.
Office must approve before field operations. These are simulated work records,
not authority to perform work or switch equipment.

## Lookups

`GET /work_order/WO-001`
```json
{"id":"WO-001","tower_id":"T-001","defect":"broken_insulator","severity":5,"procedure_id":"P-01","technician_id":"TECH-01","part":"insulator","fix_by":"2026-12-19","status":"pending"}
```
Status: `pending`, `approved`, `in_progress`, `handoff`, `fixed`, `false_alarm`, `closed`.

`GET /tower/T-001`
```json
{"id":"T-001","name":"Devínska Nová Ves","lat":48.211,"lon":16.977,"age":38,"section":"West","history":[{"date":"2025-02-10","repair":"Clamp replaced"}]}
```

`GET /safety_checklist/WO-001`
```json
{"work_order_id":"WO-001","checks":[{"id":"C1","text":"Authorized isolation verified","passed":null},{"id":"C2","text":"Site safety briefing completed","passed":null},{"id":"C3","text":"Weather cleared by site lead","passed":null}]}
```
`passed` is null until logged, then boolean.

`GET /procedure/P-01/step/1` (1-based)
```json
{"procedure_id":"P-01","step":1,"total":3,"text":"Verify the affected insulator against the work pack."}
```

`GET /weather_alert/T-001` (add `?debug=true` to force an alert)
```json
{"tower_id":"T-001","alert":true,"gusts_kmh":57.0,"reason":"Forecast gusts exceed 50 km/h","source":"open-meteo"}
```
Next-hour gusts > 50 km/h or debug triggers an alert. If unavailable,
`gusts_kmh` and `alert` are null; escalate, never infer safe conditions.

## POST bodies → responses

`POST /approve` (human dashboard only; not a voice tool)
```json
{"work_order_id":"WO-001"}
```
```json
{"work_order_id":"WO-001","status":"approved"}
```

`POST /log_check` (one per check; failed check triggers handoff)
```json
{"work_order_id":"WO-001","check_id":"C1","passed":true}
```
```json
{"work_order_id":"WO-001","check_id":"C1","passed":true,"timestamp":"2026-12-18T12:00:00Z"}
```

`POST /log_finding` (after all checks pass; a false alarm skips confirm_fix)
```json
{"work_order_id":"WO-001","finding":"Cracked disc confirmed","false_alarm":false}
```
```json
{"work_order_id":"WO-001","finding":"Cracked disc confirmed","false_alarm":false,"timestamp":"2026-12-18T12:01:00Z"}
```

`POST /handoff` (stop and refer; records a request, does not contact anyone)
```json
{"work_order_id":"WO-001","who":"Site lead","reason":"Wind increasing"}
```
```json
{"work_order_id":"WO-001","status":"handoff"}
```

`POST /confirm_fix`
```json
{"work_order_id":"WO-001","parts":["insulator"],"steps_done":[1,2,3]}
```
```json
{"work_order_id":"WO-001","status":"fixed"}
```

`POST /close_work_order` (only after fixed or false_alarm)
```json
{"work_order_id":"WO-001"}
```
```json
{"work_order_id":"WO-001","status":"closed"}
```

`POST /call_transcript` (also works on incomplete or handed-off calls)
```json
{"work_order_id":"WO-001","transcript":"Technician: Replaced one insulator. All three steps complete."}
```
```json
{"work_order_id":"WO-001","steps_done":[1,2,3],"safety_checks":[{"check_id":"C1","passed":true,"timestamp":"2026-12-18T12:00:00Z"},{"check_id":"C2","passed":true,"timestamp":"2026-12-18T12:00:05Z"},{"check_id":"C3","passed":true,"timestamp":"2026-12-18T12:00:10Z"}],"findings":["Cracked disc confirmed"],"parts":["insulator"],"result":"closed","summary":"Replaced one insulator.","source":"grok"}
```
The report never changes operational state. Source `local` means the structured
field logs were used without Grok. Result is the actual order status.

Errors: 404 `{"detail":"Unknown work order"}`, 409 `{"detail":"Approval required"}`
or other state conflict; 422 FastAPI validation error (`detail` array). Stop on
conflict; do not speak a successful confirmation.

## Dashboard events

`GET /events` → `text/event-stream`, default `message` events; replay using
`Last-Event-ID`. Ignore `:` heartbeat lines. Example frame (blank line ends it):
```text
id: 1
data: {"id":1,"timestamp":"2026-12-18T12:00:00Z","type":"log_check","work_order_id":"WO-001","message":"C1 passed"}

```
`type` identifies the tool or pipeline action; `work_order_id` can be null.
