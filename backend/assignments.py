"""Assignments: the manager decides, by voice on the manager call or on the dashboard.

Either way the dispatcher rings the technician DISPATCH_DELAY_S seconds later.
"""

import os
import re
import time
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from backend.field import (
    OrderRef,
    Text,
    apply_action,
    check_mode,
    guard,
    log_for,
    lookup,
    receipt,
    remember,
    resources,
)

router = APIRouter()
DISPATCH_DELAY_S = float(os.getenv("DISPATCH_DELAY_S", "15"))


def ring_later(store, work_order_id, person_id):
    """Give the manager a moment, then the dispatcher calls the technician with the brief."""
    from backend.calls import offer_dispatch

    time.sleep(DISPATCH_DELAY_S)
    offer_dispatch(store, work_order_id, person_id)


class Proposal(OrderRef):
    technician_id: Text
    reason: str | None = Field(None, max_length=500)


class FindingProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    finding_id: Text
    person_id: Text


class Approval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    proposal_id: Text


def check_technician(state, technician_id):
    return lookup(
        {t["id"]: t for t in resources(state, "technicians")}, technician_id, "technician"
    )


def pending_assignment(state, order, technician_id, reason, *, replace):
    assignments = state.setdefault("assignments", {})
    snapshots = state.setdefault("proposal_orders", {})
    oid = order["id"]
    existing = next((p for p in assignments.values() if p["work_order_id"] == oid), None)
    if existing:
        guard(existing["status"] == "pending", "Assignment already approved")
        if existing["technician_id"] == technician_id:
            guard(replace or existing["reason"] == reason, "Different assignment already proposed")
            return existing, False
        guard(replace, "Different assignment already proposed")
        # Never let an office click for the previous technician approve the new one.
        old = existing["proposal_id"]
        del assignments[old]
        snapshots.pop(old, None)

    pid = uuid4().hex
    snapshots[pid] = order.copy()
    assignments[pid] = {
        "proposal_id": pid,
        "work_order_id": oid,
        "technician_id": technician_id,
        "reason": reason,
        "status": "pending",
    }
    return assignments[pid], True


@router.post("/propose_assignment")
def propose_assignment(request: Request, body: Proposal | FindingProposal):
    if not request.state.field:
        raise HTTPException(403, "Field credentials required")
    with request.app.state.store.edit() as state:
        check_mode(request, state)
        key, digest, previous = receipt(request, state, body)
        if previous:
            return previous["result"]
        legacy = isinstance(body, FindingProposal)
        if legacy:
            fid = body.finding_id
            finding = lookup({f["id"]: f for f in state["findings"]}, fid, "finding")
            order = state["orders"].get(fid.replace("F-", "WO-", 1))
            people = {t["id"]: t for t in resources(state, "technicians")}
            guard(body.person_id in people, "Unknown technician")
            person = people[body.person_id]
            defect = finding["defect"]
        else:
            order = lookup(state["orders"], body.work_order_id, "work order")
            person = check_technician(state, body.technician_id)
            guard(order["status"] == "pending", "Not pending approval")
            fid = order["id"].replace("WO-", "F-", 1)
            defect = order["defect"]

        oid = order["id"] if order else None
        changed = False
        if order and order["status"] == "pending":
            proposal, changed = pending_assignment(
                state, order, person["id"], None if legacy else body.reason, replace=legacy
            )
        listed = state.setdefault("proposals", [])
        current = next((p for p in listed if p["finding_id"] == fid), None)
        item = {
            "finding_id": fid,
            "work_order_id": oid,
            "person_id": person["id"],
            "person_name": person["name"],
            "defect": defect,
            "status": "proposed",
        }
        if current != item:
            if current:
                listed.remove(current)
            listed.append(item)
            changed = True
        if changed:
            state.emit("propose_assignment", f"Proposed technician · {person['id']}", oid)
        return remember(state, key, digest, item if legacy else proposal)


@router.post("/approve_assignment")
def approve_assignment(request: Request, body: Approval, tasks: BackgroundTasks):
    if request.state.field:
        raise HTTPException(403, "Office only")
    with request.app.state.store.edit() as state:
        key, digest, previous = receipt(request, state, body)
        pid = body.proposal_id
        proposal = lookup(state.get("assignments", {}), pid, "proposal")
        oid = proposal["work_order_id"]
        tech = proposal["technician_id"]
        order = lookup(state["orders"], oid, "work order")
        check_technician(state, tech)
        log = log_for(state, oid)
        if proposal["status"] == "approved":
            guard(
                order["status"] == "approved"
                and order.get("technician_id") == tech
                and log["approved_at"]
                and not log.get("dispatch"),
                "Assignment is no longer awaiting dispatch",
            )
            result = previous["result"] if previous else remember(state, key, digest, proposal)
            place_call = False
        else:
            guard(
                proposal["status"] == "pending"
                and state.get("proposal_orders", {}).get(pid) == order,
                "Work order changed since proposal",
            )
            apply_action(state, order, log, OrderRef(work_order_id=oid), "approve")
            order["technician_id"] = tech
            log["assignment_proposal"] = pid
            proposal["status"] = "approved"
            state.get("proposal_orders", {}).pop(pid, None)
            state.emit("approve_assignment", f"Assigned by office · {tech}", oid)
            result = remember(state, key, digest, proposal)
            place_call = True
    if place_call:
        tasks.add_task(ring_later, request.app.state.store, oid, tech)
    return result


def resolve_order(state, work_order_id=None, finding_id=None, tower_id=None):
    """Voice repeats long ids badly. Accept exact ids, a recognisable fragment, or a tower."""
    orders = state["orders"]
    open_orders = [o for o in orders.values() if o["status"] in ("pending", "approved")]
    for given in (work_order_id, finding_id):
        if not given:
            continue
        given = given.strip()
        for key in (given, given.replace("F-", "WO-", 1)):
            if key in orders:
                return orders[key]
        core = re.sub(r"[^0-9a-z]", "", given.lower().replace("wo-", "").replace("f-", ""))
        if len(core) >= 4:
            hits = [o for o in open_orders if core in o["id"].lower() or o["id"].lower().replace("wo-", "").startswith(core[:6])]
            if len(hits) == 1:
                return hits[0]
    tower = (tower_id or "").strip().upper()
    if tower:
        hits = [o for o in open_orders if o.get("tower_id", "").upper() == tower]
        if len(hits) == 1:
            return hits[0]
    # Only when the manager named nothing at all may the single open job be meant.
    if not (work_order_id or finding_id or tower_id) and len(open_orders) == 1:
        return open_orders[0]
    raise HTTPException(404, "I could not tell which job you mean. Name the tower, for example T-002.")


class VoiceAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    finding_id: str | None = None
    work_order_id: str | None = None
    tower_id: str | None = None
    person_id: str
    confirmed: bool


@router.post("/manager_assign")
def manager_assign(request: Request, body: VoiceAssignment, tasks: BackgroundTasks):
    """The manager said who takes the job and confirmed it on the manager call."""
    if not request.state.field:
        raise HTTPException(403, "Field credentials required")
    guard(body.confirmed, "Read the choice back and wait for the manager to say yes")
    with request.app.state.store.edit() as state:
        check_mode(request, state)
        key, digest, previous = receipt(request, state, body)
        if previous:
            return previous["result"]
        order = resolve_order(state, body.work_order_id, body.finding_id, body.tower_id)
        oid = order["id"]
        people = {t["id"]: t for t in resources(state, "technicians")}
        guard(body.person_id in people, "Unknown technician")
        log = log_for(state, oid)
        accepted = (log.get("dispatch") or {}).get("dispatch") == "accepted"
        guard(
            order["status"] == "pending" or (order["status"] == "approved" and not accepted),
            f"This job is already {order['status'].replace('_', ' ')}"
            + (f" with {order.get('technician_id')}" if order.get("technician_id") else ""),
        )
        if order["status"] == "pending":
            apply_action(state, order, log, OrderRef(work_order_id=oid), "approve")
        else:
            # Approved but nobody has accepted it yet: the manager reassigns it.
            log["dispatch"] = None
        order["technician_id"] = body.person_id
        log["approved_by"] = "manager by voice"
        for item in state.get("proposals", []):
            if item.get("work_order_id") == oid:
                item.update(person_id=body.person_id, person_name=people[body.person_id]["name"], status="approved")
        name = people[body.person_id]["name"]
        state.emit("approve_assignment", f"Assigned by the manager by voice · {name}", oid)
        result = remember(state, key, digest, {
            "work_order_id": oid, "person_id": body.person_id, "person_name": name,
            "status": "approved", "call_in_seconds": DISPATCH_DELAY_S,
        })
    tasks.add_task(ring_later, request.app.state.store, oid, body.person_id)
    return result
