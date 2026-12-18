"""Technician dashboard. Only that person's orders and towers already on the board."""

import os

from fastapi import HTTPException

from backend.access import paid_enabled
from backend.calls import enabled
from backend.closeups import public_watch
from backend.field import describe, resources


def _catalog(db, state):
    from backend.pipeline import mock

    catalog = mock["towers"] if db.demo else state.get("towers") or {}
    if isinstance(catalog, dict):
        return catalog
    return {item["id"]: item for item in catalog if isinstance(item, dict) and item.get("id")}


def _shown_tower(tower, tower_id):
    if not isinstance(tower, dict):
        return None
    shown = {
        key: tower[key]
        for key in ("id", "name", "section", "lat", "lon")
        if tower.get(key) is not None
    }
    if "id" not in shown and tower_id:
        shown["id"] = tower_id
    return shown or None


def current_place(orders, towers_by_id):
    """Where the technician should be: the active job's recorded tower, if any."""
    active = [order for order in orders if order.get("status") == "in_progress"]
    if not active:
        active = [order for order in orders if order.get("status") == "approved"]
    if not active:
        return None
    active.sort(key=lambda order: order.get("approved_at") or "", reverse=True)
    order = active[0]
    tower_id = order.get("tower_id")
    return {
        "work_order_id": order["id"],
        "status": order.get("status"),
        "defect": order.get("defect"),
        "tower_id": tower_id,
        "tower": _shown_tower(towers_by_id.get(tower_id), tower_id),
    }


def crew_view(db, state, person):
    roster = {item.get("id"): item for item in resources(state, "technicians")}
    who = roster.get(person)
    if not who:
        raise HTTPException(401, "Technician is not on the roster")
    orders = []
    for order in state.get("orders", {}).values():
        if order.get("technician_id") != person:
            continue
        log = state.get("logs", {}).get(order["id"], {})
        orders.append({**describe(state, order), "channel": log.get("channel")})
    towers_by_id = _catalog(db, state)
    used = []
    seen = set()
    for order in orders:
        tower_id = order.get("tower_id")
        if tower_id in towers_by_id and tower_id not in seen:
            seen.add(tower_id)
            used.append(towers_by_id[tower_id])
    watches = [
        public_watch(row)
        for row in (state.get("watches") or {}).values()
        if row.get("person_id") == person
    ]
    watch = max(watches, key=lambda row: row.get("at") or "", default=None)
    return {
        "role": "technician",
        "person_id": person,
        "name": who.get("name") or person,
        "orders": orders,
        "towers": used,
        "place": current_place(orders, towers_by_id),
        "watch": watch,
        "calls_enabled": enabled() and bool(os.getenv("LIVEKIT_PUBLIC_URL")),
        "paid_enabled": paid_enabled(),
        "workspace": "demo" if db.demo else "operational",
        "demo": db.demo,
        "events": [
            event
            for event in (state.get("events") or [])
            if event.get("person_id") == person
        ][-20:],
    }
