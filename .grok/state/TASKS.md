# Elostirion workspace

## Integrated and tested locally (P1)
- Lead: backend/access.py, main.py, calls.py, storage.py, dependency manifests, tests and integration. Verify demo isolation, call authorization, SDK dispatch and automatic notifications.
- Phone UI: web/worker.html, web/phone.js, web/phone.css, web/office.html. Verify person-scoped ringing, join, media cleanup and invitations.
- Proposals: backend/assignments.py, backend/test_assignments.py, web/assignments.js and .css. Verify voice cannot release work and deliberate approval dispatches exactly once.
- Close-up: backend/closeups.py, backend/reports.py, backend/test_closeups.py. Verify order-specific validated vision evidence in PDF and no authorization side effects.
- Weather: backend/forecast.py and backend/test_forecast.py. Verify next 30 minutes, fail-closed missing data.
- Video: backend/jobs.py, backend/pipeline.py, backend/video.py, backend/test_video.py. Verify demo-safe uploads and 1 fps up to 30 frames.

## Not verified live
- P1: external account validation for paid xAI and a camera conversation with connected Mazed workers. Scope: local configuration only. Check: live worker responds in the intended room and classified evidence appears in the PDF.

## Done (checks recorded in LOG.md)
- Live workspace (P1 lead): isolate historic demo records and support office-managed resources. Scope: backend/storage.py, backend/resources.py, backend/main.py, coord/, backend/README.md. Check: clean start and persistence, no demo records on live routes.
- Inspections (P1 vision): bind uploads to registered towers and preserve findings. Scope: backend/jobs.py, backend/pipeline.py, scripts/run_pipeline.py, vision/. Check: repeat uploads do not create fake assets or replace work.
- Field (P1 field): use recorded resources for logistics, calls and reports. Scope: backend/field.py, backend/dispatcher.py, backend/reports.py. Check: no fictional technician, weather, stock, outages or locations.
- Office (P1 UI): replace simulated panels with operational views. Scope: web/app.js, web/office.html, web/resources.js. Check: accurate empty and populated states plus resource forms.
- Visual design (P1 lead): apply site styles to office and forms. Scope: web/style.css, web/office.css, web/landscape.js, web/overview.js. Check: responsive desktop/mobile visual review.
- Verification (independent QA): backend/test_live.py and browser exercises. Check: live upload, review, approval, restart and recorded field progress.
