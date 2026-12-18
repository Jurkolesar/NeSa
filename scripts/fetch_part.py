"""Verify Olostep or add a public supplier excerpt to matching work packs."""

import argparse
import fcntl
import json
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from backend.olostep_client import VERIFY_URL, evidence, scrape, supplier_urls
from backend.pipeline import DATA, PARTS, save


def fresh(note: dict, url: str) -> bool:
    if note.get("url") != url or not note.get("excerpt"):
        return False
    timestamp = datetime.fromisoformat(note["fetched_at"])
    return timedelta() <= datetime.now(UTC) - timestamp < timedelta(days=1)


def fetch(part: str) -> dict:
    """Serialize local operators; retain product evidence if the second call fails."""
    product, sheet = supplier_urls(part)
    if os.getenv("DATABASE_URL"):
        from backend.storage import store

        def persist_shared(note):
            # Merge only this part into the latest snapshot, never lock during a scrape.
            with store.edit() as state:
                state.setdefault("part_notes", {})[part] = note

        current = store.read().get("part_notes", {}).get(part, {})
        return refresh(part, product, sheet, current, persist_shared)

    cache = Path(os.getenv("ELO_DATA_DIR") or DATA, "part_notes.json")
    cache.parent.mkdir(parents=True, exist_ok=True)
    # save() replaces the JSON inode, so lock a separate, stable file.
    with cache.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        notes = json.loads(cache.read_text()) if cache.exists() else {}
        def persist_local(note):
            notes[part] = note
            save(cache, notes)

        note = refresh(part, product, sheet, notes.get(part, {}), persist_local)
        # Publish only the explicitly selected reference, never old cache files.
        from backend.storage import Store

        with Store(cache.parent, url="").edit() as state:
            state.setdefault("part_notes", {})[part] = note
        return note


def refresh(part, product, sheet, note, persist):
    if fresh(note, product) and note.get("datasheet_url") in (None, sheet):
        if note.get("datasheet_url") == sheet:
            return note
    else:
        page = scrape(product, part=part)
        excerpt, specs = evidence(page["markdown"])
        note = {
            "supplier": page["supplier"],
            "url": product,
            "datasheet_url": None,
            "specifications": specs,
            "excerpt": excerpt,
            "fetched_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        persist(note)
    if sheet:
        specs = []
        if sheet != product:
            _, specs = evidence(scrape(sheet, part=part)["markdown"])
        note = {**note, "datasheet_url": sheet,
                "specifications": note["specifications"] + [f"Datasheet: {line}" for line in specs]}
        persist(note)
    return note


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--verify", action="store_true", help="Make one billable example.com scrape")
    action.add_argument("--part", choices=sorted(part for _, part in PARTS.values() if part),
                        help="Fetch approved pages (up to two billable scrapes; cached for 24h)")
    args = parser.parse_args()
    try:
        if args.verify:
            result = scrape(VERIFY_URL)
            # The HTML title isn't necessarily included in the Markdown body.
            print(
                f"Verified POST /v1/scrapes: example.com returned {len(result['markdown'])} Markdown characters."
            )
            return
        note = fetch(args.part)
        print(f"{args.part} reference fetched {note['fetched_at']}. Refresh the dashboard to view it.")
    except Exception as exc:  # noqa: BLE001 - sanitize all failures at the CLI boundary
        # Provider and database exceptions can contain credentials or signed URLs.
        sys.exit(
            f"Olostep lookup failed ({type(exc).__name__}). Check configuration and provider status."
        )


if __name__ == "__main__":
    main()
