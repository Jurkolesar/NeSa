"""python scripts/run_pipeline.py [--demo | --sample | --publish --tower-id ID] [--live]."""

import argparse
import base64
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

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


def publish(folder, tower_id, live):
    from fastapi import HTTPException

    from backend.access import paid_enabled
    from backend.jobs import (
        MAX_BATCH_BYTES,
        Upload,
        inspect_batch,
        reserve,
        store_uploads,
    )
    from backend.storage import store

    if live and not paid_enabled():
        raise SystemExit("Paid publishing requires ELO_ALLOW_PAID=1 and XAI_API_KEY.")
    if store.demo or folder.resolve() == SAMPLES.resolve():
        raise SystemExit("Publishing requires an operational workspace and real photos.")
    paths = photos(folder) if folder.exists() else []
    if not 1 <= len(paths) <= 50:
        raise SystemExit("Select 1–50 images to publish.")
    if sum(path.stat().st_size for path in paths) > MAX_BATCH_BYTES:
        raise SystemExit("Batch exceeds 3 MiB.")
    uploads = [
        Upload(name=p.name, data=base64.b64encode(p.read_bytes()).decode("ascii")) for p in paths
    ]
    try:
        with TemporaryDirectory() as tmp:
            staged = Path(tmp)
            store_uploads(uploads, staged, operational=True)
            key = reserve(store, len(photos(staged)), tower_id)
            rows = inspect_batch(store, key, staged, demo=False, live=live)
    except HTTPException as exc:
        raise SystemExit(exc.detail) from None
    # Preserve closed orders and office reviews when exporting server state.
    return rows, store.read()["orders"]


def main():
    parser = argparse.ArgumentParser(description="Inspect data/images and rank pending work.")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--demo", action="store_true", help="Offline fixtures, no paid calls")
    modes.add_argument("--sample", action="store_true", help="Evaluate the bundled InsPLAD subset")
    parser.add_argument(
        "--live",
        action="store_true",
        help="Allow paid xAI inspections on cache misses (requires XAI_API_KEY)",
    )
    modes.add_argument(
        "--publish",
        action="store_true",
        help="Append data/images photos to the operational workspace",
    )
    parser.add_argument(
        "--tower-id", help="Registered tower for all photos (required with --publish)"
    )
    args = parser.parse_args()
    if args.publish != bool(args.tower_id):
        parser.error("Use --publish and --tower-id ID together")
    if args.demo and args.live:
        parser.error("--demo is offline; use --sample --live for paid evaluation")
    demo = args.demo or (
        not args.publish and not args.sample and (not FOLDER.exists() or not photos(FOLDER))
    )
    folder = SAMPLES if demo or args.sample else FOLDER
    if demo:
        print("Demo: sample predictions and weather, excluded from evaluation.", file=sys.stderr)
    if args.publish:
        rows, orders = publish(folder, args.tower_id, args.live)
    else:
        rows = run(
            folder,
            demo=demo,
            live=args.live,
            progress=progress,
            cache_get=cache_get,
            cache_put=cache_put,
        )
        orders = work_orders(rows)
    scores = accuracy(rows)
    output = DATA / "live" if args.publish else DATA
    save(output / "findings.json", rows)
    save(output / "orders.json", list(orders.values()))
    if not args.publish:
        # Operational photos belong to the store, never a legacy demo import.
        save(DATA / "batch.json", {"folder": str(folder), "findings": rows})
    save(output / "accuracy.json", scores)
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
            print(
                "Cache misses require manual review. --live enables paid inspection.",
                file=sys.stderr,
            )
            return 0
        print(
            "Inspection failed for some photos. Check XAI_API_KEY and XAI_MODEL; review manually.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
