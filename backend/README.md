# Elostirion office demo

Run from the repository root, Python 3.11:

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
python scripts/run_pipeline.py --demo
uvicorn backend.main:app --host 127.0.0.1 --port 8765
```

Open `http://127.0.0.1:8765`. Select a pin or photo to see the evidence and risk
heuristic. Resolve uncertain cases under **Needs review**. Approve `WO-001` in
**Work orders**, then use **Field calls → Simulate WO-001** or connect Mazed
using [the HTTP examples](../coord/contracts.md). **Reports** shows the result.
Simulation sends real tool requests against the mock orders; do not run it
alongside a technician call on the same order.

This is an unauthenticated, single-worker hackathon demo. Keep it on a trusted
machine. Never expose the dashboard, paid model calls, or approval endpoint on
a public tunnel. Provide P2 only the field routes behind a controlled gateway.
The approval is a workflow gate, not authentication. No switching, outage
booking, real dispatch or safety authorization occurs.

## Inputs and results

- Copy `.env.example` to `.env` if absent and restrict its permissions. Set
  `XAI_API_KEY` on the server for live Grok vision and transcript summarization;
  optionally override `XAI_MODEL`. No secrets belong in `web/` or Git.
- `python scripts/run_pipeline.py` scans `data/images/` for JPEG, PNG or WebP.
  Prefix filenames with a tower ID, e.g. `T-003_01.jpg`, or use the round-robin
  mock assignment. Optional `data/images/labels.json` maps filenames to
  `broken_insulator`, `corrosion`, `birds_nest`, `missing_part`, or `none`.
  An empty folder selects the offline demo. **Upload photos** runs a separate
  batch with mock tower assignments. Live processing sends photos and submitted
  transcripts to xAI; use only approved demo content.
- `python scripts/run_pipeline.py --sample` sends 30 [InsPLAD images](../web/samples/CREDITS.txt)
  for live evaluation, which can incur charges. The 25 component labels map
  `missing_cap` to `broken_insulator`, `rust` to `corrosion`, `bird_nest` to
  `birds_nest` and `good` to `none`. The five wide scenes lack condition
  labels. Accuracy is exact-class agreement on successful labeled predictions;
  caught/false-alarm counts measure binary detection before manual review.
  Failures are sent for review and excluded, as are all offline fixtures.
- The CLI writes `backend/data/findings.json`, `orders.json` and `batch.json`;
  start the server after the CLI. Dashboard uploads and scans refresh live.
  Field records, review decisions and events persist in `session.json` in the
  same ignored folder. A forecast failure is unknown, not a safety clearance.

## Olostep

Set `OLOSTEP_API_KEY` in the server environment or ignored `.env`. The SDK is
installed by `backend/requirements.txt`. Operator-only commands:

```sh
python -m scripts.fetch_part --verify
python -m scripts.fetch_part --part insulator --url "$PUBLIC_PRODUCT_URL"
```

Each invocation sends a synchronous, billable Bearer-authenticated
`POST https://api.olostep.com/v1/scrapes`. Verification requests `https://example.com`
and checks for a nonempty Markdown result. The second command accepts `insulator`,
`coating` or `fastener` and a public HTTPS product page. It caches a short
unverified excerpt in `backend/data/part_notes.json`; refresh the dashboard and
open a matching order to see **Supplier reference**. This does not change
stock, purchase parts or send grid data to Olostep. No browser route triggers
a scrape. Do not supply private URLs or secrets.

Offline tests: `python -m unittest backend.test_field backend.test_olostep vision.test_vision`.
