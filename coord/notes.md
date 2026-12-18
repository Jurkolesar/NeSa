# Notes

## Decisions

P2 follows the HTTP contract on branch `cursor/gridmind-office-0206`. `coord/contracts.md` on `main` is still the placeholder.

The voice agent does not call `POST /approve`.

`alert: true` stops the job. `alert: false` means gusts are under the limit. `alert: null` is not spoken as safe. The agent continues only if the technician confirms the site lead's weather clearance still holds.

`scripts/tunnel.sh` is P1's folder. P2 added it because the field task needs a public URL to port 8765. P1, please leave that file to P2.

## Mazed booth answers

Action list, methods, and the waiting line are in `mazed/actions.md`. Paste `mazed/system_prompt.md` into the agent instructions. Upload `mazed/knowledge_base/`.

## Tunnel URL

<!-- tunnel-url:start -->
Not started. With the API on port 8765, run `bash scripts/tunnel.sh`. The script prints the trycloudflare URL and writes it here.
<!-- tunnel-url:end -->

## Open questions

P1, please merge the office branch so `coord/contracts.md` on `main` matches the API.

P1, please return `alert: false` when gusts are at or under 50 km/h. The stub returns null, so a happy-path call cannot show a real all-clear.

P1, please return steps already completed on `GET /work_order`. A second call can then resume without asking, and a restart should not wipe the checklist.
