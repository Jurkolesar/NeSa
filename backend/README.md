# Elostirion office

Run from the repository root, Python 3.12:

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
ELO_WORKSPACE=operational uvicorn backend.main:app --host 127.0.0.1 --port 8765
```

Open `http://127.0.0.1:8765` for the project homepage. **Run demo** steps through
sample photos, weather scoring and a bundled repair plan. **Hear a call** plays
a scripted offline dispatcher negotiation. The booking is simulated in the
browser only; it never contacts Mazed or changes a work order. The presentation
and its exact list of public static files in `backend/access.py` need no login.

Choose **Open dashboard** or visit `http://127.0.0.1:8765/office.html` for Elostirion.
The operational office starts empty. Vercel defaults to `operational`; use the
command above locally and set the same `ELO_WORKSPACE` for CLI jobs. An unset
local server or explicit `ELO_WORKSPACE=demo` uses a separate rehearsal
workspace with 30 InsPLAD photos, WO-001 on T-001, two technicians, outages
and stock. To rehearse from scratch without deleting orders, point `ELO_DATA_DIR`
to a new local directory with `DATABASE_URL` unset.

In the operational workspace **Add tower** with the actual section and coordinates.
**Upload photos or video** takes one tower per batch: up to 50 photos or
one MP4, MOV or WebM, 3 MiB total. FFmpeg samples at seconds 0–29, at most
30 images. Identical frames can reuse the same inference.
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
and debug readings are rejected in operational mode. Unknown or high gusts latch a stop. Follow
[the field contract](../coord/contracts.md) to resume and recheck C3.
Procedure templates and risk heuristics require qualified human oversight.
Neither the templates nor an office approval authorize field work or switching.

`DATABASE_URL` selects PostgreSQL. Use a dedicated database with permission to
create tables; every server and CLI must use the same database. Vercel requires
it and both secrets. Without a URL, local SQLite in `backend/data/office.sqlite3`
persists across restarts. `ELO_DATA_DIR` selects another local workspace.
Operational records use `elo_live_state`, `elo_live_assets` and `elo_live_events`.
The demo uses `elo_state`, `elo_assets`, `elo_events`. There is
no automatic migration: verify the source and location of any genuine photos
before resubmitting them. Coordinate a cutover with field staff first.
Back up the DB including photos, logs and transcripts as sensitive records.
SSE replays by event ID; the browser polls on disconnection. Web jobs run in
the accepting process, not a durable queue. For long batches or hosted request
limits split uploads into smaller batches or use `--publish` on a persistent
worker. A lost job expires after 15 minutes without progress; previous data remains visible.

## Calls and mobile evidence

1. Set `LIVEKIT_URL`, `LIVEKIT_API_KEY` and `LIVEKIT_API_SECRET` on the server.
   Separately set `LIVEKIT_PUBLIC_URL` to the browser-reachable `wss://` signalling
   origin for the same project (no path, credentials or query). `ws://` is
   accepted only for localhost. Keep all secrets out of the browser and Git.
2. For the actual voice workers install `python -m pip install -r mazed/requirements.txt`
   and run `python mazed/run_all.py` in a second terminal with the same project,
   `MAZED_API_KEY`, `FIELD_API_KEY` and `GRIDMIND_API` pointing at the API.
   Registered names are `manager`, `dispatcher`, `field`.
3. Open **Field calls** in the office, enable sound, create a private invitation and
   open the link on the technician's phone over HTTPS. Keep the page in front.
   Reissuing a link revokes the previous one. The invitation lasts 30 minutes;
   `?person=TECH-01` alone grants no access. The manager answers in the office.
4. A batch with new Grok defects rings the manager. For a rehearsal use
   **Call manager**. Under **Work orders**, **Approve and call** approves
   the proposal and rings the selected technician. Accepting a call is not
   acceptance of the job: the dispatcher records the decision via `/dispatch`.
5. A field call publishes microphone and camera on acceptance. **Odoslať detail**
   submits one image for paid analysis on an approved active job. Reports include
   recorded evidence. Monitoring in the open office covers accepted work and
   30 minutes after a fixed/closed report. The separate Mazed watchdog monitors
   in-progress jobs. An advisory never clears a safety stop.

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

Offline tests: `python -m unittest discover -s backend` and
`python -m unittest vision.test_vision vision.test_pipeline vision.test_operational`.
With a fresh operational server running locally and Playwright Chromium installed,
run `python scripts/check_homepage.py` (set `ELO_TEST_PORT` if not using 8765).

Optional homepage check: with the local server running, install Playwright in
your development environment (`python -m pip install playwright`, then
`python -m playwright install chromium`) and run `python scripts/check_homepage.py`.
It exercises four viewport sizes without uploading photos or modifying orders.
