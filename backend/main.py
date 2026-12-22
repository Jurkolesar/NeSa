"""Elostirion office and field application."""

import asyncio
import hashlib
import json
import os
import time
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.access import authorize, paid_enabled
from backend.assignments import router as assignments
from backend.calls import enabled
from backend.calls import router as calls
from backend.chief import public_thread
from backend.chief import router as chief
from backend.closeups import public_watch
from backend.closeups import router as closeups
from backend.crew import crew_view
from backend.dispatcher import references, window
from backend.dispatcher import router as dispatcher
from backend.engineering import grid
from backend.field import (
    Text,
    Transcript,
    bind_call,
    describe,
    guard,
    log_for,
    lookup,
    receipt,
    resources as field_resources,
    remember,
    router,
)
from backend.forecast import router as forecast
from backend.jobs import pipeline
from backend.pipeline import ROOT, accuracy, mock, save, towers, work_orders
from backend.reports import build_report, report_pdf
from backend.resources import router as resources
from backend.cleanup import router as cleanup
from backend.ringing import router as ringing
from backend.storage import now, store
from backend.workflow import CHECKS, PROCEDURES
from vision.rank import rank


@asynccontextmanager
async def lifespan(application: FastAPI):
    # Check the shared workspace once per hosted worker, not on every
    # unauthenticated request. Never send configuration or records to logs.
    if os.getenv("VERCEL") and os.getenv("DATABASE_URL"):
        await asyncio.to_thread(application.state.store.read)
        print("Elostirion: PostgreSQL workspace ready", flush=True)
    yield


app = FastAPI(title="Elostirion · Field tools", lifespan=lifespan)
app.state.store = store
app.middleware("http")(authorize)
app.include_router(router)
app.include_router(dispatcher)
app.include_router(chief)
app.include_router(resources)
app.include_router(cleanup)
app.include_router(calls)
app.include_router(assignments)
app.include_router(closeups)
app.include_router(forecast)
app.include_router(ringing)
app.post("/pipeline", status_code=202)(pipeline)


@app.get("/grid")
def simulated_grid(request: Request, section: str | None = None):
    if not request.app.state.store.demo:
        raise HTTPException(404, "No network topology configured")
    return grid(section)


class Review(BaseModel):
    finding_id: Text
    defect: Literal["broken_insulator", "corrosion", "birds_nest", "missing_part", "none"]
    severity: int = Field(strict=True, ge=1, le=5)


@app.get("/events")
async def stream(request: Request, once: bool = False):
    db = request.app.state.store
    last = request.headers.get("last-event-id", "0")

    async def frames():
        offset = int(last) if last.isascii() and last.isdigit() and len(last) < 18 else 0
        yield ": connected\n\n"
        while True:
            tech = getattr(request.state, "technician", None)
            if person := request.state.worker:
                snapshot = await asyncio.to_thread(db.read)
                grant = snapshot.get("worker_access", {}).get(person)
                if grant != request.state.worker_grant or grant["expires_at"] <= now():
                    return
                updates = [
                    e
                    for e in snapshot["events"]
                    if e["id"] > offset
                    and e["type"] == "incoming_call"
                    and e.get("person_id") == person
                    and e.get("expires_at", "") > now()
                ]
            elif tech:
                snapshot = await asyncio.to_thread(db.read)
                updates = [
                    e
                    for e in snapshot["events"]
                    if e["id"] > offset
                    and e.get("person_id") == tech
                    and (e["type"] != "incoming_call" or e.get("expires_at", "") > now())
                ]
            else:
                updates = await asyncio.to_thread(db.after, offset)
            for event in updates:
                yield f"id: {event['id']}\ndata: {json.dumps(event)}\n\n"
                offset = event["id"]
            if not updates:
                yield ": heartbeat\n\n"
            if once:
                return
            if len(updates) < 100 or request.state.worker or tech:
                await asyncio.sleep(1)

    return StreamingResponse(
        frames(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
    )


@app.get("/technician_roster")
def technician_roster(request: Request):
    person = request.state.technician
    roster = field_resources(request.app.state.store.read(), "technicians")
    return {
        "role": "technician" if person else "manager",
        "technicians": [
            {"id": row["id"], "name": row["name"]}
            for row in roster if not person or row["id"] == person
        ],
    }


@app.get("/dashboard")
def dashboard(request: Request):
    db = request.app.state.store
    state = db.read()
    if state["job"] and state["job"]["until"] < time.time():
        with db.edit() as state:
            if state["job"] and state["job"]["until"] < time.time():
                state["job"] = None
                state["progress"].update(
                    stage="failed", message="Worker interrupted · previous batch retained"
                )
                state.emit("pipeline", "Inspection interrupted")
    if getattr(request.state, "technician", None):
        return crew_view(db, state, request.state.technician)
    rows = state["findings"]
    # Internal review priority isn't a measured severity or defect risk.
    for row in rows:
        if row["defect"] == "unknown":
            row.update(severity=None, risk_score=None, fix_by=None, risk_reason="Unassessed")
    progress = state["progress"]
    if (
        progress
        and progress["stage"] == "awaiting_approval"
        and not any(o["status"] == "pending" for o in state["orders"].values())
    ):
        progress["stage"] = "needs_review" if any(r["needs_review"] for r in rows) else "complete"
    shared = {
        "findings": rows,
        "orders": [
            {**describe(state, o), "channel": state["logs"][o["id"]].get("channel")}
            for o in state["orders"].values()
        ],
        "towers": mock["towers"] if db.demo else list(state["towers"].values()),
    }
    if request.state.field_view:
        return shared
    orders = []
    for row in shared["orders"]:
        request_row = row.get("purchase_request")
        recorded = (state.get("purchase_requests") or {}).get((request_row or {}).get("request_id")) or {}
        if request_row and recorded.get("part") and recorded.get("quantity"):
            row = {
                **row,
                "purchase_request": {
                    **request_row,
                    "part": recorded["part"],
                    "quantity": recorded["quantity"],
                },
            }
        orders.append(row)
    return {
        **shared,
        "orders": orders,
        "chief": public_thread(state),
        "demo": db.demo,
        "proposals": list(state.get("assignments", {}).values()),
        "closeups": [entry for log in state["logs"].values() for entry in log.get("closeups", [])],
        "calls_enabled": enabled() and bool(os.getenv("LIVEKIT_PUBLIC_URL")),
        "mode": state["mode"],
        "workspace": "demo" if db.demo else "operational",
        "running": bool(state["job"]),
        "progress": state["progress"],
        "grok": bool(os.getenv("XAI_API_KEY", "").strip()),
        "paid_enabled": paid_enabled(),
        "part_notes": references(db, state),
        "accuracy": accuracy(rows),
        "reports": [log["report"] for log in state["logs"].values() if "report" in log],
        "events": state["events"],
        "stock": state.get("stock", mock["stock"]) if db.demo else state["stock"],
        "technicians": mock["technicians"] if db.demo else state["technicians"],
        "outages": [
            {"section": slot["section"], **window(state, slot)}
            for slot in (mock["outages"] if db.demo else state["outages"])
        ],
        "checks": CHECKS,
        "procedures": PROCEDURES,
        "role": "manager",
        "watches": [public_watch(row) for row in (state.get("watches") or {}).values()],
    }


@app.get("/photo/{finding_id}")
def photo(finding_id: str, request: Request):
    tech = getattr(request.state, "technician", None)
    if tech:
        state = request.app.state.store.read()
        owned = False
        for order in state["orders"].values():
            if order.get("technician_id") != tech:
                continue
            fid = order.get("finding_id") or order["id"].replace("WO-", "F-", 1)
            if fid == finding_id:
                owned = True
                break
        if not owned:
            raise HTTPException(404, "Unknown photo")
    content = request.app.state.store.get("photo:" + finding_id)
    if not content:
        raise HTTPException(404, "Unknown photo")
    mime = (
        "image/png"
        if content.startswith(b"\x89PNG")
        else "image/webp"
        if content.startswith(b"RIFF")
        else "image/jpeg"
    )
    return Response(content, media_type=mime, headers={"X-Content-Type-Options": "nosniff"})


@app.post("/review")
def review(body: Review, request: Request):
    db = request.app.state.store
    with db.edit() as state:
        row = lookup({r["id"]: r for r in state["findings"]}, body.finding_id, "finding")
        guard(not state["job"] and row["needs_review"], "Not available for review")
        row.update(
            defect=body.defect,
            severity=1 if body.defect == "none" else body.severity,
            needs_review=False,
        )
        catalog = towers if db.demo else state["towers"]
        row.update(rank(row, catalog[row["tower_id"]], row["weather"]))
        if row["prediction"] != row["defect"]:
            row["bounding_box"] = None
        state["reviews"][row["id"]] = {
            k: row.get(k)
            for k in (
                "defect",
                "severity",
                "needs_review",
                "risk_score",
                "risk_reason",
                "fix_by",
                "bounding_box",
            )
        }
        for oid, order in work_orders([row], operational=not db.demo).items():
            state["orders"].setdefault(oid, order)
        state.emit("review", f"{row['tower_id']} reviewed · {body.defect}")
    if db.demo and not db.url:
        save(db.folder / "findings.json", state["findings"])
    return {"finding_id": row["id"], "needs_review": False}


@app.post("/call_transcript")
def report(body: Transcript, request: Request):
    db = request.app.state.store
    oid = body.work_order_id
    fingerprint = hashlib.sha256(body.transcript.encode()).hexdigest()
    with db.edit() as state:
        order = lookup(state["orders"], oid, "work order")
        log = log_for(state, oid)
        bind_call(request, state, log)
        key, digest, previous = receipt(request, state, body)
        if previous:
            return previous["result"]
        calls = log.setdefault("transcripts", {})
        if fingerprint in calls and "report" in calls[fingerprint]:
            return remember(state, key, digest, calls[fingerprint]["report"])
        guard(
            calls.get(fingerprint, {}).get("until", 0) < time.time(), "Report already in progress"
        )
        calls[fingerprint] = {
            "transcript": body.transcript,
            "timestamp": now(),
            "until": time.time() + 180,
        }
        state.emit("transcript_received", "Call transcript received", oid)
    live = paid_enabled() and not request.state.simulated
    snapshot = build_report(order, log, body.transcript, live=live, state=state)
    with db.edit() as current:
        current_log = log_for(current, oid)
        current_order = current["orders"][oid]
        # Never publish stale approval, weather or step facts if a call progressed
        # while Grok was running. Regenerate from authoritative records locally.
        if current_log != log or current_order != order:
            snapshot = build_report(current_order, current_log, body.transcript, state=current)
        if live and snapshot["source"] == "local":
            current.emit("fallback", "Grok unavailable · using recorded evidence", oid)
        current_log["transcripts"][fingerprint]["report"] = snapshot
        current_log["report"] = snapshot
        current.emit("call_transcript", "Repair report created", oid)
        return remember(current, key, digest, snapshot)


@app.get("/reports/{work_order_id}.pdf")
def pdf(work_order_id: str, request: Request):
    db = request.app.state.store
    log = db.read()["logs"].get(work_order_id, {})
    result = lookup(log, "report", "report")
    image = db.get("photo:" + result["finding_id"])
    evidence = {
        entry["closeup_id"]: db.get("closeup:" + entry["closeup_id"])
        for entry in result.get("closeups", [])
    }
    return Response(
        report_pdf(result, image, evidence),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="Elostirion-{work_order_id}.pdf"'},
    )


app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="dashboard")
