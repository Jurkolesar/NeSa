# Mazed native actions

Setup guide for the Mazed UI. Base URL is the line in `coord/notes.md` under Tunnel URL, with no trailing slash. Local API is `http://127.0.0.1:8765` before the tunnel.

While any action runs, the agent says: "Checking that now."

POST bodies are JSON. Header: `Content-Type: application/json`. Do not send a browser `sec-fetch-site` header. The API answers 403 if that header is a cross-site value.

Do not add POST `/approve`. That button belongs to the office dashboard.

Path parameters go in the URL, not the JSON body.

## get_work_order

- Method: GET
- URL: `{BASE}/work_order/{id}`
- Parameters: `id` (string). Use the work order id from the call metadata.
- Waiting line: "Checking that now."
- Returns id, tower_id, defect, severity, procedure_id, technician_id, part, fix_by, status.

## get_tower

- Method: GET
- URL: `{BASE}/tower/{id}`
- Parameters: `id` (string). Use the tower id returned on the work order.
- Waiting line: "Checking that now."
- Returns name, lat, lon, age, section, and history.

## get_safety_checklist

- Method: GET
- URL: `{BASE}/safety_checklist/{work_order_id}`
- Parameters: `work_order_id` (string).
- Waiting line: "Checking that now."
- Returns checks with id, text, and passed. `passed` is null until logged.

## log_check

- Method: POST
- URL: `{BASE}/log_check`
- Parameters: `work_order_id` (string), `check_id` (string, `C1` `C2` or `C3`), `passed` (boolean).
- Waiting line: "Checking that now."
- Needs status `approved` or `in_progress`. A failed check moves the order to `handoff`.

## log_finding

- Method: POST
- URL: `{BASE}/log_finding`
- Parameters: `work_order_id` (string), `finding` (string), `false_alarm` (boolean).
- Waiting line: "Checking that now."
- Needs every safety check passed. `false_alarm: true` skips confirm_fix and sets status `false_alarm`.

## get_procedure

- Method: GET
- URL: `{BASE}/procedure/{id}/step/{n}`
- Parameters: `id` (string, from the work order), `n` (integer, first step is 1).
- Waiting line: "Checking that now."
- Returns procedure_id, step, total, and text. Speak `text` only.

## get_weather_alert

- Method: GET
- URL: `{BASE}/weather_alert/{tower_id}`
- Parameters: `tower_id` (string).
- Waiting line: "Checking that now."
- `alert: true` means stop and descend. `alert: false` means gusts are under the limit. `alert: null` means no forecast. Do not add `debug=true` on the normal action. That query exists only to force an alert in the weather test.

## handoff

- Method: POST
- URL: `{BASE}/handoff`
- Parameters: `work_order_id` (string), `who` (string, use `Duty engineer`), `reason` (string).
- Waiting line: "Checking that now."
- Records the request. It does not place a phone call. Status becomes `handoff`.

## confirm_fix

- Method: POST
- URL: `{BASE}/confirm_fix`
- Parameters: `work_order_id` (string), `parts` (list of strings), `steps_done` (list of integers). For P-01 that list is `[1, 2, 3]` and parts is `["insulator"]`.
- Waiting line: "Checking that now."
- Needs status `in_progress`, a finding already logged, and every procedure step in `steps_done`.

## close_work_order

- Method: POST
- URL: `{BASE}/close_work_order`
- Parameters: `work_order_id` (string).
- Waiting line: "Checking that now."
- Only after status `fixed` or `false_alarm`.

## call_transcript

- Method: POST
- URL: `{BASE}/call_transcript`
- Parameters: `work_order_id` (string), `transcript` (string).
- Waiting line: "Checking that now."
- Call this after close-out, and also after handoff or a weather stop. It files the report. It does not change the order status.
