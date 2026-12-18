"""Short-range advisories; these never replace the field weather safety check."""

from datetime import UTC, datetime
from math import isfinite
from time import time

import httpx
from fastapi import APIRouter, HTTPException, Request

from backend import field
from backend.calls import Call, start_call, weather_window
from backend.field import OrderRef, guard, lookup, resources

router = APIRouter()
PERIOD = 15 * 60
UNITS = {"time": "unixtime", "wind_gusts_10m": "km/h", "precipitation": "mm"}


def _reading(value) -> float:
    if type(value) not in (int, float) or not isfinite(value) or value < 0:
        raise ValueError("Invalid weather measurement")
    return float(value)


def _upcoming(data: dict) -> list[dict]:
    offset = data["utc_offset_seconds"]
    if type(offset) is not int or offset != 0 or data["minutely_15_units"] != UNITS:
        raise ValueError("Unexpected weather units or time offset")
    series = data["minutely_15"]
    if any(not isinstance(series[key], list) or len(series[key]) != 3 for key in UNITS):
        raise ValueError("Incomplete weather series")

    # Open-Meteo starts at the current quarter-hour. Check the UTC grid at
    # receipt so stale responses and gaps never produce a partial all-clear.
    start = int(time()) // PERIOD * PERIOD
    for i, stamp in enumerate(series["time"]):
        if type(stamp) is not int or stamp != start + i * PERIOD:
            raise ValueError("Unexpected forecast timestamp")
    return [
        {
            "time": datetime.fromtimestamp(stamp, UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "wind_gusts_10m": _reading(series["wind_gusts_10m"][i]),
            "precipitation": _reading(series["precipitation"][i]),
        }
        for i, stamp in enumerate(series["time"][1:], start=1)
    ]


def fetch_forecast(tower: dict) -> dict:
    """Return both upcoming 15-minute marks or a single unavailable advisory."""
    try:
        response = httpx.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": tower["lat"],
                "longitude": tower["lon"],
                "minutely_15": "wind_gusts_10m,precipitation",
                "forecast_minutely_15": 3,
                "timeformat": "unixtime",
                "timezone": "GMT",
                "wind_speed_unit": "kmh",
                "precipitation_unit": "mm",
            },
            timeout=5,
        )
        response.raise_for_status()
        forecast = _upcoming(response.json())
    except (httpx.HTTPError, KeyError, TypeError, ValueError, OverflowError):
        return {"tower_id": tower["id"], "source": "unavailable", "alert": None, "forecast": []}

    return {
        "tower_id": tower["id"],
        "source": "open-meteo",
        "alert": any(row["wind_gusts_10m"] > 50 or row["precipitation"] > 0 for row in forecast),
        "forecast": forecast,
    }


@router.get("/weather_forecast/{tower_id}")
def weather_forecast(tower_id: str, request: Request):
    state = request.app.state.store.read()
    tower = lookup(resources(state, "towers"), tower_id, "tower")
    if getattr(request.state, "field", False):
        return field.voice_forecast(request.app.state.store, tower)
    return fetch_forecast(tower)


def active_target(state, oid):
    order = lookup(state["orders"], oid, "work order")
    log = state["logs"].get(oid, {})
    guard(
        weather_window(order, log)
        and log.get("approved_at")
        and (log.get("dispatch") or {}).get("dispatch") == "accepted",
        "No active technician",
    )
    return order["tower_id"], order["technician_id"]


@router.post("/weather_watch")
def watch(body: OrderRef, request: Request):
    db = request.app.state.store
    oid = body.work_order_id
    state = db.read()
    tower, person = active_target(state, oid)
    result = fetch_forecast(lookup(resources(state, "towers"), tower, "tower"))
    with db.edit() as state:
        guard(active_target(state, oid) == (tower, person), "Assignment changed")
        alerts = state.setdefault("weather_advisories", {})
        if result["alert"] is False:
            alerts.pop(oid, None)
        if not result["alert"] or alerts.get(oid) == person:
            return result
        alerts[oid] = person
        state.emit("weather_advisory", "30 min · gusts above 50 km/h or precipitation", oid)
        key = f"weather-{state['sequence']}"
    try:
        start_call(
            db,
            Call(kind="weather", work_order_id=oid, person_id=person),
            key,
            reason="Gusts above 50 km/h or precipitation forecast within 30 minutes",
        )
    except HTTPException:
        with db.edit() as state:
            if state["weather_advisories"].get(oid) == person:
                del state["weather_advisories"][oid]
            state.emit("fallback", "Weather call unavailable · contact the crew directly", oid)
    return result
