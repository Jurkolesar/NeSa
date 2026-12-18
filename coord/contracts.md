# Elostirion · P1 HTTP contract for Mazed

Single demo workspace, JSON in/out, timestamps ISO 8601 UTC. Run
`uvicorn backend.main:app --port 8765` from the repo root. Examples below
are complete successful bodies (values vary). Start with `WO-001`, `T-001`.
Office must approve before field operations. These are simulated work records,
not authority to perform work or switch equipment.

## Project website

`GET /` serves the standalone Elostirion demonstration. Only the page and its
explicitly listed static presentation assets (including three public InsPLAD
examples) are available without office credentials. The demo never calls an
API. `GET /office.html` serves the Elostirion dashboard under the existing
office access rules. No change to field or office API authentication.
For browser navigation to `/office.html`, the HTTP Basic 401 challenge includes
an HTML help page if sign-in is cancelled. API errors remain JSON.

## Demo workspace guarantee (agreed for the hackathon)

The Mazed agents, the demo script and the video depend on the demo workspace. Any
change to storage, modes or seeding must keep it working:

- The demo workspace stays the default for local runs and for the video: towers
  T-001 to T-010, technicians TECH-01 Martin Horváth and TECH-02 Eva Nováková,
  outage windows OUT-1 to OUT-3, the current stock, the 30 sample findings and
  their work orders, including WO-001 on T-001 with procedure P-01.
- An empty operational workspace is opt-in only, through an explicit setting,
  never the default. Switching modes never deletes the demo workspace.
- Field routes, their JSON shapes, the field Bearer key, and the field view of
  `GET /dashboard` (`findings`, `orders`, `towers`) stay as documented below.
- Order IDs keep following finding IDs (F-001 → WO-001).

## Integration update · field and office separation

- Field tools use `Authorization: Bearer <FIELD_API_KEY>` over HTTPS. Configure
  this as a **secret header** in Mazed; never put it in prompts or arguments.
  Missing/wrong credentials: 401. Field credentials cannot use office routes
  (403), including `/approve`, `/clear_stop`, `/pipeline`, `/events`,
  `/review`, `/photo`, `/reports` and `/grid`. Office uses HTTP Basic user
  `office` with `OFFICE_API_KEY` as password. Use distinct values. The isolated
  unconfigured loopback demo only accepts simulated field requests with
  `X-Demo-Call: 1` in demo mode; never forward that interface through a tunnel.
- Include `Idempotency-Key: <unique action ID>` on field writes if supported.
  Reuse the same ID and payload only on retry (409 if payload differs). Duplicate
  checks, step logs, findings and transcripts also deduplicate by content.
- For each call read `GET /work_order/{id}` and resume at `next_step`. Reading
  a procedure is not evidence of completion. POST `/log_step` after **each**
  explicit completion. Do not infer completed steps from speech on reconnect.
- Before the first and last steps call `GET /weather_alert/{tower_id}`.
  A new check is required after the penultimate step. Readings expire after
  15 minutes. True **or null** latches a stop on active work at that tower;
  stop, hand off, and submit a transcript. A subsequent good forecast alone
  never unlocks work. Only an office operator can clear a weather stop after
  a fresh non-alert reading. Other safety handoffs cannot be cleared this way.

## Dispatcher tools (field Bearer authentication)

`GET /dashboard` with field credentials returns only `findings`, `orders`, `towers`
with the same record shapes as the office view. No approval capability.
Every successful new action emits an event named after its route. Use
`Idempotency-Key` to retry writes. Dispatch requires approved status; booking,
reservation and purchase requests require approved or in-progress work.

- `POST /dispatch` `{"work_order_id":"WO-001","technician_id":"TECH-01","accepted":false,"reason":"On another job"}`
  → `{"work_order_id":"WO-001","technician_id":"TECH-01","dispatch":"declined","next_technician_id":"TECH-02"}`.
  `reason` optional. Acceptance assigns the technician, returns `"dispatch":"accepted"`
  and null next ID. A final decline returns null next ID and creates an office handoff.
- `GET /outage_windows/WO-001` → `{"work_order_id":"WO-001","section":"West","fix_by":"2026-12-19","windows":[{"id":"OUT-1","start":"2026-12-19T07:00:00Z","hours":4,"available":true,"booked_by":null}]}`.
- `POST /book_outage` `{"work_order_id":"WO-001","outage_id":"OUT-1"}` →
  `{"work_order_id":"WO-001","outage_id":"OUT-1","start":"2026-12-19T07:00:00Z","hours":4}`.
  Wrong section, unavailable, already booked or starting after fix_by (UTC date): 409.
- `POST /reserve_part` `{"work_order_id":"WO-001"}` → `{"part":"insulator","reserved":true,"stock_left":4}`.
  One per order. Shortage → `{"part":"fastener","reserved":false,"stock_left":0,"supplier":null}`
  or cached supplier reference in place of null. No supplier calls.
- `POST /purchase_request` `{"work_order_id":"WO-005","part":"fastener","quantity":1}`
  → `{"request_id":"PR-001","status":"requested"}`. Known stock item and positive integer;
  the technician can request an additional part without changing the planned reservation.
  one request per order. No purchase.
- `POST /report_defect` `{"tower_id":"T-001","defect":"birds_nest","severity":2,"description":"Nest on the cross-arm above the east string","reported_by":"field_agent"}`
  → `{"finding_id":"F-031","needs_review":true}`. Defect enum as review except `none`,
  severity 1–5. No photo, model prediction or order. Office review creates or dismisses.
  Repeat identical submissions deduplicate; use a distinct idempotency key for a new incident.

## Lookups

`GET /work_order/WO-001`
```json
{"id":"WO-001","tower_id":"T-001","defect":"broken_insulator","severity":5,"procedure_id":"P-01","technician_id":"TECH-01","part":"insulator","fix_by":"2026-12-19","status":"pending","steps_done":[],"safety_checks":[],"next_step":1,"total_steps":3,"weather_stop":false,"approved_at":null,"findings":[],"parts":[],"weather":null,"handoff":null}
```
Status: `pending`, `approved`, `in_progress`, `handoff`, `fixed`, `false_alarm`, `closed`.
`next_step` is null after completion; checks are timestamped as in the report.
`weather` is the latest weather response plus `timestamp`; `handoff` contains
`who` and `reason`; `findings` and `parts` are arrays of strings.
Dashboard orders additionally include `channel` (null, `field` or `simulation`).
Both order views also return `dispatch`, `outage`, `reservation`, `purchase_request`
(null or the corresponding response object above), and `proposal` (null, or the
current assignment proposal below). A proposal does not approve the order and
does not change `status`. `part` remains the required part name or null; `parts`
remains the list actually used. `steps_done` and `safety_checks` remain
authoritative on reconnect.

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

`POST /log_step` (sequential, after checks, finding and weather)
```json
{"work_order_id":"WO-001","step":1}
```
```json
{"work_order_id":"WO-001","step":1,"timestamp":"2026-12-18T12:03:00Z","next_step":2}
```

`POST /clear_stop` (office only; refresh forecast first, then recheck C3)
```json
{"work_order_id":"WO-001","reason":"Site lead revalidated conditions"}
```
```json
{"work_order_id":"WO-001","status":"in_progress"}
```

`POST /confirm_fix` (must match all recorded steps, no active stop)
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
Reports additionally include `tower_id`, `tower_name`, `technician`, `severity`,
`defect`, `approved_at`, `weather`, `unresolved` (list of strings), `finding_id`,
`generated_at`, `step_log` (step/timestamp records), `sign_off` (office release,
not repair certification). `GET /reports/{work_order_id}.pdf` downloads the report.

Errors: 404 `{"detail":"Unknown work order"}`, 409 `{"detail":"Approval required"}`
or other state conflict; 422 FastAPI validation error (`detail` array). Stop on
conflict; do not speak a successful confirmation.

## Assignment, close-up, and weather calls

These routes are on the field allowlist. They do not approve work, clear a
stop, or store camera bytes. Sample ids below show the shape only.

`GET /technicians` → `{"technicians":[{"id":"TECH-01","name":"Martin Horváth"}]}`.

`GET /proposals` → `{"proposals":[]}`. Empty until a proposal is recorded.

`POST /propose_assignment`
```json
{"finding_id":"F-001","person_id":"TECH-02"}
```
```json
{"finding_id":"F-001","work_order_id":"WO-001","person_id":"TECH-02","person_name":"Eva Nováková","defect":"broken_insulator","status":"proposed"}
```
Unknown finding is 404. Unknown technician is 409. `work_order_id` is the
finding id with the `F-` prefix replaced by `WO-` when that order exists,
otherwise null. The same person again returns the existing proposal. A
different person replaces it. The order `status` is unchanged.

`GET /weather_forecast/T-001` reads the next 30 minutes and does not latch a
weather stop.
```json
{"tower_id":"T-001","source":"open-meteo","current":{"wind_kmh":12.0,"gusts_kmh":20.0,"rain_mm":0.0},"next_30_min":{"gusts_kmh":18.0,"rain_mm":0.0},"warning":null}
```
`warning` is the first slot 15 to 30 minutes ahead with gusts over 50 km/h or
at least 0.2 mm of rain. A slot at 45 minutes is not a warning.
```json
{"kind":"wind","minutes":15,"gusts_kmh":62.0,"rain_mm":0.0,"reason":"gusts 62 km/h expected in about 15 minutes"}
```
`kind` is `wind`, `rain`, or `wind_rain`. If the forecast cannot be read,
`source` is `unavailable` and `warning.kind` is `unavailable`. That is not a
clearance to stay on the tower.

`POST /closeup`
```json
{"work_order_id":"WO-001","image_base64":"<base64 JPEG, at most 3 MB>"}
```
```json
{"work_order_id":"WO-001","localization":"Frame received (8×8). It was not classified, so it is not clearance to work.","what_to_do":["Verify the affected insulator against the work pack.","Record the authorized crew's replacement.","Record site lead verification."],"safe_to_proceed":false,"drone":{"defect":"broken_insulator","severity":5,"reason":"Broken disc"},"comparison":"No classified close-up to set beside the drone finding."}
```
Anything that is not a JPEG is 422. The image is not stored. `what_to_do` is
the procedure steps. Without a classified close-up, `safe_to_proceed` is false.
With paid classification it is true only when the close-up defect matches the
drone defect, review is not required, and confidence is at least 0.6.

`POST /calls` records a weather call. It does not open a LiveKit room.
```json
{"kind":"weather","work_order_id":"WO-001","person_id":"TECH-01","reason":"gusts 62 km/h expected in about 15 minutes"}
```
```json
{"calls":[{"kind":"weather","work_order_id":"WO-001","person_id":"TECH-01","person_name":"Martin Horváth","tower_id":"T-001","reason":"gusts 62 km/h expected in about 15 minutes","status":"requested","timestamp":"2026-12-18T12:00:00Z"}]}
```
Only an `in_progress` order is accepted (409 otherwise). Omit `work_order_id`
to request one call per in-progress order. Omit `person_id` to use the order's
technician. An unknown person is 409. A weather call already `requested` for
that order is returned again instead of a second row.

`POST /call_transcript` stays `{work_order_id, transcript}` only. Put the
close-up JSON in the transcript text. Do not add a close-up field.

## Dashboard events

`GET /events` → `text/event-stream`, default `message` events; replay using
`Last-Event-ID`. Ignore `:` heartbeat lines. Example frame (blank line ends it):
```text
id: 1
data: {"id":1,"timestamp":"2026-12-18T12:00:00Z","type":"log_check","work_order_id":"WO-001","message":"C1 passed"}

```
`type` identifies the tool or pipeline action; `work_order_id` can be null.

## Office dashboard (not voice tools)

### Operational workspace

Live service starts with empty orders, findings, towers, technicians, outages,
stock and events. Old demo data stays separate, never auto-imported. Existing
field routes and top-level dashboard names are unchanged. Register real resources
before use. IDs entered by staff use ASCII letters, digits, `_` or `-` (1–40).
Names and sections are plain text. Use the returned IDs, not fixture IDs.

- Office-only `POST /resources/towers` accepts
  `{"id":"...","name":"...","lat":48.2,"lon":17.1,"section":"...","age":null}`.
  Age in years optional. Returns the tower including `history:[]`.
- `POST /resources/technicians` takes and returns `{"id":"...","name":"..."}`.
- `POST /resources/outages` takes `{"id":"...","section":"...","start":"2027-01-02T07:00:00Z","hours":4}`.
  Must be a future timestamp with zone. Returns the saved window with `available:true`.
- `POST /resources/stock` takes and returns `{"part":"insulator","quantity":2}`
  (absolute current quantity, nonnegative; insulator, coating or fastener).
  Unreported stock is unknown, not zero. Registrations return 409 for duplicate
  IDs. All four operations are office only and emit `resource` events.
- Office `GET /dashboard` also has `outages` (including `booked_by`, `available`),
  `mode:"inspection"` and only entered inventory counts. Procedures and checks
  are fixed workflow templates, not evidence of completion. Unassigned orders
  have `technician_id:null` until accepted. In live mode, dispatch acceptance
  precedes recording work. Unknown locations, technicians and windows are refused.
- Live `POST /pipeline` requires `tower_id` for the entire `images` batch,
  optional `live:true` for paid vision. Browser sends up to 3 MB of image bytes
  per request to fit hosted limits. No sample import, generated assignments,
  simulated calls, debug weather or fictitious grid topology in live mode.
  Additional batches preserve previous orders and findings.

The sample responses below illustrate shapes only. Demo-only behaviors are
available for isolated local tests, not in the operational dashboard.

- `GET /dashboard` → `{"mode":"demo","running":false,"grok":false,"towers":[],"findings":[],"orders":[],"reports":[],"events":[],"stock":{},"part_notes":{},"technicians":[],"procedures":{},"checks":{},"accuracy":{"labeled":0,"correct":0,"defects":0,"caught":0,"false_alarms":0}}`. Arrays contain the records above and below. `mode` is `demo` or `inspection`. Optional cached Olostep entries in `part_notes` are keyed by part, e.g. `{"insulator":{"supplier":"example.com","excerpt":"Public catalog description","fetched_at":"2026-12-18T12:00:00Z"}}`. Render as text only; these are references, not verified stock or repair instructions.
- `POST /pipeline` with `{}` scans the local folder (or loads the sample batch when empty). Alternatively send `{"images":[{"name":"T-001.jpg","data":"<base64 JPEG bytes>"}]}` for a new inspection batch. Returns 202 `{"running":true}`. A second concurrent run returns 409. Existing field records are preserved for the same photo. Changing batches with active field work is refused.
- `POST /review` with `{"finding_id":"F-004","defect":"corrosion","severity":3}` → `{"finding_id":"F-004","needs_review":false}`. `none` dismisses; all other classifications create a pending order. The original model prediction remains the basis for evaluation.
- `GET /photo/{finding_id}` returns the inspection image. Example finding:
```json
{"id":"F-001","image":"sample.jpg","tower_id":"T-001","defect":"broken_insulator","severity":5,"confidence":0.94,"reason":"Broken disc","needs_review":false,"source":"demo","risk_score":97,"fix_by":"2026-12-19","risk_reason":"Severity 5/5; peak wind 57 km/h","weather":{"wind":22,"gusts":43,"temperature":3,"humidity":78,"ice_risk":false,"next_hour_gusts":57,"source":"demo"},"prediction":"broken_insulator","label":null}
```

New optional office fields:
- Findings carry `bounding_box`: null or normalized `[left,top,right,bottom]`
  (Grok only). For `defect: "unknown"` the dashboard returns null `severity`,
  `risk_score` and `fix_by` until human review. `accuracy` also includes `eligible`, `failed`, `coverage`,
  `accuracy`, `precision`, `recall`, `f1`, `false_negatives`, `classes`,
  `matrix` (actual rows, predicted columns), `per_class`. Undefined ratios
  are null. `orders` use the extended work-order shape.
- Dashboard `progress` contains `stage`, `completed`, `total`, `message`;
  final stage is `awaiting_approval`, `needs_review` or `complete` based on current work.
  `paid_enabled` indicates opt-in. `POST /pipeline` also accepts `{"sample":true}`
  for the labeled subset; add `"live":true` to explicitly authorize paid inspection.
  Cached results may be reused. Offline uploads go to review, not inference.
- Optional supplier references may also include `url`, `specifications` (list of
  strings) and `datasheet_url` (nullable); only trusted operator-configured URLs.
- `GET /grid?section=L01` (office only) removes one link from a simulated
  ten-node network. Omit `section` for the intact topology. Example fields:
  `{"sources":["T-003"],"links":[{"id":"L01","ends":["T-001","T-007"]}],"removed":"L01","isolated":["T-001"],"connected":false}`.
  `links` lists all modeled links including the removed one. This is connectivity
  only; not a load-flow study or authorization for switching.
