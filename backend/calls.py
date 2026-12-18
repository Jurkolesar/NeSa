"""Issue narrowly scoped invitations and dispatch explicitly named LiveKit agents."""

import asyncio
import hashlib
import json
import os
import secrets
from datetime import UTC, datetime, timedelta
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from livekit import api
from pydantic import BaseModel, ConfigDict

from backend.field import Text, guard, lookup, resources
from backend.storage import now

router = APIRouter()
AGENTS = {
    "manager": ("manager", "Elostirion · Manažér"),
    "dispatch": ("dispatcher", "Elostirion · Dispečer"),
    "field": ("field", "Elostirion · Terénna podpora"),
    "weather": ("field", "Elostirion · Výstraha počasia"),
}


class Call(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["manager", "dispatch", "field", "weather"]
    work_order_id: Text | None = None
    person_id: Text = "MANAGER"


class Invitation(BaseModel):
    person_id: Text


def expiry(seconds):
    return (
        (datetime.now(UTC) + timedelta(seconds=seconds))
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def enabled():
    return all(
        os.getenv(k, "").strip() for k in ("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET")
    )


def public_endpoint():
    # Do not forward private URLs, paths, credentials, or query strings to browsers.
    url = urlsplit(os.getenv("LIVEKIT_PUBLIC_URL", "").strip())
    if (
        not url.hostname
        or url.username
        or url.password
        or url.query
        or url.fragment
        or url.path not in ("", "/")
    ):
        raise HTTPException(503, "Set LIVEKIT_PUBLIC_URL to the public signalling origin")
    if url.scheme != "wss" and not (
        url.scheme == "ws" and url.hostname in {"localhost", "127.0.0.1"}
    ):
        raise HTTPException(503, "Secure LiveKit signalling required")
    return f"{url.scheme}://{url.netloc}"


def technician(state, person):
    return lookup({t["id"]: t for t in resources(state, "technicians")}, person, "technician")


def weather_window(order, log):
    if order["status"] in {"approved", "in_progress"}:
        return True
    report = log.get("report") or {}
    if order["status"] not in {"fixed", "closed"} or report.get("result") not in {
        "fixed",
        "closed",
    }:
        return False
    if not report.get("generated_at"):
        return False
    age = datetime.now(UTC) - datetime.fromisoformat(report["generated_at"])
    return timedelta(0) <= age < timedelta(minutes=30)


def validate_target(state, body):
    oid = body.work_order_id
    if body.kind == "manager":
        guard(body.person_id == "MANAGER", "Manager calls are office only")
        if oid:
            lookup(state["orders"], oid, "work order")
        return
    technician(state, body.person_id)
    order = lookup(state["orders"], oid, "work order")
    log = state["logs"].get(oid, {})
    guard(log.get("approved_at"), "Approval required")
    if body.kind == "dispatch":
        guard(
            order["status"] == "approved"
            and (log.get("dispatch") or {}).get("dispatch") != "accepted",
            "Dispatch unavailable",
        )
        guard(body.person_id not in log.get("decisions", {}), "Technician already responded")
        if log.get("assignment_proposal") and not log.get("dispatch"):
            guard(order["technician_id"] == body.person_id, "Wrong assignment")
    else:
        guard(order["technician_id"] == body.person_id, "Wrong technician")
        guard(
            order["status"] in {"approved", "in_progress"}
            or (
                body.kind == "weather"
                and (order["status"] == "handoff" or weather_window(order, log))
            ),
            "Order not active",
        )
        if state.get("operational"):
            guard(
                (log.get("dispatch") or {}).get("dispatch") == "accepted", "Dispatch not accepted"
            )


async def dispatch(call):
    metadata = json.dumps({k: call[k] for k in ("call_id", "kind", "work_order_id", "person_id")})
    async with (
        asyncio.timeout(15),
        api.LiveKitAPI(
            api_key=os.environ["LIVEKIT_API_KEY"], api_secret=os.environ["LIVEKIT_API_SECRET"]
        ) as client,
    ):
        await client.room.create_room(
            api.CreateRoomRequest(
                name=call["room"],
                metadata=metadata,
                empty_timeout=180,
                departure_timeout=30,
            )
        )
        try:
            await client.agent_dispatch.create_dispatch(
                api.CreateAgentDispatchRequest(
                    room=call["room"],
                    agent_name=call["agent_name"],
                    metadata=metadata,
                )
            )
        except Exception:
            await client.room.delete_room(api.DeleteRoomRequest(room=call["room"]))
            raise


def start_call(store, body, key=None):
    """Reserve before network IO; simultaneous retries cannot dispatch twice."""
    if key and len(key) > 150:
        raise HTTPException(422, "Invalid Idempotency-Key")
    cid = uuid4().hex
    agent, caller = AGENTS[body.kind]
    details = dict(
        body.model_dump(), call_id=cid, room=f"elo-{cid}", agent_name=agent, caller_name=caller
    )
    with store.edit() as state:
        calls = state.setdefault("calls", {})
        for prior in calls.values():
            same_target = all(prior[k] == v for k, v in body.model_dump().items())
            repeated = key and prior.get("key") == key
            if repeated:
                guard(same_target, "Idempotency key reused for a different call")
            if prior["status"] == "failed":
                continue
            if repeated or (not key and same_target and prior["expires_at"] > now()):
                guard(prior["status"] == "ringing" or prior["expires_at"] <= now(), "Call starting")
                if prior["status"] == "ringing":
                    return {k: prior[k] for k in (*details, "expires_at")}
        validate_target(state, body)
        if not enabled():
            raise HTTPException(503, "LiveKit is not configured")
        public_endpoint()
        calls[cid] = dict(details, status="starting", key=key, expires_at=expiry(30))
    try:
        asyncio.run(dispatch(details))
    except Exception:  # noqa: BLE001 - sanitize all provider errors at this boundary
        with store.edit() as state:
            state["calls"][cid]["status"] = "failed"
            state.emit("call_failed", "LiveKit dispatch failed", body.work_order_id)
        raise HTTPException(502, "LiveKit dispatch failed") from None
    details["expires_at"] = expiry(120)
    with store.edit() as state:
        state["calls"][cid].update(status="ringing", expires_at=details["expires_at"])
        if body.kind == "dispatch":
            pid = state["logs"][body.work_order_id].get("assignment_proposal")
            proposal = state.get("proposals", {}).get(pid)
            if proposal and proposal["technician_id"] == body.person_id:
                proposal["call_id"] = cid
        state.emit("incoming_call", f"{caller} → {body.person_id}", body.work_order_id)
        state["events"][-1].update(details)
    return details


@router.post("/calls")
def create_call(body: Call, request: Request):
    return start_call(request.app.state.store, body, request.headers.get("idempotency-key"))


@router.get("/call_token")
def call_token(call_id: str, request: Request):
    state = request.app.state.store.read()
    record = lookup(state.get("calls", {}), call_id, "call")
    person = request.state.worker or "MANAGER"
    if person != record["person_id"]:
        raise HTTPException(403, "Call belongs to another person")
    if record["status"] != "ringing" or record["expires_at"] <= now():
        raise HTTPException(410, "Call is no longer available")
    validate_target(state, Call(**{k: record[k] for k in Call.model_fields}))
    if not enabled():
        raise HTTPException(503, "LiveKit is not configured")
    url = public_endpoint()
    grants = api.VideoGrants(
        room_join=True,
        room=record["room"],
        can_publish_data=False,
        can_publish_sources=["microphone"] if person == "MANAGER" else ["microphone", "camera"],
    )
    token = (
        api.AccessToken()
        .with_identity(person)
        .with_grants(grants)
        .with_ttl(timedelta(seconds=90))
        .to_jwt()
    )
    return {"url": url, "token": token, "room": record["room"], "person_id": person}


def fingerprint(token):
    return hashlib.sha256(token.encode()).hexdigest()


@router.post("/worker_access")
def invite(body: Invitation, request: Request):
    token = secrets.token_urlsafe(32)
    until = expiry(1800)
    with request.app.state.store.edit() as state:
        technician(state, body.person_id)
        guard(body.person_id != "MANAGER", "Reserved identity")
        # Reissuing an invitation invalidates the previous link.
        state.setdefault("worker_access", {})[body.person_id] = {
            "digest": fingerprint(token),
            "expires_at": until,
        }
    return {"token": token, "expires_at": until}
