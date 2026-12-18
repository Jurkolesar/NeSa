"""Single-worker FastAPI service for the Elostirion demo."""

import asyncio
import base64
import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints

from backend.pipeline import (
    DATA,
    EXTENSIONS,
    FOLDER,
    ROOT,
    SAMPLES,
    accuracy,
    mock,
    photos,
    run,
    save,
    towers,
    work_orders,
)
from vision.grok import complete_json
from vision.rank import fetch_weather, rank

BATCH = DATA / "batch.json"
SESSION = DATA / "session.json"
batch = (
    json.loads(BATCH.read_text())
    if BATCH.exists()
    else {"folder": str(SAMPLES), "findings": run(demo=True)}
)
session = json.loads(SESSION.read_text()) if SESSION.exists() else {}
orders = work_orders(batch["findings"])
logs = session.get("logs", {})
events = session.get("events", [])
running = False
app = FastAPI(title="Elostirion · Field tools")


def restore():
    orders.clear()
    for row in batch["findings"]:
        if row["id"] in session.get("reviews", {}):
            row.update(session["reviews"][row["id"]])
    orders.update(work_orders(batch["findings"]))
    for key, order in session.get("orders", {}).items():
        if order["status"] != "pending":
            orders[key] = order


restore()


def persist():
    session.update(orders=orders.copy(), logs=logs, events=events)
    save(SESSION, session)


@app.middleware("http")
async def protect_writes(request: Request, call_next):
    if request.method not in {"GET", "HEAD", "OPTIONS"} and request.headers.get(
        "sec-fetch-site"
    ) not in {None, "same-origin", "none"}:
        return JSONResponse({"detail": "Cross-site write refused"}, status_code=403)
    return await call_next(request)


def now():
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def emit(kind, message, order_id=None):
    events.append(
        {
            "id": len(events) + 1,
            "timestamp": now(),
            "type": kind,
            "work_order_id": order_id,
            "message": message,
        }
    )
    persist()


@app.get("/events")
async def stream(request: Request):
    last = request.headers.get("last-event-id", "0")

    async def frames():
        offset = int(last) if last.isdigit() and len(last) < 12 else 0
        if offset > len(events):
            offset = 0
        yield ": connected\n\n"
        while True:
            for event in events[offset:]:
                yield f"id: {event['id']}\ndata: {json.dumps(event)}\n\n"
                offset = event["id"]
            await asyncio.sleep(0.5)
            if offset == len(events):
                yield ": heartbeat\n\n"

    return StreamingResponse(
        frames(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class OrderRef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    work_order_id: Text


class Check(OrderRef):
    check_id: Text
    passed: StrictBool


class Finding(OrderRef):
    finding: Text
    false_alarm: StrictBool


class Handoff(OrderRef):
    who: Text
    reason: Text


class Fix(OrderRef):
    parts: list[Text] = Field(max_length=50)
    steps_done: list[Annotated[int, Field(strict=True, ge=1)]] = Field(max_length=50)


class Transcript(OrderRef):
    transcript: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32000)
    ]


def lookup(rows, key, label):
    if key not in rows:
        raise HTTPException(404, f"Unknown {label}")
    return rows[key]


def field(order_id):
    return logs.setdefault(order_id, {"checks": {}, "findings": [], "parts": [], "steps_done": []})


def require(order_id, *states):
    order = lookup(orders, order_id, "work order")
    if states and order["status"] not in states:
        reason = "Approval required" if order["status"] == "pending" else "Invalid work order state"
        raise HTTPException(409, reason)
    return order


def transition(order, status, tool, message):
    order["status"] = status
    emit(tool, message, order["id"])
    return {"work_order_id": order["id"], "status": status}


@app.get("/work_order/{id}")
async def work_order(id: str):
    order = require(id)
    emit("work_order", "Work order retrieved", id)
    return order


@app.get("/tower/{id}")
async def tower(id: str):
    row = lookup(towers, id, "tower")
    emit("tower", f"Tower history · {id}")
    return row


@app.get("/procedure/{id}/step/{n}")
async def procedure(id: str, n: int):
    steps = lookup(mock["procedures"], id, "procedure")
    if not 1 <= n <= len(steps):
        raise HTTPException(404, "Unknown step")
    emit("procedure", f"{id} · Step {n} retrieved")
    return {"procedure_id": id, "step": n, "total": len(steps), "text": steps[n - 1]}


@app.get("/weather_alert/{tower_id}")
async def weather_alert(tower_id: str, debug: bool = False):
    tower = lookup(towers, tower_id, "tower")
    weather = (
        {"next_hour_gusts": None, "source": "debug"}
        if debug
        else (await asyncio.to_thread(fetch_weather, tower))
    )
    gusts = weather["next_hour_gusts"]
    alert = True if debug else None if gusts is None else gusts > 50
    reason = (
        "Demo alert"
        if debug
        else "Forecast unavailable"
        if gusts is None
        else "Forecast gusts exceed 50 km/h"
        if alert
        else "No gust alert"
    )
    emit("weather_alert", f"{tower_id} · {reason}")
    return {
        "tower_id": tower_id,
        "alert": alert,
        "gusts_kmh": gusts,
        "reason": reason,
        "source": weather["source"],
    }


@app.get("/safety_checklist/{work_order_id}")
async def checklist(work_order_id: str):
    require(work_order_id)
    recorded = field(work_order_id)["checks"]
    emit("safety_checklist", "Safety checklist retrieved", work_order_id)
    return {
        "work_order_id": work_order_id,
        "checks": [
            {"id": key, "text": text, "passed": recorded.get(key, {}).get("passed")}
            for key, text in mock["checks"].items()
        ],
    }


@app.post("/approve")
async def approve(body: OrderRef):
    if running:
        raise HTTPException(409, "Inspection in progress")
    return transition(
        require(body.work_order_id, "pending"), "approved", "approve", "Approved by office"
    )


@app.post("/log_check")
async def log_check(body: Check):
    order = require(body.work_order_id, "approved", "in_progress")
    lookup(mock["checks"], body.check_id, "check")
    entry = {"check_id": body.check_id, "passed": body.passed, "timestamp": now()}
    field(order["id"])["checks"][body.check_id] = entry
    transition(
        order,
        "in_progress" if body.passed else "handoff",
        "log_check",
        f"{body.check_id} {'passed' if body.passed else 'failed · handoff required'}",
    )
    return dict(work_order_id=order["id"], **entry)


@app.post("/log_finding")
async def log_finding(body: Finding):
    order = require(body.work_order_id, "approved", "in_progress")
    log = field(order["id"])
    if not all(log["checks"].get(key, {}).get("passed") for key in mock["checks"]):
        raise HTTPException(409, "Complete safety checks first")
    entry = dict(**body.model_dump(), timestamp=now())
    log["findings"].append(entry)
    transition(
        order, "false_alarm" if body.false_alarm else "in_progress", "log_finding", body.finding
    )
    return entry


@app.post("/handoff")
async def handoff(body: Handoff):
    order = require(body.work_order_id, "pending", "approved", "in_progress", "handoff")
    field(order["id"])["handoff"] = body.model_dump()
    return transition(order, "handoff", "handoff", f"{body.who}: {body.reason}")


@app.post("/confirm_fix")
async def confirm(body: Fix):
    order = require(body.work_order_id, "in_progress")
    log = field(order["id"])
    steps = mock["procedures"][order["procedure_id"]]
    if not log["findings"] or sorted(body.steps_done) != list(range(1, len(steps) + 1)):
        raise HTTPException(409, "Record a finding and all procedure steps first")
    log.update(parts=body.parts, steps_done=body.steps_done)
    return transition(order, "fixed", "confirm_fix", "Repair confirmed")


@app.post("/close_work_order")
async def close(body: OrderRef):
    return transition(
        require(body.work_order_id, "fixed", "false_alarm"),
        "closed",
        "close_work_order",
        "Work order closed",
    )


class Summary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    summary: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)]
    steps_done: list[Annotated[int, Field(ge=1, le=3)]]
    parts: list[Text]
    findings: list[Text]


@app.post("/call_transcript")
async def report(body: Transcript):
    order = require(body.work_order_id)
    log = field(order["id"])
    prompt = (
        "Draft a concise repair report. Describe outcome and discrepancies, extract only "
        "explicitly completed numbered steps, used parts and observed findings. Use empty "
        "arrays when absent. Never infer a safety check, timestamp, approval or closure. "
        "The tool records override transcript claims. Input data: "
        + json.dumps(
            {
                "order": order,
                "transcript": body.transcript,
                "records": {k: v for k, v in log.items() if k != "report"},
            }
        )
    )
    try:
        draft = await asyncio.to_thread(
            complete_json, prompt, Summary.model_json_schema(), validator=Summary
        )
        source = "grok"
    except RuntimeError:
        draft = {"steps_done": [], "parts": [], "findings": [], "summary": body.transcript[:1500]}
        source = "local"
        emit(
            "fallback", "Grok unavailable · using field records and transcript excerpt", order["id"]
        )
    result = {
        "work_order_id": order["id"],
        "steps_done": log["steps_done"],
        "safety_checks": list(log["checks"].values()),
        "findings": [row["finding"] for row in log["findings"]] or draft["findings"],
        "parts": log["parts"] if log["steps_done"] else draft["parts"],
        "result": order["status"],
        "summary": draft["summary"],
        "source": source,
    }
    if not log["steps_done"]:
        result["steps_done"] = draft["steps_done"]
    log["report"] = result
    emit("call_transcript", "Repair report created", order["id"])
    return result


@app.get("/dashboard")
async def dashboard():
    rows = batch["findings"]
    cache = DATA / "part_notes.json"
    notes = json.loads(cache.read_text()) if cache.exists() else {}
    references = {
        part: {name: note[name] for name in ("supplier", "excerpt", "fetched_at")}
        for part, note in notes.items()
        if part in mock["stock"]
    }
    return dict(
        mode="demo" if rows[0]["source"] == "demo" else "inspection",
        running=running,
        grok=bool(os.getenv("XAI_API_KEY", "").strip()),
        part_notes=references,
        findings=rows,
        orders=list(orders.values()),
        accuracy=accuracy(rows),
        reports=[log["report"] for log in logs.values() if "report" in log],
        events=events[-100:],
        **{k: mock[k] for k in ("towers", "stock", "technicians", "procedures", "checks")},
    )


def finding(key):
    return lookup({row["id"]: row for row in batch["findings"]}, key, "finding")


@app.get("/photo/{finding_id}")
async def photo(finding_id: str):
    path = Path(batch["folder"]) / finding(finding_id)["image"]
    if not path.is_file() or path.is_symlink():
        raise HTTPException(404, "Photo no longer available")
    return FileResponse(path)


class Review(BaseModel):
    finding_id: Text
    defect: Literal["broken_insulator", "corrosion", "birds_nest", "missing_part", "none"]
    severity: int = Field(strict=True, ge=1, le=5)


@app.post("/review")
async def review(body: Review):
    row = finding(body.finding_id)
    if running or not row["needs_review"]:
        raise HTTPException(409, "Not available for review")
    row.update(defect=body.defect, severity=body.severity, needs_review=False)
    row.update(rank(row, towers[row["tower_id"]], row["weather"]))
    session.setdefault("reviews", {})[row["id"]] = {
        k: row[k]
        for k in ("defect", "severity", "needs_review", "risk_score", "risk_reason", "fix_by")
    }
    orders.update(work_orders([row]))
    save(DATA / "findings.json", batch["findings"])
    emit("review", f"{row['tower_id']} reviewed · {body.defect}")
    return {"finding_id": row["id"], "needs_review": False}


class Upload(BaseModel):
    name: Text
    data: str = Field(min_length=1, max_length=14_000_000)


class Inspection(BaseModel):
    images: list[Upload] = Field(default_factory=list, max_length=50)


def store_uploads(images):
    if sum(len(item.data) for item in images) > 70_000_000:
        raise HTTPException(413, "Batch exceeds 50 MB")
    folder = Path(tempfile.mkdtemp(dir=DATA, prefix="upload-"))
    for index, image in enumerate(images):
        suffix = Path(image.name).suffix.lower()
        if suffix not in EXTENSIONS:
            raise HTTPException(422, "Use JPEG, PNG or WebP photos")
        try:
            raw = base64.b64decode(image.data, validate=True)
        except ValueError:
            raise HTTPException(422, "Invalid image data") from None
        if not raw.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"RIFF")):
            raise HTTPException(422, "Invalid image format")
        # Never use a client path as a filesystem path.
        (folder / f"{index:03}{suffix}").write_bytes(raw)
    return folder


async def inspect_batch(folder, demo):
    global running
    loop = asyncio.get_running_loop()

    def progress(message):
        loop.call_soon_threadsafe(emit, "inspect", message)

    try:
        rows = await asyncio.to_thread(run, folder, demo=demo, progress=progress)
        batch.update(folder=str(folder), findings=rows)
        save(BATCH, batch)
        restore()
        save(DATA / "findings.json", rows)
        save(DATA / "orders.json", list(orders.values()))
        if any(r["weather"]["source"] == "unavailable" for r in rows):
            emit("fallback", "Forecast unavailable for some towers · verify weather manually")
        message = f"Inspection complete · {len(rows)} photos"
    except (OSError, ValueError, TypeError, KeyError):
        message = "Inspection failed · check photos, labels and tower IDs"
    finally:
        running = False
    emit("pipeline", message)


@app.post("/pipeline", status_code=202)
async def pipeline(body: Inspection, tasks: BackgroundTasks):
    global running
    if running or any(o["status"] not in {"pending", "closed"} for o in orders.values()):
        raise HTTPException(409, "Finish active work before starting a new inspection")
    folder = store_uploads(body.images) if body.images else FOLDER
    demo = not body.images and not photos(folder)
    running = True
    emit("pipeline", "Inspection started")
    tasks.add_task(inspect_batch, SAMPLES if demo else folder, demo)
    return {"running": True}


app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="dashboard")
