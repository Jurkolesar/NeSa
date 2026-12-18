# Elostirion office demo

Run from the repository root, Python 3.12:

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
python scripts/run_pipeline.py --demo --publish
uvicorn backend.main:app --host 127.0.0.1 --port 8765
```

Open `http://127.0.0.1:8765` for the project homepage. **Run demo** steps through
sample photos, weather scoring and a bundled repair plan. **Hear a call** plays
a scripted offline dispatcher negotiation. The booking is simulated in the
browser only; it never contacts Mazed or changes a work order. The presentation
and its exact list of public static files in `backend/access.py` need no login.

Choose **Open dashboard** or visit `http://127.0.0.1:8765/office.html` for Elostirion.
Select a pin or photo to see the evidence and risk
heuristic. Resolve uncertain cases under **Needs review**. Approve `WO-001` in
**Work orders**, then use **Field calls → Simulate WO-001** or connect Mazed
using [the HTTP examples](../coord/contracts.md). **Reports** shows the result.
Simulation sends real tool requests against the mock orders; do not run it
alongside a technician call on the same order.

An unconfigured office dashboard and API are limited to loopback. Do not tunnel that interface.
For Mazed set **distinct** random `OFFICE_API_KEY` and `FIELD_API_KEY` secrets
server-side. Use HTTPS. Dashboard: Basic username `office`, password the office
secret. Mazed: Bearer field secret only, injected by the tool host. It cannot
approve work or clear stops. Do not mix simulated and field calls on one order.
The simulation uses a separate synthetic field gust reading; actual field tools
request Open-Meteo. Unknown or high gusts latch a stop. Follow
[the field contract](../coord/contracts.md) to resume and recheck C3.
All procedures and N−1 connectivity checks are simulations requiring qualified
human oversight, never operational or switching authority.

`DATABASE_URL` selects PostgreSQL. Use a dedicated database with permission to
create tables; every server and CLI must use the same database. Vercel requires
it and both secrets. Without a URL, local SQLite in `backend/data/office.sqlite3`
persists across restarts. `ELO_DATA_DIR` selects another local workspace. On
first use only, local storage imports legacy batch/session files if present.
Back up the DB including photos, logs and transcripts as sensitive records.
SSE replays by event ID; the browser polls on disconnection. Web jobs run in
the accepting process, not a durable queue. For long batches or hosted request
limits use `--publish` on a persistent worker. A lost job expires after 15
minutes without progress; the previous batch remains visible.

## Inputs and results

- Copy `.env.example` to `.env` if absent and restrict its permissions. Set
  `XAI_API_KEY` and `ELO_ALLOW_PAID=1` for paid dashboard batches and field
  transcript topic selection. Set `XAI_MODEL` to a vision and structured-output
  capable model available on your account. Only recorded facts populate reports.
  No secrets belong in `web/` or Git.
- `python scripts/run_pipeline.py` scans `data/images/` for JPEG, PNG or WebP.
  Prefix filenames with a tower ID, e.g. `T-003_01.jpg`, or use the round-robin
  mock assignment. Optional `data/images/labels.json` maps filenames to
  `broken_insulator`, `corrosion`, `birds_nest`, `missing_part`, or `none`.
  An empty folder selects the offline demo. **Upload photos** runs a separate
  batch with mock tower assignments. Live processing sends photos and submitted
  transcripts to xAI; use only approved demo content.
- `python scripts/run_pipeline.py --sample --live --publish` evaluates 30
  [InsPLAD images](../web/samples/CREDITS.txt) and can incur charges on cache
  misses. Without `--live`, missing predictions require review. Only `--demo`
  also skips external weather requests. The 25 component labels map
  `missing_cap` to `broken_insulator`, `rust` to `corrosion`, `bird_nest` to
  `birds_nest` and `good` to `none`. The five wide scenes lack condition
  labels. Accuracy is exact-class agreement on successful labeled predictions;
  caught/false-alarm counts measure binary detection before manual review.
  Failures are sent for review and excluded, as are all offline fixtures.
- The CLI exports findings, orders, batch and accuracy JSON to `backend/data/`.
  Use `--publish` to update a running workspace and reuse its inference cache.
  Standalone CLI runs use a separate file cache and `--live` alone opts into
  charges with a configured key. Demo reruns preserve closed orders.

## Olostep

Set `OLOSTEP_API_KEY` in the server environment or ignored `.env`. The SDK is
installed by `backend/requirements.txt`. Operator-only commands:

```sh
python -m scripts.fetch_part --verify
python -m scripts.fetch_part --part insulator
```

Set `OLOSTEP_SUPPLIERS_JSON` to a JSON object keyed by part, each value
containing `url` and optionally `datasheet_url`, both approved public HTTPS
paths (no credentials, query or fragment). Each uncached page uses a billable
`POST https://api.olostep.com/v1/scrapes`. Verification requests `https://example.com`
and checks for a nonempty Markdown result. The second command accepts `insulator`,
`coating` or `fastener`. It caches quotes for 24 hours in PostgreSQL or local
`part_notes.json`; refresh the dashboard and
open a matching order to see **Supplier reference**. This does not change
stock, purchase parts or send grid data to Olostep. No browser route triggers
a scrape. Do not supply private URLs or secrets.

Offline tests: `python -m unittest backend.test_field backend.test_reports backend.test_olostep vision.test_vision vision.test_pipeline`.

Optional homepage check: with the local server running, install Playwright in
your development environment (`python -m pip install playwright`, then
`python -m playwright install chromium`) and run `python scripts/check_homepage.py`.
It exercises four viewport sizes without uploading photos or modifying orders.
