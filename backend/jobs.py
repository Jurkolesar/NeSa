"""Bounded batch processing. Only the short checkpoint writes take a DB lock."""

import base64
import json
import re
import tempfile
import time
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from fastapi import BackgroundTasks, HTTPException, Request
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from backend.access import paid_enabled
from backend.field import Text, guard
from backend.pipeline import (
    EXTENSIONS,
    FOLDER,
    SAMPLES,
    photos,
    run,
    save,
    towers,
    work_orders,
)
from vision.rank import rank


class Upload(BaseModel):
    name: Text
    data: str = Field(min_length=1, max_length=14_000_000)


class Inspection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    images: list[Upload] = Field(default_factory=list, max_length=50)
    sample: StrictBool = False
    live: StrictBool = False


def store_uploads(images, folder):
    if sum(len(item.data) for item in images) > 70_000_000:
        raise HTTPException(413, "Batch exceeds 50 MB")
    for index, image in enumerate(images):
        suffix = Path(image.name).suffix.lower()
        if suffix not in EXTENSIONS:
            raise HTTPException(422, "Use JPEG, PNG or WebP photos")
        try:
            raw = base64.b64decode(image.data, validate=True)
            with Image.open(BytesIO(raw), formats=["JPEG", "PNG", "WEBP"]) as photo:
                if photo.width * photo.height > 32_000_000:
                    raise ValueError("Oversized image")
                suffix = "." + photo.format.lower()
                photo.verify()
        except (ValueError, OSError, SyntaxError, Image.DecompressionBombError):
            raise HTTPException(422, f"Invalid or oversized image {index + 1}") from None
        prefix = re.match(r"^(T-\d{3})(?:\b|_)", Path(image.name).stem, re.IGNORECASE)
        tower = prefix[1].upper() if prefix else f"T-{index % 10 + 1:03}"
        if not 1 <= int(tower[2:]) <= 10:
            raise HTTPException(422, "Unknown tower prefix")
        (folder / f"{tower}_{index:03}{suffix}").write_bytes(raw)


def reserve(store, total):
    key = uuid4().hex
    with store.edit() as state:
        guard(not state["job"] or state["job"]["until"] < time.time(), "Inspection in progress")
        guard(
            all(o["status"] in {"pending", "closed"} for o in state["orders"].values()),
            "Finish active work before starting a new inspection",
        )
        state["job"] = {"id": key, "until": time.time() + 900}
        state["progress"] = {
            "stage": "uploaded",
            "completed": 0,
            "total": total,
            "message": "Batch received",
        }
        state.emit("pipeline", "Inspection started")
    return key


def inspect_batch(store, key, folder, demo, live, tmp=None):
    def progress(stage, completed, total, message):
        with store.edit() as state:
            guard(state["job"] and state["job"]["id"] == key, "Batch superseded")
            state["job"]["until"] = time.time() + 900
            state["progress"] = {
                "stage": stage,
                "completed": completed,
                "total": total,
                "message": message,
            }
            state.emit(stage, message)

    def cache_get(digest):
        hit = store.get("inspection:" + digest)
        return json.loads(hit) if hit else None

    def cache_put(digest, prediction):
        store.put("inspection:" + digest, json.dumps(prediction).encode())

    try:
        rows = run(
            folder,
            demo=demo,
            live=live,
            progress=progress,
            cache_get=cache_get,
            cache_put=cache_put,
        )
        for row in rows:
            store.put("photo:" + row["id"], (folder / row["image"]).read_bytes())
        with store.edit() as state:
            guard(state["job"] and state["job"]["id"] == key, "Batch superseded")
            for row in rows:
                review = state["reviews"].get(row["id"])
                if review:
                    row.update(review)
                    row.update(rank(row, towers[row["tower_id"]], row["weather"]))
            # Camera reports are independent of the drone batch, including
            # reports received while provider calls were in flight.
            camera = [r for r in state["findings"] if r["source"] == "field_agent"]
            orders = work_orders(rows + camera)
            orders.update(
                {oid: o for oid, o in state["orders"].items() if o["status"] != "pending"}
            )
            state.update(
                findings=rows + camera,
                orders=orders,
                job=None,
                mode="demo" if demo else "inspection",
            )
            if any(r["weather"]["source"] == "unavailable" for r in rows):
                state.emit(
                    "fallback", "Forecast unavailable for some towers · verify weather manually"
                )
            message = f"Inspection complete · {len(rows)} photos"
            state["progress"] = {
                "stage": "awaiting_approval",
                "completed": len(rows),
                "total": len(rows),
                "message": message,
            }
            state.emit("pipeline", message)
        if not store.url:
            save(store.folder / "findings.json", rows)
            save(store.folder / "orders.json", list(orders.values()))
        return rows
    finally:
        if tmp:
            tmp.cleanup()
        with store.edit() as state:
            if state["job"] and state["job"]["id"] == key:
                state["job"] = None
                message = "Inspection failed · previous batch retained"
                state["progress"].update(stage="failed", message=message)
                state.emit("pipeline", message)


def pipeline(request: Request, body: Inspection, tasks: BackgroundTasks):
    if body.live and not paid_enabled():
        raise HTTPException(403, "Paid inference is disabled")
    if body.images and body.sample:
        raise HTTPException(422, "Choose one photo source")
    tmp = None
    try:
        if body.images:
            tmp = tempfile.TemporaryDirectory(prefix="elostirion-")
            folder = Path(tmp.name)
            store_uploads(body.images, folder)
        else:
            folder = SAMPLES if body.sample or not FOLDER.exists() or not photos(FOLDER) else FOLDER
        demo = folder == SAMPLES and not body.sample
        if demo and body.live:
            raise HTTPException(422, "Server folder is empty; select labeled samples instead")
        total = len(photos(folder))
        if not 1 <= total <= 50:
            raise HTTPException(422, "Select 1–50 images")
        store = request.app.state.store
        key = reserve(store, total)
        tasks.add_task(inspect_batch, store, key, folder, demo, body.live, tmp)
    except (HTTPException, OSError):
        if tmp:
            tmp.cleanup()
        raise
    return {"running": True}
