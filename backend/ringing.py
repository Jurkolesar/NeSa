"""Office compatibility routes using the same rooms as scoped worker SSE."""

from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from backend.calls import Call, public_endpoint, start_call, validate_target
from backend.pipeline import mock
from backend.storage import now

router = APIRouter()

MANAGER = {"id": "MANAGER", "name": "Operations manager"}


def people(db, state):
    crew = mock["technicians"] if db.demo else state.get("technicians", [])
    return {p["id"]: p["name"] for p in crew} | {MANAGER["id"]: MANAGER["name"]}


class Ring(Call):
    kind: Literal["manager", "dispatch", "field"]
    person_id: str
    reason: str | None = None


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    call_id: str
    accept: bool = True


@router.get("/people")
def list_people(request: Request):
    db = request.app.state.store
    state = db.read()
    return {"people": [{"id": k, "name": v} for k, v in people(db, state).items()]}


@router.post("/ring")
def ring(request: Request, body: Ring):
    db = request.app.state.store
    target = Call(**body.model_dump(exclude={"reason"}))
    call = start_call(db, target, request.headers.get("idempotency-key"), reason=body.reason)
    state = db.read()
    return legacy_record(db, state, state["live_calls"][call["call_id"]])


def legacy_record(db, state, row):
    order = state["orders"].get(row["work_order_id"]) or {}
    return {
        "id": row["call_id"],
        "room": row["room"],
        "kind": row["kind"],
        "caller": row["caller_name"],
        "person_id": row["person_id"],
        "person_name": people(db, state).get(row["person_id"]),
        "work_order_id": row["work_order_id"],
        "tower_id": order.get("tower_id"),
        "reason": row.get("reason"),
        "timestamp": row.get("timestamp"),
        "status": row.get("answer", row["status"]),
    }


@router.get("/ringing")
def ringing(request: Request, person: str):
    db = request.app.state.store
    state = db.read()
    for row in reversed(state.get("live_calls", {}).values()):
        if (
            row["person_id"] == person
            and row["status"] == "ringing"
            and not row.get("answer")
            and row["expires_at"] > now()
        ):
            return {"call": legacy_record(db, state, row)}
    return {"call": None}


@router.post("/answer")
def answer(request: Request, body: Answer):
    from livekit import api

    db = request.app.state.store
    with db.edit() as state:
        row = state.get("live_calls", {}).get(body.call_id)
        if row is None:
            raise HTTPException(404, "Unknown call")
        if row["status"] != "ringing" or row.get("answer") or row["expires_at"] <= now():
            raise HTTPException(409, "Call is no longer ringing")
        validate_target(state, Call(**{k: row[k] for k in Call.model_fields}))
        url = public_endpoint()
        row["answer"] = "answered" if body.accept else "declined"
        record = legacy_record(db, state, row)
        record["answered_at"] = now()
        state.emit(
            "ring", f"{record['person_name']} {record['status']} the call", record["work_order_id"]
        )
        if not body.accept:
            return {"status": "declined"}
    token = (
        api.AccessToken()
        .with_identity(record["person_id"])
        .with_name(record["person_name"])
        .with_ttl(timedelta(minutes=30))
        .with_grants(api.VideoGrants(room_join=True, room=record["room"]))
        .to_jwt()
    )
    return {
        "status": "answered",
        "url": url,
        "token": token,
        "room": record["room"],
        "call": record,
    }
