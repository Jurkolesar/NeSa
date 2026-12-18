# Elostirion workspace

## Done (checks recorded in LOG.md)
- Live workspace (P1 lead): isolate historic demo records and support office-managed resources. Scope: backend/storage.py, backend/resources.py, backend/main.py, coord/, backend/README.md. Check: clean start and persistence, no demo records on live routes.
- Inspections (P1 vision): bind uploads to registered towers and preserve findings. Scope: backend/jobs.py, backend/pipeline.py, scripts/run_pipeline.py, vision/. Check: repeat uploads do not create fake assets or replace work.
- Field (P1 field): use recorded resources for logistics, calls and reports. Scope: backend/field.py, backend/dispatcher.py, backend/reports.py. Check: no fictional technician, weather, stock, outages or locations.
- Office (P1 UI): replace simulated panels with operational views. Scope: web/app.js, web/office.html, web/resources.js. Check: accurate empty and populated states plus resource forms.
- Visual design (P1 lead): apply site styles to office and forms. Scope: web/style.css, web/office.css, web/landscape.js, web/overview.js. Check: responsive desktop/mobile visual review.
- Verification (independent QA): backend/test_live.py and browser exercises. Check: live upload, review, approval, restart and recorded field progress.
