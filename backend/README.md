# Elostirion office

Run from the repository root, Python 3.12:

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
uvicorn backend.main:app --host 127.0.0.1 --port 8765
```

Open `http://127.0.0.1:8765` for the project homepage. **Run demo** steps through
sample photos, weather scoring and a bundled repair plan. **Hear a call** plays
a scripted offline dispatcher negotiation. The booking is simulated in the
browser only; it never contacts Mazed or changes a work order. The presentation
and its exact list of public static files in `backend/access.py` need no login.

Choose **Open dashboard** or visit `http://127.0.0.1:8765/office.html` for Elostirion.
The office starts empty. **Add tower** with the actual section and coordinates,
then **Upload photos** for one tower at a time (up to 50 photos, 3 MiB total).
Only enable paid analysis for authorized images. Unclassified photos go to
**Inspections → Needs review**. Approve pending work in **Work orders**.
**Resources** registers technicians, future outage windows and actual available
stock. Only towers inside the local Bratislava basemap receive pins. Select any
tower to see its GPS coordinates and an optional external map link.
Mazed must dispatch a registered technician before logging work. **Field calls**
and **Reports** show the recorded outcomes. See [the HTTP contract](../coord/contracts.md).

An unconfigured office dashboard and API are limited to loopback. Do not tunnel that interface.
For Mazed set **distinct** random `OFFICE_API_KEY` and `FIELD_API_KEY` secrets
server-side. Use HTTPS. Dashboard: Basic username `office`, password the office
secret. Mazed: Bearer field secret only, injected by the tool host. It cannot
approve work or clear stops. Field tools request Open-Meteo; simulated calls
and debug readings are rejected. Unknown or high gusts latch a stop. Follow
[the field contract](../coord/contracts.md) to resume and recheck C3.
Procedure templates and risk heuristics require qualified human oversight.
Neither the templates nor an office approval authorize field work or switching.

`DATABASE_URL` selects PostgreSQL. Use a dedicated database with permission to
create tables; every server and CLI must use the same database. Vercel requires
it and both secrets. Without a URL, local SQLite in `backend/data/office.sqlite3`
persists across restarts. `ELO_DATA_DIR` selects another local workspace.
New records use `elo_live_state`, `elo_live_assets` and `elo_live_events`.
The previous `elo_state`, `elo_assets`, `elo_events` tables and legacy JSON
are untouched. They mix inspection data and simulated assignments. There is
no automatic migration: verify the source and location of any genuine photos
before resubmitting them. Coordinate a cutover with field staff first.
Back up the DB including photos, logs and transcripts as sensitive records.
SSE replays by event ID; the browser polls on disconnection. Web jobs run in
the accepting process, not a durable queue. For long batches or hosted request
limits split uploads into smaller batches or use `--publish` on a persistent
worker. A lost job expires after 15 minutes without progress; previous data remains visible.

## Inputs and results

- Copy `.env.example` to `.env` if absent and restrict its permissions. Set
  `XAI_API_KEY` and `ELO_ALLOW_PAID=1` for paid dashboard batches and field
  transcript topic selection. Set `XAI_MODEL` to a vision and structured-output
  capable model available on your account. Only recorded facts populate reports.
  No secrets belong in `web/` or Git.
- `python scripts/run_pipeline.py --publish --tower-id ID` submits JPEG, PNG
  or WebP from `data/images/` for a registered tower. `--live` also requires
  the paid environment settings above. Repeating an upload at that tower does
  not duplicate the finding or reset work. The dashboard never reads legacy JSON.
  Open-Meteo receives tower coordinates for forecasts. Authorized paid runs
  send photos and field report transcripts to xAI.
- For separate CLI evaluation, `data/images/labels.json` maps filenames to
  `broken_insulator`, `corrosion`, `birds_nest`, `missing_part`, or `none`.
  Offline fixtures and sample batches cannot be published.
- `python scripts/run_pipeline.py --sample --live` evaluates 30
  [InsPLAD images](../web/samples/CREDITS.txt) and can incur charges on cache
  misses. Without `--live`, missing predictions require review. Only `--demo`
  also skips external weather requests. The 25 component labels map
  `missing_cap` to `broken_insulator`, `rust` to `corrosion`, `bird_nest` to
  `birds_nest` and `good` to `none`. The five wide scenes lack condition
  labels. Accuracy is exact-class agreement on successful labeled predictions;
  caught/false-alarm counts measure binary detection before manual review.
  Failures are sent for review and excluded, as are all offline fixtures.
- The standalone CLI exports findings, orders, batch and accuracy JSON to `backend/data/`.
  Published runs keep exports under `backend/data/live/` and use the workspace cache.
  Standalone CLI runs use a separate file cache and `--live` alone opts into
  charges with a configured key.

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
`part_notes.json` (the selected reference is also saved to SQLite); record
the matching stock level, refresh the dashboard and
open a matching order to see **Supplier reference**. This does not change
stock, purchase parts or send grid data to Olostep. No browser route triggers
a scrape. Do not supply private URLs or secrets.

Offline tests: `python -m unittest backend.test_field backend.test_dispatch backend.test_live backend.test_reports backend.test_olostep vision.test_vision vision.test_pipeline vision.test_operational`.

Optional homepage check: with the local server running, install Playwright in
your development environment (`python -m pip install playwright`, then
`python -m playwright install chromium`) and run `python scripts/check_homepage.py`.
It exercises four viewport sizes without uploading photos or modifying orders.
