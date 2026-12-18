"""Bounded batch processing. Only the short checkpoint writes take a DB lock."""

import base64
import json
import re
import tempfile
import time
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from fastapi import BackgroundTasks, HTTPException, Request
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from backend.access import paid_enabled
from backend.calls import Call, start_call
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
from backend.video import extract_frames

MAX_BATCH_BYTES = 3 * 1024 * 1024


class Upload(BaseModel):
    name: Text
    data: str = Field(min_length=1, max_length=14_000_000)


class Inspection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tower_id: Text | None = None
    images: list[Upload] = Field(default_factory=list, max_length=50)
    video: Upload | None = None
    sample: StrictBool = False
    live: StrictBool = False


def store_uploads(images, folder, *, operational=False):
    if sum(len(item.data) for item in images) > 70_000_000:
        raise HTTPException(413, "Batch exceeds 50 MB")
    size = 0
    seen = set()
    for index, image in enumerate(images):
        suffix = Path(image.name).suffix.lower()
        if suffix not in EXTENSIONS:
            raise HTTPException(422, "Use JPEG, PNG or WebP photos")
        try:
            raw = base64.b64decode(image.data, validate=True)
            size += len(raw)
            if operational and size > MAX_BATCH_BYTES:
                raise HTTPException(413, "Batch exceeds 3 MiB")
            with Image.open(BytesIO(raw), formats=["JPEG", "PNG", "WEBP"]) as photo:
                if photo.width * photo.height > 32_000_000:
                    raise ValueError("Oversized image")
                suffix = "." + photo.format.lower()
                photo.verify()
        except (ValueError, OSError, SyntaxError, Image.DecompressionBombError):
            raise HTTPException(422, f"Invalid or oversized image {index + 1}") from None
        if operational:
            digest = sha256(raw).digest()
            if digest not in seen:
                (folder / f"{index:03}{suffix}").write_bytes(raw)
                seen.add(digest)
            continue
        prefix = re.match(r"^(T-\d{3})(?:\b|_)", Path(image.name).stem, re.IGNORECASE)
        tower = prefix[1].upper() if prefix else f"T-{index % 10 + 1:03}"
        if not 1 <= int(tower[2:]) <= 10:
            raise HTTPException(422, "Unknown tower prefix")
        (folder / f"{tower}_{index:03}{suffix}").write_bytes(raw)


def reserve(store, total, tower_id=None):
    key = uuid4().hex
    with store.edit() as state:
        guard(not state["job"] or state["job"]["until"] < time.time(), "Inspection in progress")
        if store.demo:
            if tower_id is not None and tower_id not in towers:
                raise HTTPException(404, "Unknown tower")
            guard(
                all(o["status"] in {"pending", "closed"} for o in state["orders"].values()),
                "Finish active work before starting a new inspection",
            )
        else:
            guard(state.get("operational"), "Operational workspace required")
            if tower_id not in state["towers"]:
                raise HTTPException(404, "Unknown tower")
        state["job"] = {"id": key, "until": time.time() + 900, "tower_id": tower_id}
        state["progress"] = {
            "stage": "uploaded",
            "completed": 0,
            "total": total,
            "message": "Batch received",
        }
        state.emit("pipeline", "Inspection started")
    return key


def append_batch(state, rows):
    """Retain prior work, including reviews and camera reports received mid-run."""
    findings = {row["id"]: row for row in state["findings"]}
    notify_manager = False
    for index, row in enumerate(rows):
        prior = findings.get(row["id"])
        # Retry failed inference only until a human or the model has classified it.
        retry = prior and prior["source"] == "error" and prior["needs_review"]
        if prior and not (retry and row["source"] == "grok"):
            rows[index] = prior
        else:
            findings[row["id"]] = row
            if row["source"] == "grok" and row["defect"] not in ("none", "unknown"):
                notify_manager = True
    state["findings"] = list(findings.values())
    for oid, order in work_orders(rows, operational=bool(state.get("operational"))).items():
        state["orders"].setdefault(oid, order)
    return notify_manager


def inspect_batch(store, key, folder, demo, live, tmp=None, clip_digest=None):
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
        state = store.read()
        guard(state["job"] and state["job"]["id"] == key, "Batch superseded")
        tower_id = state["job"]["tower_id"]
        catalog = towers if store.demo else state["towers"]
        tower = catalog[tower_id] if tower_id else None
        existing = {row["id"]: row for row in state["findings"]}
        rows = run(
            folder,
            demo=demo,
            live=live,
            progress=progress,
            cache_get=cache_get,
            cache_put=cache_put,
            registered_tower=tower,
            existing=existing,
            fixture_weather=store.demo,
            clip_digest=clip_digest,
        )
        for row in rows:
            store.put("photo:" + row["id"], (folder / row["image"]).read_bytes())
        with store.edit() as state:
            guard(state["job"] and state["job"]["id"] == key, "Batch superseded")
            notify_manager = append_batch(state, rows)
            state.update(job=None, mode="demo" if store.demo else "inspection")
            if any(r["weather"]["source"] == "unavailable" for r in rows):
                state.emit(
                    "fallback", "Forecast unavailable for some towers · verify weather manually"
                )
            unit = "frame" if clip_digest else "photo"
            message = f"Processed {len(rows)} {unit}{'s' if len(rows) != 1 else ''}"
            state["progress"] = {
                "stage": "awaiting_approval",
                "completed": len(rows),
                "total": len(rows),
                "message": message,
            }
            state.emit("pipeline", message)
        # The manager must be able to read the committed orders immediately.
        if notify_manager:
            try:
                start_call(store, Call(kind="manager"), key=f"batch-{key}")
            except HTTPException:
                with store.edit() as current:
                    current.emit("fallback", "Manager call unavailable · review new findings")
        if store.demo and not store.url:
            save(store.folder / "findings.json", state["findings"])
            save(store.folder / "orders.json", list(state["orders"].values()))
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
    store = request.app.state.store
    upload = bool(body.images or body.video)
    if not store.demo and not upload:
        raise HTTPException(422, "Select a registered tower and upload inspection media")
    if body.live and not paid_enabled():
        raise HTTPException(403, "Paid inference is disabled")
    if upload and paid_enabled():
        # Demo default: every uploaded batch goes through Grok while paid inference is on.
        body.live = True
    if upload != bool(body.tower_id):
        raise HTTPException(422, "Select a tower for uploaded media")
    if (upload and body.sample) or (body.images and body.video):
        raise HTTPException(422, "Choose images or one video")
    tmp = clip_digest = None
    try:
        if upload:
            tmp = tempfile.TemporaryDirectory(prefix="elostirion-")
            folder = Path(tmp.name)
            if body.video:
                clip_digest = extract_frames(body.video, folder, MAX_BATCH_BYTES)
            else:
                store_uploads(body.images, folder, operational=True)
        else:
            folder = SAMPLES if body.sample or not FOLDER.exists() or not photos(FOLDER) else FOLDER
        demo = folder == SAMPLES and not body.sample
        if demo and body.live:
            raise HTTPException(422, "Server folder is empty; select labeled samples instead")
        total = len(photos(folder))
        if not 1 <= total <= 50:
            raise HTTPException(422, "Select 1–50 images")
        key = reserve(store, total, body.tower_id)
        tasks.add_task(inspect_batch, store, key, folder, demo, body.live, tmp, clip_digest)
    except (HTTPException, OSError):
        if tmp:
            tmp.cleanup()
        raise
    return {"running": True}
