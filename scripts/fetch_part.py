"""Verify Olostep or add a public supplier excerpt to matching work packs."""

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx
from olostep.errors import Olostep_BaseError

from backend.olostep_client import scrape
from backend.pipeline import DATA, mock, save


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="Make one example.com scrape")
    parser.add_argument("--part", choices=mock["stock"])
    parser.add_argument("--url", help="Public HTTPS product page (no account or private links)")
    args = parser.parse_args()
    if (args.verify and (args.part or args.url)) or (
        not args.verify and not (args.part and args.url)
    ):
        parser.error("Use --verify or supply both --part and --url")
    try:
        result = scrape("https://example.com" if args.verify else args.url)
        if args.verify:
            # The HTML title isn't necessarily included in the Markdown body.
            print(
                f"Verified POST /v1/scrapes: example.com returned {len(result['markdown'])} Markdown characters."
            )
            return
        cache = Path(DATA, "part_notes.json")
        notes = json.loads(cache.read_text()) if cache.exists() else {}
        notes[args.part] = {
            "supplier": result["supplier"],
            "excerpt": " ".join(result["markdown"].split())[:650],
            "fetched_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        save(cache, notes)
        print(f"Updated {args.part} reference. Refresh the dashboard to view it.")
    except (Olostep_BaseError, httpx.HTTPError, RuntimeError, OSError, ValueError) as exc:
        # SDK exceptions may include raw responses or signed hosted URLs.
        sys.exit(
            f"Olostep lookup failed ({type(exc).__name__}). Check configuration and provider status."
        )


if __name__ == "__main__":
    main()
