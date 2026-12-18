"""GridMind office API as LiveKit function tools for the Percept-1 agents.

FIELD_TOOLS run the repair call, DISPATCH_TOOLS assign and prepare approved jobs,
OFFICE_TOOLS are read-only. All use the field key, which cannot approve work.
"""

import base64
import asyncio
import os
import uuid
from pathlib import Path
from typing import Literal

import httpx
from dotenv import load_dotenv
from livekit.agents import ToolError, function_tool

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

import camera  # noqa: E402
import runtime  # noqa: E402
from watchdog import watch  # noqa: E402  (reads the same .env)

BASE = os.environ.get("GRIDMIND_API", "http://127.0.0.1:8765").rstrip("/")
client = httpx.AsyncClient(base_url=BASE, timeout=30)


def auth_headers():
    # Field credentials only. They cannot approve, clear stops or reach office routes.
    headers = {"Content-Type": "application/json"}
    token = os.environ.get("FIELD_API_KEY", "")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def bound_order(given=""):
    try:
        return runtime.order_id(given)
    except LookupError as exc:
        raise ToolError(str(exc)) from None


async def call(method, path, body=None):
    headers = auth_headers()
    if method == "POST":
        headers["Idempotency-Key"] = uuid.uuid4().hex
    # One retry covers a dropped connection or a cold start on the hosted API.
    # Writes keep the same Idempotency-Key, so a retry never records twice.
    for attempt in (1, 2):
        try:
            response = await client.request(method, path, json=body, headers=headers)
        except httpx.HTTPError as e:
            if attempt == 2:
                print(f"tool failed: {method} {path} -> {type(e).__name__}", flush=True)
                raise ToolError(f"The office system did not answer: {type(e).__name__}")
            await asyncio.sleep(1.5)
            continue
        if response.status_code in (502, 503, 504) and attempt == 1:
            await asyncio.sleep(1.5)
            continue
        break
    if response.status_code >= 400:
        try:
            detail = response.json().get("detail")
        except ValueError:
            detail = None
        if not isinstance(detail, str):
            detail = f"request refused with status {response.status_code}"
        print(f"tool refused: {method} {path} -> {response.status_code} {detail}", flush=True)
        raise ToolError(detail)
    return response.json()


# ---- field: lookups ----


@function_tool
async def get_work_order(id: str):
    """Look up the work order for this call. Use the id from the call metadata."""
    order = await call("GET", f"/work_order/{bound_order(id)}")
    watch.note_order(order)
    return order


@function_tool
async def get_tower(id: str):
    """Look up a tower and its repair history. Use the tower_id from the work order."""
    tower = await call("GET", f"/tower/{id}")
    watch.note_tower(tower)
    return tower


@function_tool
async def get_safety_checklist(work_order_id: str):
    """Get the safety checks for this call's work order. passed is null until logged."""
    return await call("GET", f"/safety_checklist/{bound_order(work_order_id)}")


@function_tool
async def get_procedure(id: str, n: int):
    """Get repair step n (first step is 1) of a procedure. Speak only its text."""
    return await call("GET", f"/procedure/{id}/step/{n}")


@function_tool
async def get_weather_alert(tower_id: str):
    """Next-hour gust check for a tower. alert true means stop, null means no forecast."""
    return await call("GET", f"/weather_alert/{tower_id}")


@function_tool
async def get_weather_forecast(tower_id: str):
    """Current wind and the next 30 minutes. A warning means climb down. It does not approve work."""
    return await call("GET", f"/weather_forecast/{tower_id}")


async def drone_findings(tower_id=None):
    data = await call("GET", "/dashboard")
    rows = [
        {
            k: f.get(k)
            for k in (
                "id",
                "tower_id",
                "defect",
                "severity",
                "confidence",
                "reason",
                "risk_score",
                "risk_reason",
                "fix_by",
                "needs_review",
            )
        }
        for f in data.get("findings", [])
        if f.get("defect") != "none"
    ]
    if tower_id:
        rows = [r for r in rows if r["tower_id"] == tower_id]
    return sorted(rows, key=lambda r: -(r.get("risk_score") or 0)), data


@function_tool
async def get_drone_finding(tower_id: str):
    """What the drone inspection reported for this tower: defect, severity, confidence and reason."""
    rows, _ = await drone_findings(tower_id)
    return rows or {"tower_id": tower_id, "findings": [], "note": "No drone defect on file"}


# ---- field: writes ----


@function_tool
async def log_check(work_order_id: str, check_id: str, passed: bool):
    """Log one safety check answer (C1, C2 or C3). A failed check moves the order to handoff."""
    return await call(
        "POST",
        "/log_check",
        {"work_order_id": bound_order(work_order_id), "check_id": check_id, "passed": passed},
    )


@function_tool
async def log_finding(work_order_id: str, finding: str, false_alarm: bool):
    """Log what was confirmed at the tower. Start the finding with 'Camera:' when you saw it on video."""
    oid = bound_order(work_order_id)
    saved = await call(
        "POST",
        "/log_finding",
        {"work_order_id": oid, "finding": finding, "false_alarm": false_alarm},
    )
    if false_alarm:
        watch.end()
    else:
        watch.begin(oid)
    return saved


@function_tool
async def handoff(work_order_id: str, who: str, reason: str):
    """Stop the job and refer it to a person. Records the request; it does not phone anyone."""
    saved = await call(
        "POST",
        "/handoff",
        {"work_order_id": bound_order(work_order_id), "who": who, "reason": reason},
    )
    watch.end()
    return saved


@function_tool
async def confirm_fix(work_order_id: str, parts: list[str], steps_done: list[int]):
    """Confirm the repair: parts used and every procedure step finished, for example [1, 2, 3]."""
    saved = await call(
        "POST",
        "/confirm_fix",
        {"work_order_id": bound_order(work_order_id), "parts": parts, "steps_done": steps_done},
    )
    watch.end()
    return saved


@function_tool
async def close_work_order(work_order_id: str):
    """Close the work order. Only after status fixed or false_alarm."""
    saved = await call(
        "POST", "/close_work_order", {"work_order_id": bound_order(work_order_id)}
    )
    watch.end()
    return saved


@function_tool
async def call_transcript(work_order_id: str, transcript: str):
    """File the room transcript. Captured room lines replace a summary. The close-up result is included."""
    text = runtime.transcript.render(transcript)
    if not text:
        raise ToolError("No transcript captured yet")
    saved = await call(
        "POST",
        "/call_transcript",
        {"work_order_id": bound_order(work_order_id), "transcript": text},
    )
    runtime.transcript.filed = True
    return saved


@function_tool
async def log_step(work_order_id: str, step: int):
    """Record one repair step as finished, only after the technician clearly says it is done. Steps go in order."""
    return await call(
        "POST", "/log_step", {"work_order_id": bound_order(work_order_id), "step": step}
    )


async def post_live_frame(jpeg: bytes):
    """Send one field-camera sample. The office keeps only the latest watch."""
    meta = runtime.job or {}
    order_id = meta.get("work_order_id")
    call_id = meta.get("call_id")
    if not isinstance(jpeg, (bytes, bytearray)) or not order_id or not call_id:
        return None
    return await call(
        "POST",
        "/live_frame",
        {
            "work_order_id": order_id,
            "call_id": call_id,
            "image": base64.b64encode(jpeg).decode("ascii"),
        },
    )


@function_tool
async def read_live_watch(work_order_id: str):
    """Latest powerline classification from camera samples on this call.

    watch is null until a frame has been analyzed. Speak only that classification.
    Do not invent a defect. A frame does not approve the work.
    """
    return await call("GET", f"/live_watch/{bound_order(work_order_id)}")


@function_tool
async def analyze_closeup(work_order_id: str):
    """Send the current camera frame to the office. Speak localization, each what_to_do step, and comparison. If safe_to_proceed is false, hand off and stop."""
    oid = bound_order(work_order_id)
    jpeg = await camera.capture_jpeg()
    if not jpeg:
        raise ToolError("No camera frame yet. Ask them to point the phone at the hardware and try again.")
    result = await call(
        "POST",
        "/closeup",
        {"work_order_id": oid, "image_base64": base64.b64encode(jpeg).decode("ascii")},
    )
    runtime.transcript.note_closeup(result)
    return result


@function_tool
async def report_defect(
    tower_id: str,
    defect: Literal["broken_insulator", "corrosion", "birds_nest", "missing_part"],
    severity: int,
    description: str,
):
    """File a NEW defect seen at the tower that is not this work order's defect. severity 1-5.
    It goes to the office review queue; it does not create a work order."""
    return await call(
        "POST",
        "/report_defect",
        {
            "tower_id": tower_id,
            "defect": defect,
            "severity": severity,
            "description": description,
            "reported_by": "field_agent",
        },
    )


# ---- dispatcher ----


@function_tool
async def list_approved_orders():
    """Approved work orders waiting for dispatch, most urgent first, with tower names."""
    rows, data = await drone_findings()
    risk = {r["id"].replace("F-", "WO-"): r.get("risk_score") or 0 for r in rows}
    towers = {t["id"]: t.get("name") for t in data.get("towers", [])}
    orders = [
        o | {"tower_name": towers.get(o["tower_id"]), "risk_score": risk.get(o["id"])}
        for o in data.get("orders", [])
        if o.get("status") == "approved"
    ]
    return sorted(orders, key=lambda o: -(o.get("risk_score") or 0)) or {
        "orders": [],
        "note": "No approved work orders. Approval is done by a person on the dashboard.",
    }


@function_tool
async def dispatch(work_order_id: str, technician_id: str, accepted: bool, reason: str = ""):
    """Record the technician's answer to the job offer. On decline, next_technician_id says who to offer it to next."""
    body = {
        "work_order_id": bound_order(work_order_id),
        "technician_id": runtime.person_id(technician_id) or technician_id,
        "accepted": accepted,
    }
    if reason:
        body["reason"] = reason
    return await call("POST", "/dispatch", body)


@function_tool
async def get_outage_windows(work_order_id: str):
    """Planned outage windows for the tower's grid section, with fix_by. The line must be off for the repair."""
    return await call("GET", f"/outage_windows/{bound_order(work_order_id)}")


@function_tool
async def book_outage(work_order_id: str, outage_id: str):
    """Book an available outage window that starts on or before fix_by."""
    return await call(
        "POST",
        "/book_outage",
        {"work_order_id": bound_order(work_order_id), "outage_id": outage_id},
    )


@function_tool
async def reserve_part(work_order_id: str):
    """Reserve the work order's part from stock. If reserved is false, it is out of stock."""
    return await call("POST", "/reserve_part", {"work_order_id": bound_order(work_order_id)})


@function_tool
async def purchase_request(work_order_id: str, part: str, quantity: int):
    """Record a purchase request for a part that is out of stock. It does not buy anything."""
    return await call(
        "POST",
        "/purchase_request",
        {"work_order_id": bound_order(work_order_id), "part": part, "quantity": quantity},
    )


# ---- office: read-only ----


@function_tool
async def get_risk_overview(limit: int = 5):
    """Today's riskiest drone findings, highest risk first, with tower names and work order status."""
    rows, data = await drone_findings()
    towers = {t["id"]: t.get("name") for t in data.get("towers", [])}
    orders = {o["id"]: o for o in data.get("orders", [])}
    top = []
    for r in rows[: max(1, min(limit, 10))]:
        # The pipeline names each order from its finding id, swapping the F- prefix for WO-.
        order = orders.get(r["id"].replace("F-", "WO-"), {})
        top.append(
            r
            | {
                "tower_name": towers.get(r["tower_id"]),
                "work_order_id": order.get("id"),  # None: no order yet (needs review)
                "work_order_status": order.get("status"),
            }
        )
    statuses = {}
    for o in data.get("orders", []):
        statuses[o["status"]] = statuses.get(o["status"], 0) + 1
    return {
        "mode": data.get("mode"),
        "photos_inspected": len(data.get("findings", [])),
        "defects_found": len(rows),
        "needs_review": sum(1 for r in rows if r.get("needs_review")),
        "work_orders_by_status": statuses,
        "top_risks": top,
    }


@function_tool
async def list_technicians():
    """Technicians the office can assign. Use the returned id in propose_assignment."""
    return await call("GET", "/technicians")


@function_tool
async def list_proposals():
    """Every assignment proposal. status proposed means a person still has to confirm it on the dashboard."""
    return await call("GET", "/proposals")


@function_tool
async def propose_assignment(finding_id: str, person_id: str):
    """Propose who should take one finding. Does not approve the work and does not change the order status."""
    return await call(
        "POST",
        "/propose_assignment",
        {"finding_id": finding_id, "person_id": person_id},
    )


FIELD_TOOLS = [
    get_work_order,
    get_tower,
    get_safety_checklist,
    get_drone_finding,
    analyze_closeup,
    read_live_watch,
    log_check,
    log_finding,
    get_procedure,
    log_step,
    get_weather_forecast,
    get_weather_alert,
    report_defect,
    handoff,
    confirm_fix,
    close_work_order,
    call_transcript,
]

OFFICE_TOOLS = [get_risk_overview, get_work_order, get_tower, get_weather_forecast]

@function_tool
async def assign_now(person_id: str, confirmed: bool, finding_id: str = "", tower_id: str = ""):
    """Assign one finding's work order to a technician on the manager's spoken decision.
    Only call after reading the choice back and hearing a clear yes; pass confirmed true.
    The dispatcher then rings that technician with the brief about 15 seconds later."""
    body = {"person_id": person_id, "confirmed": confirmed}
    focus = (runtime.job or {}).get("work_order_id")
    if focus:
        body["work_order_id"] = focus  # the call was started from this job
    if finding_id:
        body["finding_id"] = finding_id
    if tower_id:
        body["tower_id"] = tower_id
    return await call("POST", "/manager_assign", body)


MANAGER_TOOLS = [
    get_risk_overview,
    list_technicians,
    assign_now,
    propose_assignment,
    list_proposals,
    get_work_order,
]

DISPATCH_TOOLS = [
    list_approved_orders,
    get_work_order,
    get_tower,
    get_weather_forecast,
    dispatch,
    get_outage_windows,
    book_outage,
    reserve_part,
    purchase_request,
    handoff,
]
