"""Single-worker FastAPI service for the GridMind demo."""
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints

ROOT = Path(__file__).resolve().parents[1]
mock = json.loads((ROOT / "backend/mock.json").read_text())
towers = {row["id"]: row for row in mock["towers"]}
orders = {"WO-001": {
    "id": "WO-001", "tower_id": "T-001", "defect": "broken_insulator",
    "severity": 5, "procedure_id": "P-01", "technician_id": "TECH-01",
    "part": "insulator", "fix_by": "2026-12-19", "status": "pending",
}}
logs = {}
events = []
app = FastAPI(title="GridMind · Field tools")


@app.middleware("http")
async def protect_writes(request: Request, call_next):
    if request.method not in {"GET", "HEAD", "OPTIONS"} and request.headers.get(
        "sec-fetch-site"
    ) not in {None, "same-origin", "none"}:
        return JSONResponse({"detail": "Cross-site write refused"}, status_code=403)
    return await call_next(request)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def emit(kind, message, order_id=None):
    events.append(dict(id=len(events) + 1, timestamp=now(), type=kind,
                       work_order_id=order_id, message=message))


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

    return StreamingResponse(frames(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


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
    transcript: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32000)]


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
    return dict(procedure_id=id, step=n, total=len(steps), text=steps[n - 1])


@app.get("/weather_alert/{tower_id}")
async def weather_alert(tower_id: str, debug: bool = False):
    lookup(towers, tower_id, "tower")
    reason = "Demo alert" if debug else "Forecast unavailable"
    emit("weather_alert", f"{tower_id} · {reason}")
    return dict(tower_id=tower_id, alert=True if debug else None,
                gusts_kmh=None, reason=reason, source="unavailable")


@app.get("/safety_checklist/{work_order_id}")
async def checklist(work_order_id: str):
    require(work_order_id)
    recorded = field(work_order_id)["checks"]
    emit("safety_checklist", "Safety checklist retrieved", work_order_id)
    return dict(work_order_id=work_order_id, checks=[
        dict(id=key, text=text, passed=recorded.get(key, {}).get("passed"))
        for key, text in mock["checks"].items()
    ])


@app.post("/approve")
async def approve(body: OrderRef):
    return transition(require(body.work_order_id, "pending"), "approved", "approve", "Approved by office")


@app.post("/log_check")
async def log_check(body: Check):
    order = require(body.work_order_id, "approved", "in_progress")
    lookup(mock["checks"], body.check_id, "check")
    entry = dict(check_id=body.check_id, passed=body.passed, timestamp=now())
    field(order["id"])["checks"][body.check_id] = entry
    transition(order, "in_progress" if body.passed else "handoff", "log_check",
               f"{body.check_id} {'passed' if body.passed else 'failed · handoff required'}")
    return dict(work_order_id=order["id"], **entry)


@app.post("/log_finding")
async def log_finding(body: Finding):
    order = require(body.work_order_id, "approved", "in_progress")
    log = field(order["id"])
    if not all(log["checks"].get(key, {}).get("passed") for key in mock["checks"]):
        raise HTTPException(409, "Complete safety checks first")
    entry = dict(**body.model_dump(), timestamp=now())
    log["findings"].append(entry)
    transition(order, "false_alarm" if body.false_alarm else "in_progress", "log_finding", body.finding)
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
    return transition(require(body.work_order_id, "fixed", "false_alarm"),
                      "closed", "close_work_order", "Work order closed")


@app.post("/call_transcript")
async def report(body: Transcript):
    order = require(body.work_order_id)
    log = field(order["id"])
    result = dict(work_order_id=order["id"], steps_done=log["steps_done"],
                  safety_checks=list(log["checks"].values()),
                  findings=[row["finding"] for row in log["findings"]],
                  parts=log["parts"], result=order["status"],
                  summary=body.transcript, source="local")
    log["report"] = result
    emit("call_transcript", "Repair report created", order["id"])
    return result
