"""Voice proposes; only a human office decision can release the work."""

from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from backend.field import (
    OrderRef,
    Text,
    apply_action,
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


class Approval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    proposal_id: Text


def check_technician(state, technician_id):
    lookup({t["id"]: t for t in resources(state, "technicians")}, technician_id, "technician")


@router.post("/propose_assignment")
def propose_assignment(request: Request, body: Proposal):
    if not request.state.field:
        raise HTTPException(403, "Field credentials required")
    with request.app.state.store.edit() as state:
        key, digest, previous = receipt(request, state, body)
        if previous:
            return previous["result"]
        oid = body.work_order_id
        order = lookup(state["orders"], oid, "work order")
        check_technician(state, body.technician_id)
        guard(order["status"] == "pending", "Not pending approval")
        proposals = state.setdefault("proposals", {})
        for existing in proposals.values():
            if existing["work_order_id"] == oid:
                guard(
                    existing["status"] == "pending"
                    and existing["technician_id"] == body.technician_id
                    and existing["reason"] == body.reason,
                    "Different assignment already proposed",
                )
                return remember(state, key, digest, existing)

        pid = uuid4().hex
        proposal = proposals[pid] = dict(body.model_dump(), proposal_id=pid, status="pending")
        # Keep the original order private, separate from the dashboard payload.
        state.setdefault("proposal_orders", {})[pid] = order.copy()
        state.emit("propose_assignment", f"Proposed technician · {body.technician_id}", oid)
        return remember(state, key, digest, proposal)


@router.post("/approve_assignment")
def approve_assignment(request: Request, body: Approval):
    if request.state.field:
        raise HTTPException(403, "Office only")
    with request.app.state.store.edit() as state:
        key, digest, previous = receipt(request, state, body)
        pid = body.proposal_id
        proposal = lookup(state.get("proposals", {}), pid, "proposal")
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
            return previous["result"] if previous else remember(state, key, digest, proposal)

        guard(
            proposal["status"] == "pending" and state.get("proposal_orders", {}).get(pid) == order,
            "Work order changed since proposal",
        )
        apply_action(state, order, log, OrderRef(work_order_id=oid), "approve")
        order["technician_id"] = tech
        log["assignment_proposal"] = pid
        proposal["status"] = "approved"
        del state["proposal_orders"][pid]
        state.emit("approve_assignment", f"Assigned by office · {tech}", oid)
        return remember(state, key, digest, proposal)
