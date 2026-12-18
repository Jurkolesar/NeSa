"""Human dispatch decisions and recorded evidence control work transitions."""

import base64
import hashlib
import io
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints

from backend.pipeline import mock, towers
from backend.storage import now
from backend.workflow import CHECKS, PROCEDURES
from vision.rank import fetch_weather, half_hour

router = APIRouter()
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
StepNumber = Annotated[int, Field(strict=True, ge=1)]


class OrderRef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    work_order_id: Text


class Check(OrderRef):
    check_id: Text
    passed: StrictBool


class Finding(OrderRef):
    finding: Text
    false_alarm: StrictBool


class Step(OrderRef):
    step: StepNumber


class Clearance(OrderRef):
    reason: Text


class Handoff(Clearance):
    who: Text


class Fix(OrderRef):
    parts: list[Text] = Field(max_length=50)
    steps_done: list[StepNumber] = Field(max_length=50)


class Transcript(OrderRef):
    transcript: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32000)
    ]


def lookup(rows, key, label):
    if key not in rows:
        raise HTTPException(404, f"Unknown {label}")
    return rows[key]


def guard(condition, reason):
    if not condition:
        raise HTTPException(409, reason)


def log_for(state, oid):
    log = state["logs"].setdefault(oid, {})
    for key in ("findings", "steps_done", "parts", "step_log"):
        log.setdefault(key, [])
    log.setdefault("checks", {})
    for key in ("handoff", "approved_at", "weather"):
        log.setdefault(key, None)
    log.setdefault("weather_stop", False)
    return log


def resources(state, key):
    """An empty live registry is authoritative, even for IDs shared with the demo."""
    if state.get("operational"):
        return state[key]
    return towers if key == "towers" else mock[key]


def total(order):
    return len(PROCEDURES[order["procedure_id"]])


def describe(state, order):
    log = log_for(state, order["id"])
    done = log["steps_done"]
    return {
        **order,
        "steps_done": done,
        "total_steps": total(order),
        "next_step": len(done) + 1
        if len(done) < total(order) and order["status"] not in {"closed", "false_alarm"}
        else None,
        "safety_checks": list(log["checks"].values()),
        "weather_stop": log.get("weather_stop", False),
        "approved_at": log.get("approved_at"),
        "findings": [f["finding"] for f in log["findings"]],
        "parts": log["parts"],
        "weather": log.get("weather"),
        "handoff": log.get("handoff"),
        "proposal": next(
            (
                item
                for item in state.get("proposals", [])
                if item.get("work_order_id") == order["id"]
            ),
            None,
        ),
        **{key: log.get(key) for key in ("dispatch", "outage", "reservation", "purchase_request")},
    }


def check_mode(request, state):
    if state.get("operational") and (
        request.state.simulated or request.headers.get("x-demo-call") == "1"
    ):
        raise HTTPException(403, "Simulated calls are disabled in the operational workspace")
    if request.state.simulated and state["mode"] != "demo":
        raise HTTPException(403, "Simulation is only available for the demo batch")


def bind_call(request, state, log):
    check_mode(request, state)
    kind = "simulation" if request.state.simulated else "field"
    guard(log.setdefault("channel", kind) == kind, "Cannot mix simulation and technician calls")


def receipt(request, state, body):
    key = request.headers.get("idempotency-key")
    digest = hashlib.sha256((request.url.path + body.model_dump_json()).encode()).hexdigest()
    if not key:
        return None, digest, None
    if len(key) > 150 or not key.strip():
        raise HTTPException(422, "Invalid Idempotency-Key")
    previous = state["receipts"].get(key)
    if previous:
        guard(previous["digest"] == digest, "Idempotency key reused for different action")
    return key, digest, previous


def remember(state, key, digest, result):
    if key:
        state["receipts"][key] = {"digest": digest, "result": result}
    return result


@router.get("/work_order/{id}")
def work_order(id: str, request: Request):
    with request.app.state.store.edit() as state:
        check_mode(request, state)
        order = lookup(state["orders"], id, "work order")
        state.emit("work_order", "Work order retrieved", id)
        return describe(state, order)


@router.get("/tower/{id}")
def tower(id: str, request: Request):
    with request.app.state.store.edit() as state:
        check_mode(request, state)
        row = lookup(resources(state, "towers"), id, "tower")
        state.emit("tower", f"Tower history · {id}")
    return row


@router.get("/procedure/{id}/step/{n}")
def procedure(id: str, n: int, request: Request):
    steps = lookup(PROCEDURES, id, "procedure")
    if not 1 <= n <= len(steps):
        raise HTTPException(404, "Unknown step")
    with request.app.state.store.edit() as state:
        check_mode(request, state)
        state.emit("procedure", f"{id} · Step {n} retrieved")
    return {"procedure_id": id, "step": n, "total": len(steps), "text": steps[n - 1]}


@router.get("/safety_checklist/{work_order_id}")
def checklist(work_order_id: str, request: Request):
    with request.app.state.store.edit() as state:
        check_mode(request, state)
        lookup(state["orders"], work_order_id, "work order")
        recorded = log_for(state, work_order_id)["checks"]
        state.emit("safety_checklist", "Safety checklist retrieved", work_order_id)
        return {
            "work_order_id": work_order_id,
            "checks": [
                {"id": key, "text": text, "passed": recorded.get(key, {}).get("passed")}
                for key, text in CHECKS.items()
            ],
        }


def fresh(log):
    reading = log.get("weather")
    if not reading or reading["alert"] is not False:
        return False
    age = datetime.now(UTC) - datetime.fromisoformat(reading["timestamp"])
    return timedelta(0) <= age < timedelta(minutes=15)


@router.get("/weather_alert/{tower_id}")
def weather_alert(tower_id: str, request: Request, debug: bool = False):
    # Resolve the registered coordinates before network I/O, outside the write lock.
    snapshot = request.app.state.store.read()
    check_mode(request, snapshot)
    if debug and snapshot.get("operational"):
        raise HTTPException(403, "Debug weather is disabled in the operational workspace")
    tower = lookup(resources(snapshot, "towers"), tower_id, "tower")
    if debug:
        gusts, source = None, "debug"
    elif request.state.simulated:
        # Explicit field simulation, distinct from the historical risk forecast.
        gusts, source = 24, "simulation"
    else:
        forecast = fetch_weather(tower)
        gusts, source = forecast["next_hour_gusts"], forecast["source"]
    alert = True if debug else None if gusts is None else gusts > 50
    reason = (
        "Demo alert"
        if debug
        else "Forecast unavailable"
        if alert is None
        else "Forecast gusts exceed 50 km/h"
        if alert
        else "No gust alert"
    )
    result = {
        "tower_id": tower_id,
        "alert": alert,
        "gusts_kmh": gusts,
        "reason": reason,
        "source": source,
    }
    with request.app.state.store.edit() as state:
        check_mode(request, state)
        guard(
            state.get("operational") == snapshot.get("operational")
            and resources(state, "towers").get(tower_id) == tower,
            "Tower changed; refresh weather",
        )
        state.emit("weather_alert", f"{tower_id} · {reason}")
        for oid, order in state["orders"].items():
            if order["tower_id"] != tower_id or order["status"] not in {
                "approved",
                "in_progress",
                "handoff",
                "fixed",
            }:
                continue
            log = log_for(state, oid)
            if source == "simulation" and log.get("channel") != "simulation":
                continue
            log["weather"] = {**result, "timestamp": now()}
            log["weather_step"] = len(log["steps_done"])
            if alert is not False:
                log["weather_stop"] = True
                log["stop_reason"] = reason
                log["handoff"] = log.get("handoff") or {"who": "Duty engineer", "reason": reason}
                order["status"] = "handoff"
                state.emit("weather_stop", f"Work stopped: {reason}", oid)
    return result


def checked(log):
    return all(log["checks"].get(key, {}).get("passed") is True for key in CHECKS)


def apply_action(state, order, log, body, tool):
    oid = order["id"]
    status = order["status"]
    operational = state.get("operational")
    dispatch = log.get("dispatch") or {}
    accepted = (
        dispatch.get("dispatch") == "accepted"
        and order.get("technician_id") is not None
        and dispatch.get("technician_id") == order["technician_id"]
    )

    def change(new, message):
        order["status"] = new
        state.emit(tool, message, oid)
        return {"work_order_id": oid, "status": new}

    if tool == "approve":
        guard(not state["job"], "Inspection in progress")
        guard(status == "pending", "Not pending approval")
        lookup(resources(state, "towers"), order["tower_id"], "tower")
        log["approved_at"] = now()
        if operational:
            return change("approved", "Office approval recorded · human supervision required")
        return change("approved", "Approved by office · simulated release only")
    if tool == "handoff":
        guard(
            status in {"pending", "approved", "in_progress", "handoff"},
            "Cannot hand off this order",
        )
        handoff = {"who": body.who, "reason": body.reason}
        if log.get("handoff") == handoff:
            return {"work_order_id": oid, "status": "handoff"}
        if not log.get("weather_stop"):
            log["manual_stop"] = True
        log["handoff"] = handoff
        return change("handoff", f"{body.who}: {body.reason}")
    if tool == "clear_stop":
        guard(
            status == "handoff" and log.get("weather_stop") and log.get("approved_at"),
            "No eligible weather stop",
        )
        guard(
            not log.get("manual_stop") and all(c["passed"] for c in log["checks"].values()),
            "Independent safety handoff remains active",
        )
        guard(
            fresh(log) and log["weather"]["source"] == "open-meteo",
            "Refresh the live forecast; a non-alert reading is required",
        )
        log["weather_stop"] = False
        log.pop("handoff", None)
        log["checks"].pop("C3", None)
        if operational and not accepted:
            return change(
                "approved", f"Office cleared weather hold · awaiting dispatch: {body.reason}"
            )
        return change("in_progress", f"Office cleared weather hold · recheck C3: {body.reason}")

    guard(log.get("approved_at"), "Approval required")
    if operational:
        guard(accepted, "Awaiting technician acceptance")
        guard(
            any(t["id"] == order["technician_id"] for t in state["technicians"]),
            "Assigned technician is not registered",
        )
    else:
        guard(dispatch.get("dispatch") != "declined", "Awaiting technician acceptance")
    if tool == "close_work_order":
        guard(
            status in {"fixed", "false_alarm"} and not log.get("weather_stop"), "Not ready to close"
        )
        guard(checked(log), "Complete safety checks first")
        if status == "fixed":
            guard(len(log["step_log"]) == total(order), "Missing recorded steps")
        return change("closed", "Work order closed")

    if tool == "log_finding":
        for previous in log["findings"]:
            if previous["finding"] == body.finding and previous["false_alarm"] == body.false_alarm:
                return previous
    guard(
        status in {"approved", "in_progress"} and not log.get("weather_stop"),
        "Work is not released",
    )
    if tool == "log_check":
        lookup(CHECKS, body.check_id, "check")
        previous = log["checks"].get(body.check_id)
        if previous and previous["passed"] == body.passed:
            return {"work_order_id": oid, **previous}
        entry = {"check_id": body.check_id, "passed": body.passed, "timestamp": now()}
        log["checks"][body.check_id] = entry
        if not body.passed:
            log["manual_stop"] = True
            log["handoff"] = {"who": "Duty engineer", "reason": f"{body.check_id} failed"}
        change(
            "in_progress" if body.passed else "handoff",
            f"{body.check_id} {'passed' if body.passed else 'failed · handoff required'}",
        )
        return {"work_order_id": oid, **entry}

    guard(checked(log), "Complete safety checks first")
    if tool == "log_finding":
        guard(
            not body.false_alarm or not log["steps_done"], "Cannot dismiss a repair already started"
        )
        entry = {**body.model_dump(), "timestamp": now()}
        log["findings"].append(entry)
        change("false_alarm" if body.false_alarm else "in_progress", body.finding)
        return entry

    guard(log["findings"], "Record the finding first")
    done = log["steps_done"]
    if tool == "log_step" and body.step in done:
        return {
            "work_order_id": oid,
            **log["step_log"][body.step - 1],
            "next_step": len(done) + 1 if len(done) < total(order) else None,
        }
    guard(fresh(log), "Refresh weather before proceeding")
    if tool == "log_step":
        guard(
            body.step == len(done) + 1 and body.step <= total(order), "Log the next step in order"
        )
        if body.step in {1, total(order)}:
            guard(log["weather_step"] == len(done), "Refresh weather before this step")
        entry = {"step": body.step, "timestamp": now()}
        done.append(body.step)
        log["step_log"].append(entry)
        change("in_progress", f"Step {body.step} of {total(order)} recorded")
        return {
            "work_order_id": oid,
            **entry,
            "next_step": body.step + 1 if body.step < total(order) else None,
        }
    guard(
        tool == "confirm_fix"
        and done == body.steps_done == list(range(1, total(order) + 1))
        and len(log["step_log"]) == total(order),
        "Record every step before confirming",
    )
    log["parts"] = body.parts
    if operational:
        return change("fixed", "Technician reported repair · not a return-to-service authorization")
    return change("fixed", "Simulated repair confirmed")


def write(request, body):
    tool = request.url.path.strip("/")
    with request.app.state.store.edit() as state:
        order = lookup(state["orders"], body.work_order_id, "work order")
        log = log_for(state, order["id"])
        if tool in {"approve", "clear_stop"}:
            check_mode(request, state)
        else:
            bind_call(request, state, log)
        key, digest, previous = receipt(request, state, body)
        if previous:
            return previous["result"]
        result = apply_action(state, order, log, body, tool)
        return remember(state, key, digest, result)


@router.post("/approve")
def approve(request: Request, body: OrderRef):
    return write(request, body)


@router.post("/log_check")
def log_check(request: Request, body: Check):
    return write(request, body)


@router.post("/log_finding")
def log_finding(request: Request, body: Finding):
    return write(request, body)


@router.post("/log_step")
def log_step(request: Request, body: Step):
    return write(request, body)


@router.post("/handoff")
def handoff(request: Request, body: Handoff):
    return write(request, body)


@router.post("/clear_stop")
def clear_stop(request: Request, body: Clearance):
    return write(request, body)


@router.post("/confirm_fix")
def confirm(request: Request, body: Fix):
    return write(request, body)


@router.post("/close_work_order")
def close(request: Request, body: OrderRef):
    return write(request, body)


class Assignment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    finding_id: Text
    person_id: Text


class Closeup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    work_order_id: Text
    image_base64: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4_000_000)
    ]


class OutboundCall(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["weather"]
    work_order_id: Text | None = None
    person_id: Text | None = None
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None


def _people():
    return {row["id"]: row["name"] for row in mock["technicians"]}


def _finding(state, finding_id):
    for row in state["findings"]:
        if row["id"] == finding_id:
            return row
    raise HTTPException(404, "Unknown finding")


def _jpeg(encoded):
    try:
        raw = base64.b64decode(encoded, validate=True)
    except ValueError:
        raise HTTPException(422, "JPEG required") from None
    if not raw.startswith(b"\xff\xd8") or len(raw) > 3_000_000:
        raise HTTPException(422, "JPEG required")
    from PIL import Image, UnidentifiedImageError

    try:
        image = Image.open(io.BytesIO(raw))
        image.load()
    except (UnidentifiedImageError, OSError):
        raise HTTPException(422, "JPEG required") from None
    if image.format != "JPEG":
        raise HTTPException(422, "JPEG required")
    return raw, image.size


def _closeup_body(order, finding, size, classified=None):
    drone = {
        "defect": (finding or order)["defect"],
        "severity": (finding or order)["severity"],
        "reason": (finding or {}).get("reason") or "",
    }
    steps = list(mock["procedures"][order["procedure_id"]])
    if not classified or classified.get("source") != "grok":
        return {
            "work_order_id": order["id"],
            "localization": (
                f"Frame received ({size[0]}×{size[1]}). "
                "It was not classified, so it is not clearance to work."
            ),
            "what_to_do": steps,
            "safe_to_proceed": False,
            "drone": drone,
            "comparison": "No classified close-up to set beside the drone finding.",
        }
    same = classified["defect"] == drone["defect"] and not classified.get("needs_review")
    safe = bool(same and classified.get("confidence", 0) >= 0.6)
    return {
        "work_order_id": order["id"],
        "localization": classified["reason"],
        "what_to_do": steps,
        "safe_to_proceed": safe,
        "drone": drone,
        "comparison": (
            f"Close-up says {classified['defect']}. The drone finding says {drone['defect']}."
        ),
    }


@router.get("/technicians")
def technicians(request: Request):
    with request.app.state.store.edit() as state:
        check_mode(request, state)
        state.emit("technicians", "Roster read")
        return {"technicians": mock["technicians"]}


@router.get("/proposals")
def list_proposals(request: Request):
    with request.app.state.store.edit() as state:
        check_mode(request, state)
        return {"proposals": list(state.get("proposals", []))}


@router.post("/propose_assignment")
def propose_assignment(request: Request, body: Assignment):
    with request.app.state.store.edit() as state:
        check_mode(request, state)
        key, digest, previous = receipt(request, state, body)
        if previous:
            return previous["result"]
        finding = _finding(state, body.finding_id)
        guard(body.person_id in _people(), "Unknown technician")
        order_id = body.finding_id.replace("F-", "WO-", 1)
        if order_id not in state["orders"]:
            order_id = None
        proposals = state.setdefault("proposals", [])
        current = next((item for item in proposals if item["finding_id"] == body.finding_id), None)
        result = {
            "finding_id": body.finding_id,
            "work_order_id": order_id,
            "person_id": body.person_id,
            "person_name": _people()[body.person_id],
            "defect": finding["defect"],
            "status": "proposed",
        }
        if current and current["person_id"] == body.person_id:
            return remember(state, key, digest, current)
        if current:
            proposals.remove(current)
        proposals.append(result)
        state.emit(
            "propose_assignment",
            f"{body.finding_id} proposed for {body.person_id}",
            order_id,
        )
        return remember(state, key, digest, result)


@router.get("/weather_forecast/{tower_id}")
def weather_forecast(tower_id: str, request: Request):
    tower = lookup(towers, tower_id, "tower")
    report = half_hour(tower)
    with request.app.state.store.edit() as state:
        check_mode(request, state)
        state.emit("weather_forecast", f"{tower_id} · {report['source']}")
    return report


@router.post("/closeup")
def closeup(request: Request, body: Closeup):
    raw, size = _jpeg(body.image_base64)
    with request.app.state.store.edit() as state:
        check_mode(request, state)
        order = lookup(state["orders"], body.work_order_id, "work order")
        log = log_for(state, order["id"])
        bind_call(request, state, log)
        key, digest, previous = receipt(request, state, body)
        if previous:
            return previous["result"]
        finding_id = order["id"].replace("WO-", "F-", 1)
        finding = next((row for row in state["findings"] if row["id"] == finding_id), None)
        classified = None
        from backend.access import paid_enabled

        if paid_enabled():
            from tempfile import NamedTemporaryFile

            from vision.inspect import inspect_photo

            with NamedTemporaryFile(suffix=".jpg") as handle:
                handle.write(raw)
                handle.flush()
                from pathlib import Path

                classified = inspect_photo(Path(handle.name))
        result = _closeup_body(order, finding, size, classified)
        state.emit("closeup", f"Close-up on {order['id']}", order["id"])
        return remember(state, key, digest, result)


@router.post("/calls")
def calls(request: Request, body: OutboundCall):
    with request.app.state.store.edit() as state:
        check_mode(request, state)
        key, digest, previous = receipt(request, state, body)
        if previous:
            return previous["result"]
        if body.work_order_id:
            orders = [lookup(state["orders"], body.work_order_id, "work order")]
        else:
            orders = [order for order in state["orders"].values() if order["status"] == "in_progress"]
        guard(orders, "No job is in progress")
        made = []
        book = state.setdefault("calls", [])
        for order in orders:
            guard(order["status"] == "in_progress", "Work is not in progress")
            person = body.person_id or order.get("technician_id")
            guard(person in _people(), "Unknown technician")
            recent = next(
                (
                    item
                    for item in reversed(book)
                    if item["work_order_id"] == order["id"]
                    and item["kind"] == "weather"
                    and item["status"] == "requested"
                ),
                None,
            )
            if recent:
                made.append(recent)
                continue
            record = {
                "kind": "weather",
                "work_order_id": order["id"],
                "person_id": person,
                "person_name": _people()[person],
                "tower_id": order["tower_id"],
                "reason": body.reason or "Weather warning",
                "status": "requested",
                "timestamp": now(),
            }
            book.append(record)
            state.emit("calls", f"Weather call for {person}", order["id"])
            made.append(record)
        result = {"calls": made}
        return remember(state, key, digest, result)
