# Elostirion · P1 HTTP contract for Mazed

Single workspace per process, JSON in/out, timestamps ISO 8601 UTC. Run
`uvicorn backend.main:app --port 8765` from the repo root. Examples below
illustrate response shapes. Use actual IDs from `/dashboard` in operational mode.
Office must approve before dispatch, and a registered
technician must accept before recording work. No record authorizes field work or switching.

## Demo workspace guarantee (agreed for the hackathon)

The Mazed agents, the demo script and the video depend on the demo workspace. Any
change to storage, modes or seeding must keep it working:

- The demo workspace stays the default for local runs and for the video: towers
  T-001 to T-010, technicians TECH-01 Martin Horváth and TECH-02 Eva Nováková,
  outage windows OUT-1 to OUT-3, the current stock, the 30 sample findings and
  their work orders, including WO-001 on T-001 with procedure P-01.
- For local rehearsals the operational workspace is opt-in. The hosted website
  uses operational storage unless explicitly configured for a demo. Switching
  modes never deletes the demo workspace.
- Field routes, their JSON shapes, the field Bearer key, and the field view of
  `GET /dashboard` (`findings`, `orders`, `towers`) stay as documented below.
- Order IDs keep following finding IDs (F-001 → WO-001).

`ELO_WORKSPACE=operational` selects the isolated operational store locally.
In the demo workspace new uploads append to the demo and do not replace
the original orders. Demo resources are fixed, not editable.

## LiveKit calls and office decisions

- Office or field Bearer `POST /calls` accepts
  `{"kind":"manager","person_id":"MANAGER","work_order_id":null}` (person defaults
  to MANAGER), `{"kind":"dispatch","work_order_id":"WO-001","person_id":"TECH-01"}`
  or `{"kind":"field","work_order_id":"WO-001","person_id":"TECH-01"}`.
  `kind:"weather"` uses the field agent for an assigned technician. Dispatch
  requires office approval. `agent_name` is server-selected: manager, dispatcher,
  field, field respectively. Room and agent job metadata are exactly
  `{"call_id":"...","kind":"dispatch","work_order_id":"WO-001","person_id":"TECH-01"}`.
  Success returns those four fields plus `room`, `agent_name`, `caller_name`,
  `expires_at` (UTC). `incoming_call` SSE has those fields at top level in
  addition to normal event fields. `Idempotency-Key` supported. No provider
  configuration → 503, provider failure → 502, neither rings a client.
- Office `POST /worker_access` with `{"person_id":"TECH-01"}` returns
  `{"token":"...","expires_at":"..."}` for that technician only, for 30 minutes.
  Open `/worker.html?person=TECH-01#token=...` on HTTPS; fragment cleared on
  arrival. Worker uses `Authorization: Worker <token>` for `GET /events`
  (only matching, unexpired incoming_call events), `GET /call_token?call_id=...`
  and `POST /closeup` for that technician only. Office Basic can join MANAGER only.
  Token response: `{"url":"wss://...","token":"...","room":"...","person_id":"..."}`.
  URL is the separately configured public signalling endpoint `LIVEKIT_PUBLIC_URL`,
  never the administrative connection string. JWT is short-lived and room-scoped.
  `GET /events?once=true` returns a finite SSE page for polling. No secret in query strings.
- Field Bearer `POST /propose_assignment` takes
  `{"work_order_id":"WO-001","technician_id":"TECH-01","reason":"Nearby"}`.
  Reason optional. Returns `{"proposal_id":"...","work_order_id":"WO-001","technician_id":"TECH-01","reason":"Nearby","status":"pending"}`.
  Office `/dashboard` adds `proposals` (array; approved proposals may have `call_id`),
  `closeups` (array of saved evidence), `demo` (boolean), `calls_enabled` (boolean).
  Office only `POST /approve_assignment` with `{"proposal_id":"..."}` atomically
  approves and assigns, returns the proposal with `status:"approved"`. The
  server then places one dispatch call to that technician. `POST /approve` does
  the same for the technician already on the order. An operational order with
  no technician is assigned the pending proposal, or else the first registered
  technician, and that person is rung. The returned body adds `technician_id`
  and, when the ring was placed, `call_id`. A decline still returns
  `next_technician_id` and the server rings that person. In the demo roster
  TECH-01 is Martin Horváth and TECH-02 is Eva Nováková. Acceptance still goes
  through `/dispatch`. When a proposal was approved, only the selected
  technician can respond first. The dashboard may also post `/calls`; an active
  ring for the same person and order is reused. LiveKit being down does not
  undo the approval or the decline. No implicit approval by the agent.
- Field Bearer or matching worker `POST /closeup` takes
  `{"work_order_id":"WO-001","image":"<base64 JPEG/PNG/WebP>","call_id":"..."}`.
  `call_id` optional only for field Bearer. A worker must have a matching field
  call. Requires approved, active work. Response
  `{"work_order_id":"WO-001","closeup_id":"...","timestamp":"...","confirms_defect":true,"observation":"...","recommended_step":1,"confidence":0.91,"needs_review":false}`.
  `confirms_defect` and `recommended_step` may be null. Report includes
  `closeups` with these entries; office `GET /closeups/{closeup_id}` serves the
  stored photo. No automatic step completion, clearance or switching instruction.
- Field Bearer or office `GET /weather_forecast/T-001` returns
  `{"tower_id":"T-001","source":"open-meteo","alert":false,"forecast":[{"time":"...Z","wind_gusts_10m":27.0,"precipitation":0.0}]}`.
  Next two 15-minute marks within 30 minutes, km/h and mm; >50 km/h or
  precipitation >0 triggers an advisory. Missing data: source `unavailable`,
  alert null, empty forecast. No replacement for `/weather_alert` safety checks.
  While open, the office checks accepted, active work every minute and continues
  for 30 minutes after a fixed/closed report (crew departure) via office-only
  `POST /weather_watch` with `{"work_order_id":"WO-001"}`. Returns the same
  shape as `/weather_forecast`. A new advisory triggers one weather call for
  that technician; missing forecasts never reset an advisory or clear a stop.
  Post-report weather calls cannot reopen a job or attach new repair evidence.
- Completed inspections with new defects trigger one manager call per batch.
  Office `POST /pipeline` also accepts `{"tower_id":"T-001","video":{"name":"flight.mp4","data":"<base64>"},"live":false}`
  instead of images. Up to 30 frames, one per second from the start; `frame_time`
  in seconds on each finding. Same paid opt-in, 3 MiB request media limit.

### Compatibility with field workers on main

`POST /propose_assignment` also accepts the manager's `finding_id,person_id`
format documented below. Both formats feed the same office approval panel.
Only pending orders are actionable; replacements invalidate previous decisions.
`POST /closeup` also accepts the field agent's JPEG `image_base64` request
and returns its comparison fields below. For approved active jobs with paid
analysis the same order-bound analysis and evidence storage apply to both
clients. Unapproved diagnostic comparisons do not create evidence or clear work.
The field forecast retains `current`, `next_30_min`, `warning`; the office
uses the two timestamped forecast slots above. The watchdog's weather request
format remains supported alongside explicit calls.

## Project website

`GET /` serves the standalone Elostirion demonstration. Only the page and its
explicitly listed static presentation assets (including three public InsPLAD
examples) are available without office credentials. The demo never calls an
API. `GET /office.html` serves the manager dashboard. Signed-in technicians
using this legacy entry point are redirected to `GET /technician.html`, their
separate work page. Both pages require the existing office or crew session.
An office user opening `/technician.html` can choose a roster member or open
`/technician.html?as=TECH-01` directly. The selection belongs to that tab's URL.
`GET /technician_roster` returns `{"role":"manager","technicians":[{"id":"TECH-01","name":"Martin Horváth"}]}`.
For a technician login `role` is `technician` and only that login is listed.
The roster is not public or available with field or invitation credentials.
Office sessions and the unconfigured loopback demo can request the existing
technician scope with `X-View-As` or `?as=` (event stream). Invalid technician
selections are refused, never treated as manager access. Crew credentials
remain restricted to their own identity. No change to field authentication.
`/theme.js` and `/theme.css` are public presentation assets. The color preference
is stored in the browser only and does not change a workspace or user record.
`/assets/corridor.webp`, `/assets/clouds.webp`, `/assets/pylons.webp`,
`/assets/wind.webp` and `/assets/transmission.webp` are static homepage
artwork. They contain no operational imagery or data.
`/favicon.ico`, `/favicon.svg`, `/apple-touch-icon.png` and
`/assets/elostirion-preview.jpg` are public, read-only branding files for
browser tabs, bookmarks and link previews.
For browser navigation to `/office.html`, the HTTP Basic 401 challenge includes
an HTML help page if sign-in is cancelled. API errors remain JSON.

## Browser calls (office only)

The office rings a person; a Mazed agent joins a LiveKit room; the person
answers on `/worker.html` (private invitation) or the manager dashboard. LiveKit secrets stay on the
server.

- `GET /people` → `{"people":[{"id":"TECH-01","name":"Martin Horváth"},…,{"id":"MANAGER","name":"Operations manager"}]}`
- `POST /ring` `{"kind":"dispatch|field|manager","person_id":"TECH-01","work_order_id":"WO-001","reason":"…"}`
  → the call record `{"id":"CALL-…","room":"elo-dispatch-call-…","kind","caller","person_id","person_name","work_order_id","tower_id","reason","status":"ringing","timestamp"}`.
  Agents: dispatch → `dispatcher`, field → `field`, manager → `manager`. Room and
  dispatch metadata: `{"kind","person_id","work_order_id","reason","call_id"}`.
  `dispatch` and `field` need a work order.
- `GET /ringing?person=TECH-01` → `{"call": record or null}`. A pending weather
  request from `POST /calls` rings that technician with the field agent and
  `kind: "weather"`.
- `POST /answer` `{"call_id":"CALL-…","accept":true}` → `{"status":"answered","url":"wss://…","token":"…","room":"…"}`
  (30-minute token for that room only). `accept:false` → `{"status":"declined"}`.
  409 if the call is no longer ringing.

## Integration update · field and office separation

- Field tools use `Authorization: Bearer <FIELD_API_KEY>` over HTTPS. Configure
  this as a **secret header** in Mazed; never put it in prompts or arguments.
  Missing/wrong credentials: 401. Field credentials cannot use office routes
  (403), including `/approve`, `/clear_stop`, `/pipeline`, `/events`,
  `/review`, `/photo`, `/reports` and `/grid`. Office uses HTTP Basic user
  `office` with `OFFICE_API_KEY` as password. Use distinct values. The unconfigured
  office is loopback-only. Never tunnel it. `X-Demo-Call: 1` is refused in live mode.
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
  or cached supplier reference in place of null. No supplier calls. A missing
  stock count returns 409; do not infer a shortage.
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

`GET /weather_alert/T-001` (`?debug=true` is refused with 403 in live mode)
```json
{"tower_id":"T-001","alert":true,"gusts_kmh":57.0,"reason":"Forecast gusts exceed 50 km/h","source":"open-meteo"}
```
Next-hour gusts > 50 km/h trigger an alert. If unavailable,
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

These routes are on the field allowlist. They do not approve work or clear a
stop. Sample ids below show the shape only.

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
Anything that is not a JPEG is 422. Unclassified frames are not stored. `what_to_do` is
the procedure steps. Without a classified close-up, `safe_to_proceed` is false.
With paid classification it is true only when the close-up defect matches the
drone defect, review is not required, and confidence is at least 0.6.

Field Bearer `POST /calls` with `kind:"weather"` records a weather call.
When configured, the backend creates the `weather-{work_order_id}` room
and rings the browser. The Mazed watchdog dispatches its own field agent
to the room. Office-triggered weather calls use explicit server dispatch.
Weather and legacy ring metadata can include the warning `reason`.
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

### Workspace modes

`ELO_WORKSPACE` selects the workspace: `demo` or `operational`. If unset, Vercel
selects `operational` and local rehearsal servers retain `demo`. The dashboard,
worker phone and field API on a server always use the same workspace, including
technicians, assignment proposals, weather and calls. Explicit `demo` is for
isolated rehearsals only. Each mode has its own tables (`elo_*` for demo, `elo_live_*` for
operational), so switching never deletes or overwrites the other. Any other value
stops the server at startup. The office `GET /dashboard` includes
`workspace: "demo"|"operational"`, and the dashboard header shows it. The demo
workspace keeps everything in "Demo workspace guarantee". The operational
workspace is described below.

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

### Written chief technician

Office-only `POST /chief` with `{"message":"Order the insulator"}`. Not a field
tool and not on the voice allowlist. The model call, when paid Grok is on,
returns one action. Python checks the work order, technician, part and outage
against the live workspace before any write. The model text never approves,
never invents a tower, person, stock count or window, and never becomes the
write by itself.

Actions: `reply`, `propose`, `ring`, `reserve`, `order_part`, `book`.
`propose` records the same pending assignment as `POST /propose_assignment`.
`ring` places one existing dispatch call, only for an approved order's assigned
technician, and only when the message asks to call that person. `reserve` and
`book` require an approved or in-progress order and a recorded stock count or
a listed window. `order_part` records the same `purchase_requests` entry as
`POST /purchase_request` (`PR-00N`, status `requested`). It may do so on a
pending order. It does not decrement stock and it does not approve the climb.
The part must be the order's own part, or a part whose count is already
recorded. Unrecorded stock stays unrecorded. Parts are `insulator`, `coating`
and `fastener`. One request per order.

Success: `{"reply":"...","action":"order_part","call_id":null,"messages":[{"role":"office","text":"...","at":"...","action":null}]}`.
`call_id` is set only when a dispatch call was placed. `messages` is also on
office `GET /dashboard` as `chief` (last 40). Without paid Grok the route only
reads the board and writes no order, proposal, reservation or call. A model
failure writes nothing except that refusal. Field Bearer receives 403.

### Technician session

Mock accounts only. `CREW_PASSWORD` is the shared technician password and must
not equal `OFFICE_API_KEY`. The rehearsal value shown on the sign-in page is
`linework`. Basic username is the roster id (`TECH-01`, `TECH-02`). That
session is not the office user.

- It can `GET /dashboard`, `/events`, `/call_token`, `/photo/{finding_id}` for
  its own finding, and `/live_watch/{work_order_id}` for its own order.
- It can `POST /calls` only with `kind:"field"` and its own `person_id`, and
  `POST /live_frame` for its own active field call.
- `POST /approve`, `/chief`, `/review`, resource registration and every other
  office or field write returns 403. A technician cannot approve from a frame.
- `GET /dashboard` for that session is
  `{"role":"technician","person_id":"TECH-01","name":"...","orders":[],"towers":[],"place":null,"watch":null,"calls_enabled":false,"paid_enabled":false,"workspace":"operational","demo":false,"events":[]}`.
  `orders` are only rows whose `technician_id` is that person. `place` is the
  in-progress order, or else the approved order. `place.tower` copies `id`,
  `name`, `section`, `lat` and `lon` from the stored tower when those fields
  exist. A missing tower stays null. No tower, coordinate, finding or order is
  created for the sake of the screen.
- Office `GET /dashboard` adds `"role":"manager"` and `"watches"`, the latest
  sample per field call. The field Bearer view stays `orders`, `findings` and
  `towers` only.

### Live line samples

`POST /live_frame` with `{"work_order_id":"WO-1","call_id":"...","image":"<base64 JPEG>"}`
is for the technician session, a worker invitation, or the field Bearer while
a matching `kind:"field"` call is ringing. Office Basic is refused with 401,
the same as the other field posts. The same gates as a close-up apply:
approved active order, assigned technician, no simulation, and in the
operational workspace a recorded dispatch acceptance.

Grok classifies one still into `broken_insulator`, `corrosion`, `birds_nest`,
`missing_part`, `not_visible` or `unclear`. The office stores only the latest
watch for that call, emits `live_watch`, and does not write a close-up, a
stock count, an approval, or an order change. The same JPEG, or another sample
sooner than 8 seconds, returns the previous watch with `"fresh":false` and
does not call Grok. A new sample returns `"fresh":true` plus the public watch:
`call_id`, `work_order_id`, `person_id`, `defect`, `observation`, `confidence`,
`needs_review`, `confirms_defect`, `at`.

`GET /live_watch/{work_order_id}` returns `{"work_order_id":"...","watch":null}`
until a sample exists. The field agent reads it with `read_live_watch` and may
post samples from the published camera. The phone also samples its own camera
every few seconds during a field call. Neither path analyzes every frame.
Without paid Grok a new sample returns 503 and invents no defect.

The sample responses below illustrate shapes only. Demo-only behaviors are
available for isolated local tests, not in the operational dashboard.

- `GET /dashboard` → `{"mode":"inspection","running":false,"grok":false,"towers":[],"findings":[],"orders":[],"reports":[],"events":[],"stock":{},"outages":[],"part_notes":{},"technicians":[],"procedures":{},"checks":{},"accuracy":{"labeled":0,"correct":0,"defects":0,"caught":0,"false_alarms":0}}`. Optional cached Olostep entries in `part_notes` are keyed by part. Render as text only; these are references, not verified stock or repair instructions.
- `POST /pipeline` takes `{"tower_id":"T-001","images":[{"name":"frame.jpg","data":"<base64 JPEG bytes>"}],"live":false}` for a registered tower. Returns 202 `{"running":true}`. A second concurrent run returns 409. Repeated photo bytes at the same tower preserve reviewed findings and orders.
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
  `paid_enabled` indicates server opt-in. Set `"live":true` to explicitly authorize paid inspection.
  Cached results may be reused. Offline uploads go to review, not inference.
- Optional supplier references may also include `url`, `specifications` (list of
  strings) and `datasheet_url` (nullable); only trusted operator-configured URLs.
- `GET /grid` returns 404 in live mode: no topology is assumed from tower locations.

## Demo settings (P2, 18 Dec)

- `ELO_SAFETY_CHECKS=off` skips the spoken safety checklist: the finding and step
  gates no longer require C1–C3, the field agent does not ask them, and every
  report lists "Spoken safety checklist skipped (demo setting)". Default is on.
- `DISPATCH_DELAY_S` (default 15): seconds between a manager decision and the
  dispatcher call. `POST /manager_assign` (field key) assigns on the manager's
  spoken, confirmed decision.
- Close-up evidence adds `location` (≤120 chars, position only). Procedures P-01..P-03
  keep three steps; their wording is now concrete.
