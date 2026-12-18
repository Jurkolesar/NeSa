"""Record dispatcher decisions and allocations; never place external orders."""

import json
from datetime import UTC, date, datetime
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from backend.field import (
    OrderRef,
    Text,
    bind_call,
    check_mode,
    guard,
    log_for,
    lookup,
    receipt,
    remember,
    resources,
)
from backend.storage import now
from vision.rank import rank

router = APIRouter()


class Decision(OrderRef):
    technician_id: Text
    accepted: StrictBool
    reason: Text | None = None


class Booking(OrderRef):
    outage_id: Text


class Purchase(OrderRef):
    part: Text
    quantity: int = Field(strict=True, ge=1)


class CameraReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tower_id: Text
    defect: Literal["broken_insulator", "corrosion", "birds_nest", "missing_part"]
    severity: int = Field(strict=True, ge=1, le=5)
    description: Text
    reported_by: Literal["field_agent"]


def references(db, state):
    cache = db.folder / "part_notes.json"
    notes = (
        state.get("part_notes", {})
        if state.get("operational") or db.url or not cache.exists()
        else json.loads(cache.read_text())
    )
    fields = {"supplier", "excerpt", "fetched_at", "url", "datasheet_url", "specifications"}
    return {
        k: {name: v for name, v in note.items() if name in fields}
        for k, note in notes.items()
        if k in resources(state, "stock")
    }


def window(state, slot):
    owner = state.get("bookings", {}).get(slot["id"])
    return {
        "id": slot["id"],
        "start": slot["start"],
        "hours": slot["hours"],
        "booked_by": owner,
        "available": slot["available"]
        and owner is None
        and (
            not state.get("operational")
            or datetime.fromisoformat(slot["start"]) > datetime.now(UTC)
        ),
    }


@router.get("/outage_windows/{work_order_id}")
def outage_windows(work_order_id: str, request: Request):
    with request.app.state.store.edit() as state:
        check_mode(request, state)
        order = lookup(state["orders"], work_order_id, "work order")
        section = lookup(resources(state, "towers"), order["tower_id"], "tower")["section"]
        state.emit("outage_windows", f"{section} windows retrieved", work_order_id)
        return {
            "work_order_id": work_order_id,
            "section": section,
            "fix_by": order["fix_by"],
            "windows": [
                window(state, s) for s in resources(state, "outages") if s["section"] == section
            ],
        }


def decide(state, order, log, body):
    tech = body.technician_id
    roster = {t["id"]: t for t in resources(state, "technicians")}
    lookup(roster, tech, "technician")
    decisions = log.setdefault("decisions", {})
    if tech in decisions:
        guard(decisions[tech]["accepted"] == body.accepted, "Decision already recorded")
        return decisions[tech]["result"]
    guard(
        order["status"] == "approved" and (log.get("dispatch") or {}).get("dispatch") != "accepted",
        "Dispatch already settled",
    )
    if log.get("assignment_proposal") and not log.get("dispatch"):
        guard(tech == order["technician_id"], "Wrong assignment")
    next_id = None
    if body.accepted:
        order["technician_id"] = tech
        message = f"{tech} accepted"
    else:
        next_id = next((t for t in roster if t != tech and t not in decisions), None)
        message = f"{tech} declined: {body.reason or 'No reason given'}"
        if not next_id:
            order["status"] = "handoff"
            log.update(
                manual_stop=True, handoff={"who": "Office", "reason": "All technicians declined"}
            )
            message += " · Office handoff"
    result = log["dispatch"] = {
        "work_order_id": order["id"],
        "technician_id": tech,
        "dispatch": "accepted" if body.accepted else "declined",
        "next_technician_id": next_id,
    }
    decisions[tech] = {
        "accepted": body.accepted,
        "reason": body.reason,
        "timestamp": now(),
        "result": result,
    }
    state.emit("dispatch", message, order["id"])
    return result


def book(state, order, log, body):
    slots = {s["id"]: s for s in resources(state, "outages")}
    slot = lookup(slots, body.outage_id, "outage")
    tower = lookup(resources(state, "towers"), order["tower_id"], "tower")
    guard(slot["section"] == tower["section"], "Wrong section")
    guard(
        not log.get("outage") and window(state, slot)["available"], "Window unavailable or booked"
    )
    guard(
        datetime.fromisoformat(slot["start"]).astimezone(UTC).date()
        <= date.fromisoformat(order["fix_by"]),
        "Window is after fix_by",
    )
    state.setdefault("bookings", {})[slot["id"]] = order["id"]
    log["outage"] = {
        "work_order_id": order["id"],
        "outage_id": slot["id"],
        "start": slot["start"],
        "hours": slot["hours"],
    }
    state.emit("book_outage", f"{slot['id']} booked · {slot['start']}", order["id"])
    return log["outage"]


def reserve(db, state, order, log):
    part = order["part"]
    guard(part, "No part required")
    if not state.get("operational") and "stock" not in state:
        state["stock"] = resources(state, "stock").copy()
    stock = state["stock"]
    guard(part in stock, "Stock level not recorded")
    if prior := log.get("reservation"):
        if prior["reserved"]:
            return prior
        if not stock[part]:
            return {**prior, "supplier": references(db, state).get(part)}
    available = stock[part] > 0
    if available:
        stock[part] -= 1
    result = {"part": part, "reserved": available, "stock_left": stock[part]}
    log["reservation"] = result
    state.emit(
        "reserve_part", f"{part} · {'reserved' if available else 'out of stock'}", order["id"]
    )
    return result if available else {**result, "supplier": references(db, state).get(part)}


def purchase(state, order, log, body):
    guard(body.part in resources(state, "stock"), "Unknown stock item")
    requests = state.setdefault("purchase_requests", {})
    if prior := log.get("purchase_request"):
        recorded = requests[prior["request_id"]]
        guard(
            recorded["quantity"] == body.quantity and recorded["part"] == body.part,
            "Request already recorded",
        )
        return prior
    rid = f"PR-{len(requests) + 1:03}"
    requests[rid] = {**body.model_dump(), "timestamp": now()}
    log["purchase_request"] = {"request_id": rid, "status": "requested"}
    state.emit("purchase_request", f"{rid} · {body.quantity} × {body.part} requested", order["id"])
    return log["purchase_request"]


def allocate(request, body):
    db = request.app.state.store
    with db.edit() as state:
        order = lookup(state["orders"], body.work_order_id, "work order")
        log = log_for(state, order["id"])
        bind_call(request, state, log)
        key, digest, previous = receipt(request, state, body)
        if previous:
            return previous["result"]
        guard(log.get("approved_at"), "Approval required")
        if isinstance(body, Decision):
            result = decide(state, order, log, body)
        else:
            guard(order["status"] in {"approved", "in_progress"}, "Order not active")
            if isinstance(body, Booking):
                result = book(state, order, log, body)
            elif isinstance(body, Purchase):
                result = purchase(state, order, log, body)
            else:
                result = reserve(db, state, order, log)
        return remember(state, key, digest, result)


@router.post("/dispatch")
def dispatch(request: Request, body: Decision):
    result = allocate(request, body)
    nxt = result.get("next_technician_id") if isinstance(result, dict) else None
    if nxt:
        from backend.calls import offer_dispatch

        # The next person is whoever has not yet answered. In the demo roster that is Eva.
        offer_dispatch(request.app.state.store, result["work_order_id"], nxt)
    return result


@router.post("/book_outage")
def book_outage(request: Request, body: Booking):
    return allocate(request, body)


@router.post("/reserve_part")
def reserve_part(request: Request, body: OrderRef):
    return allocate(request, body)


@router.post("/purchase_request")
def purchase_request(request: Request, body: Purchase):
    return allocate(request, body)


@router.post("/report_defect")
def report_defect(request: Request, body: CameraReport):
    with request.app.state.store.edit() as state:
        check_mode(request, state)
        tower = lookup(resources(state, "towers"), body.tower_id, "tower")
        key, digest, previous = receipt(request, state, body)
        if previous:
            return previous["result"]
        reports = state.setdefault("camera_reports", {})
        if not key and digest in reports:
            return reports[digest]
        state["camera_seq"] = state.get("camera_seq", 0 if state.get("operational") else 30) + 1
        fid = f"F-{state['camera_seq']:03}"
        used = {row["id"] for row in state["findings"]}
        while fid in used:
            state["camera_seq"] += 1
            fid = f"F-{state['camera_seq']:03}"
        weather = dict.fromkeys(
            ("wind", "gusts", "next_hour_gusts", "humidity", "temperature", "ice_risk")
        )
        weather["source"] = "unavailable"
        row = {
            **body.model_dump(),
            "id": fid,
            "source": "field_agent",
            "image": None,
            "confidence": None,
            "label": None,
            "prediction": None,
            "bounding_box": None,
            "reason": body.description,
            "weather": weather,
            "needs_review": True,
            "timestamp": now(),
        }
        row.update(rank(row, tower, weather))
        state["findings"].append(row)
        state.emit("report_defect", f"{fid} · {body.tower_id} · {body.defect} needs review")
        result = {"finding_id": fid, "needs_review": True}
        reports[digest] = result
        return remember(state, key, digest, result)
