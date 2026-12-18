"""Office-only: delete a detection and everything that hangs off it."""

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from backend.field import lookup

router = APIRouter()


class DeleteFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    finding_id: str


@router.post("/delete_finding")
def delete_finding(request: Request, body: DeleteFinding):
    if request.state.field or getattr(request.state, "technician", None) or request.state.worker:
        raise HTTPException(403, "Office only")
    db = request.app.state.store
    fid = body.finding_id
    with db.edit() as state:
        finding = lookup({f["id"]: f for f in state["findings"]}, fid, "finding")
        oid = finding.get("work_order_id") or fid.replace("F-", "WO-", 1)
        state["findings"] = [f for f in state["findings"] if f["id"] != fid]
        state["orders"].pop(oid, None)
        state.get("logs", {}).pop(oid, None)
        state.get("reviews", {}).pop(fid, None)
        if "proposals" in state:
            state["proposals"] = [p for p in state["proposals"] if p.get("finding_id") != fid]
        assignments = state.get("assignments", {})
        for pid in [k for k, v in assignments.items() if v.get("work_order_id") == oid]:
            assignments.pop(pid)
            state.get("proposal_orders", {}).pop(pid, None)
        state.emit("delete_finding", f"Detection deleted · {fid}", None)
    with db.connect(write=True) as query:
        query("DELETE FROM elo_assets WHERE key=?", ("photo:" + fid,))
    return {"finding_id": fid, "work_order_id": oid, "status": "deleted"}
