"""Voice proposes; only a human office decision can release the work."""

from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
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
def approve_assignment(request: Request, body: Approval):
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
        from backend.calls import offer_dispatch

        call = offer_dispatch(request.app.state.store, oid, tech)
        if call:
            result = {**result, "call_id": call["call_id"]}
    return result
