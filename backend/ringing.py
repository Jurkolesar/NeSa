"""Browser calls: the office rings a person, a Mazed agent joins the LiveKit room.

Office-only routes (HTTP Basic, same as the dashboard). The phone page
`/worker.html` signs in once, polls `/ringing`, and answers with a short-lived
LiveKit token. The LiveKit secret never leaves the server.

A weather call request from `POST /calls` (the wind watchdog) rings the
technician the same way, with the field agent in weather mode.
"""

import asyncio
import json
import os
import secrets
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from backend.pipeline import mock
from backend.storage import now

router = APIRouter()

MANAGER = {"id": "MANAGER", "name": "Operations manager"}
AGENTS = {"manager": "manager", "dispatch": "dispatcher", "field": "field", "weather": "field"}
CALLERS = {
    "manager": "Elostirion manager briefing",
    "dispatch": "Elostirion dispatcher",
    "field": "Elostirion field assistant",
    "weather": "Elostirion weather warning",
}


def livekit():
    url, key, secret = (os.getenv(k, "").strip() for k in ("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET"))
    if not (url and key and secret):
        raise HTTPException(503, "Calling is not configured")
    return url, key, secret


def people(db, state):
    crew = mock["technicians"] if db.demo else state.get("technicians", [])
    return {p["id"]: p["name"] for p in crew} | {MANAGER["id"]: MANAGER["name"]}


async def _open_room(room, agent, metadata):
    from livekit import api

    url, key, secret = livekit()
    async with api.LiveKitAPI(url, key, secret) as lk:
        await lk.room.create_room(
            api.CreateRoomRequest(name=room, metadata=metadata, empty_timeout=300, max_participants=4)
        )
        await lk.agent_dispatch.create_dispatch(
            api.CreateAgentDispatchRequest(agent_name=agent, room=room, metadata=metadata)
        )


def open_call(state, db, kind, person_id, work_order_id=None, reason=None):
    names = people(db, state)
    if person_id not in names:
        raise HTTPException(404, "Unknown person")
    if work_order_id and work_order_id not in state["orders"]:
        raise HTTPException(404, "Unknown work order")
    if kind in {"dispatch", "field", "weather"} and not work_order_id:
        raise HTTPException(422, "This call needs a work order")
    call_id = "CALL-" + secrets.token_hex(3).upper()
    room = f"elo-{kind}-{call_id.lower()}"
    meta = {"kind": kind, "person_id": person_id, "call_id": call_id}
    if work_order_id:
        meta["work_order_id"] = work_order_id
    if reason:
        meta["reason"] = reason
    asyncio.run(_open_room(room, AGENTS[kind], json.dumps(meta)))
    order = state["orders"].get(work_order_id) if work_order_id else None
    record = {
        "id": call_id,
        "room": room,
        "kind": kind,
        "caller": CALLERS[kind],
        "person_id": person_id,
        "person_name": names[person_id],
        "work_order_id": work_order_id,
        "tower_id": order["tower_id"] if order else None,
        "reason": reason,
        "status": "ringing",
        "timestamp": now(),
    }
    state.setdefault("rings", []).append(record)
    state.emit("ring", f"{CALLERS[kind]} calling {names[person_id]}", work_order_id)
    return record


class Ring(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["manager", "dispatch", "field"]
    person_id: str
    work_order_id: str | None = None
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
    with db.edit() as state:
        return open_call(state, db, body.kind, body.person_id, body.work_order_id, body.reason)


@router.get("/ringing")
def ringing(request: Request, person: str):
    db = request.app.state.store
    with db.edit() as state:
        # A weather request from the watchdog rings the technician like any call.
        for item in state.get("calls", []):
            if item.get("person_id") == person and item.get("status") == "requested":
                item["status"] = "ringing"
                item["call_id"] = open_call(
                    state, db, "weather", person, item["work_order_id"], item.get("reason")
                )["id"]
        rings = state.get("rings", [])
        live = [r for r in rings if r["person_id"] == person and r["status"] == "ringing"]
        return {"call": live[-1] if live else None}


@router.post("/answer")
def answer(request: Request, body: Answer):
    from livekit import api

    db = request.app.state.store
    with db.edit() as state:
        record = next((r for r in state.get("rings", []) if r["id"] == body.call_id), None)
        if record is None:
            raise HTTPException(404, "Unknown call")
        if record["status"] != "ringing":
            raise HTTPException(409, "Call is no longer ringing")
        record["status"] = "answered" if body.accept else "declined"
        record["answered_at"] = now()
        state.emit("ring", f"{record['person_name']} {record['status']} the call", record["work_order_id"])
        if not body.accept:
            return {"status": "declined"}
    url, key, secret = livekit()
    token = (
        api.AccessToken(key, secret)
        .with_identity(record["person_id"])
        .with_name(record["person_name"])
        .with_ttl(timedelta(minutes=30))
        .with_grants(api.VideoGrants(room_join=True, room=record["room"]))
        .to_jwt()
    )
    return {"status": "answered", "url": url, "token": token, "room": record["room"], "call": record}
