"""Office-entered resources; no external bookings or procurement."""

from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

from backend.field import guard

router = APIRouter(prefix="/resources")
ResourceId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,40}$")]
Label = Annotated[str, StringConstraints(min_length=1, max_length=100, pattern=r"^[^<>\p{Cc}]+$")]


class Resource(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class Technician(Resource):
    id: ResourceId
    name: Label


class Tower(Resource):
    id: ResourceId
    name: Label
    section: Label
    lat: float = Field(strict=True, ge=-90, le=90)
    lon: float = Field(strict=True, ge=-180, le=180)
    age: int | None = Field(None, strict=True, ge=0)


class Outage(Resource):
    id: ResourceId
    section: Label
    start: AwareDatetime
    hours: int = Field(strict=True, gt=0)


class Stock(Resource):
    part: Literal["insulator", "coating", "fastener"]
    quantity: int = Field(strict=True, ge=0)


@router.post("/towers")
def add_tower(body: Tower, request: Request):
    with request.app.state.store.edit() as state:
        guard(body.id not in state["towers"], "Tower ID already registered")
        row = state["towers"][body.id] = dict(body.model_dump(), history=[])
        state.emit("resource", f"Tower registered · {body.id}")
        return row


@router.post("/technicians")
def add_technician(body: Technician, request: Request):
    with request.app.state.store.edit() as state:
        guard(
            not any(t["id"] == body.id for t in state["technicians"]),
            "Technician ID already registered",
        )
        state["technicians"].append(body.model_dump())
        state.emit("resource", f"Technician registered · {body.id}")
        return body


@router.post("/outages")
def add_outage(body: Outage, request: Request):
    with request.app.state.store.edit() as state:
        if body.start <= datetime.now(UTC):
            raise HTTPException(422, "Select a future start time")
        guard(
            any(t["section"] == body.section for t in state["towers"].values()),
            "Register a tower in this section first",
        )
        guard(not any(w["id"] == body.id for w in state["outages"]), "Window ID already registered")
        row = dict(
            body.model_dump(),
            start=body.start.astimezone(UTC).isoformat().replace("+00:00", "Z"),
            available=True,
        )
        state["outages"].append(row)
        state.emit("resource", f"Window registered · {body.id} · {body.section}")
        return row


@router.post("/stock")
def record_stock(body: Stock, request: Request):
    with request.app.state.store.edit() as state:
        if state["stock"].get(body.part) != body.quantity:
            state["stock"][body.part] = body.quantity
            state.emit("resource", f"Stock counted · {body.quantity} × {body.part}")
        return body
