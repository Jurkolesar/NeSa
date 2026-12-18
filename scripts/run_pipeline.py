"""python scripts/run_pipeline.py [--demo | --sample] [--live] [--publish]."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.pipeline import (
    DATA,
    FOLDER,
    SAMPLES,
    accuracy,
    photos,
    run,
    save,
    work_orders,
)


def cache_get(key):
    try:
        return json.loads((DATA / "inspection-cache" / f"{key}.json").read_text())
    except (OSError, ValueError):
        return None


def cache_put(key, result):
    save(DATA / "inspection-cache" / f"{key}.json", result)


def progress(stage, completed, total, message):
    print(f"{stage} {completed}/{total} · {message}", file=sys.stderr, flush=True)


def publish(folder, demo, live):
    from fastapi import HTTPException

    from backend.access import paid_enabled
    from backend.jobs import inspect_batch, reserve
    from backend.storage import store

    if live and not paid_enabled():
        raise SystemExit("Paid publishing requires ELO_ALLOW_PAID=1 and XAI_API_KEY.")
    if live and demo:
        raise SystemExit("No local photos. Use --sample --live --publish for paid evaluation.")
    total = len(photos(folder))
    if not 1 <= total <= 50:
        raise SystemExit("Select 1–50 images to publish.")
    try:
        key = reserve(store, total)
        rows = inspect_batch(store, key, folder, demo, live)
    except HTTPException as exc:
        raise SystemExit(exc.detail) from None
    # Preserve closed orders and office reviews when exporting server state.
    return rows, store.read()["orders"]


def main():
    parser = argparse.ArgumentParser(description="Inspect data/images and rank pending work.")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--demo", action="store_true", help="Offline fixtures, no paid calls")
    modes.add_argument(
        "--sample", action="store_true", help="Evaluate the bundled InsPLAD subset"
    )
    parser.add_argument("--live", action="store_true",
                        help="Allow paid xAI inspections on cache misses (requires XAI_API_KEY)")
    parser.add_argument("--publish", action="store_true",
                        help="Run in the configured dashboard workspace using its shared cache")
    args = parser.parse_args()
    if args.demo and args.live:
        parser.error("--demo is offline; use --sample --live for paid evaluation")
    demo = args.demo or (not args.sample and (not FOLDER.exists() or not photos(FOLDER)))
    folder = SAMPLES if demo or args.sample else FOLDER
    if demo:
        print("Demo: sample predictions and weather, excluded from evaluation.", file=sys.stderr)
    if args.publish:
        rows, orders = publish(folder, demo, args.live)
    else:
        rows = run(folder, demo=demo, live=args.live, progress=progress,
                   cache_get=cache_get, cache_put=cache_put)
        orders = work_orders(rows)
    scores = accuracy(rows)
    save(DATA / "findings.json", rows)
    save(DATA / "orders.json", list(orders.values()))
    save(DATA / "batch.json", {"folder": str(folder), "findings": rows})
    save(DATA / "accuracy.json", scores)
    print(
        json.dumps(
            {
                "photos": len(rows),
                "needs_review": sum(r["needs_review"] for r in rows),
                "pending": sum(order["status"] == "pending" for order in orders.values()),
                "accuracy": scores,
            },
            indent=2,
        )
    )
    if any(r["source"] == "error" for r in rows):
        if not args.live:
            print("Cache misses require manual review. --live enables paid inspection.", file=sys.stderr)
            return 0
        print(
            "Inspection failed for some photos. Check XAI_API_KEY and XAI_MODEL; review manually.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
