"""GridMind office API as LiveKit function tools for the Percept-1 agents.

FIELD_TOOLS run the repair call, DISPATCH_TOOLS assign and prepare approved jobs,
OFFICE_TOOLS are read-only. All use the field key, which cannot approve work.
"""

import os
import uuid
from pathlib import Path
from typing import Literal

import httpx
from dotenv import load_dotenv
from livekit.agents import ToolError, function_tool

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from watchdog import watch  # noqa: E402  (reads the same .env)

BASE = os.environ.get("GRIDMIND_API", "http://127.0.0.1:8765").rstrip("/")
# Field credentials only. They cannot approve, clear stops or reach office routes.
HEADERS = {
    "Content-Type": "application/json",
    "Authorization": f"Bearer {os.environ.get('FIELD_API_KEY', '')}",
}
client = httpx.AsyncClient(base_url=BASE, timeout=20, headers=HEADERS)


async def call(method, path, body=None):
    headers = {"Idempotency-Key": uuid.uuid4().hex} if method == "POST" else None
    try:
        response = await client.request(method, path, json=body, headers=headers)
    except httpx.HTTPError as e:
        raise ToolError(f"The office system did not answer: {type(e).__name__}")
    if response.status_code >= 400:
        try:
            detail = response.json().get("detail")
        except ValueError:
            detail = None
        if not isinstance(detail, str):
            detail = f"request refused with status {response.status_code}"
        raise ToolError(detail)
    return response.json()


# ---- field: lookups ----


@function_tool
async def get_work_order(id: str):
    """Look up a work order, for example WO-001."""
    order = await call("GET", f"/work_order/{id}")
    watch.note_order(order)
    return order


@function_tool
async def get_tower(id: str):
    """Look up a tower and its repair history, for example T-001."""
    tower = await call("GET", f"/tower/{id}")
    watch.note_tower(tower)
    return tower


@function_tool
async def get_safety_checklist(work_order_id: str):
    """Get the safety checks for a work order. passed is null until logged."""
    return await call("GET", f"/safety_checklist/{work_order_id}")


@function_tool
async def get_procedure(id: str, n: int):
    """Get repair step n (first step is 1) of a procedure. Speak only its text."""
    return await call("GET", f"/procedure/{id}/step/{n}")


@function_tool
async def get_weather_alert(tower_id: str):
    """Next-hour gust check for a tower. alert true means stop, null means no forecast."""
    return await call("GET", f"/weather_alert/{tower_id}")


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
        {"work_order_id": work_order_id, "check_id": check_id, "passed": passed},
    )


@function_tool
async def log_finding(work_order_id: str, finding: str, false_alarm: bool):
    """Log what was confirmed at the tower. Start the finding with 'Camera:' when you saw it on video."""
    saved = await call(
        "POST",
        "/log_finding",
        {"work_order_id": work_order_id, "finding": finding, "false_alarm": false_alarm},
    )
    if false_alarm:
        watch.end()
    else:
        watch.begin(work_order_id)
    return saved


@function_tool
async def handoff(work_order_id: str, who: str, reason: str):
    """Stop the job and refer it to a person. Records the request; it does not phone anyone."""
    saved = await call(
        "POST",
        "/handoff",
        {"work_order_id": work_order_id, "who": who, "reason": reason},
    )
    watch.end()
    return saved


@function_tool
async def confirm_fix(work_order_id: str, parts: list[str], steps_done: list[int]):
    """Confirm the repair: parts used and every procedure step finished, for example [1, 2, 3]."""
    saved = await call(
        "POST",
        "/confirm_fix",
        {"work_order_id": work_order_id, "parts": parts, "steps_done": steps_done},
    )
    watch.end()
    return saved


@function_tool
async def close_work_order(work_order_id: str):
    """Close the work order. Only after status fixed or false_alarm."""
    saved = await call("POST", "/close_work_order", {"work_order_id": work_order_id})
    watch.end()
    return saved


@function_tool
async def call_transcript(work_order_id: str, transcript: str):
    """File the call transcript as the repair report. Does not change the order status."""
    return await call(
        "POST",
        "/call_transcript",
        {"work_order_id": work_order_id, "transcript": transcript},
    )


@function_tool
async def log_step(work_order_id: str, step: int):
    """Record one repair step as finished, only after the technician clearly says it is done. Steps go in order."""
    return await call("POST", "/log_step", {"work_order_id": work_order_id, "step": step})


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
    body = {"work_order_id": work_order_id, "technician_id": technician_id, "accepted": accepted}
    if reason:
        body["reason"] = reason
    return await call("POST", "/dispatch", body)


@function_tool
async def get_outage_windows(work_order_id: str):
    """Planned outage windows for the tower's grid section, with fix_by. The line must be off for the repair."""
    return await call("GET", f"/outage_windows/{work_order_id}")


@function_tool
async def book_outage(work_order_id: str, outage_id: str):
    """Book an available outage window that starts on or before fix_by."""
    return await call(
        "POST", "/book_outage", {"work_order_id": work_order_id, "outage_id": outage_id}
    )


@function_tool
async def reserve_part(work_order_id: str):
    """Reserve the work order's part from stock. If reserved is false, it is out of stock."""
    return await call("POST", "/reserve_part", {"work_order_id": work_order_id})


@function_tool
async def purchase_request(work_order_id: str, part: str, quantity: int):
    """Record a purchase request for a part that is out of stock. It does not buy anything."""
    return await call(
        "POST",
        "/purchase_request",
        {"work_order_id": work_order_id, "part": part, "quantity": quantity},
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
        # The pipeline names each order after its finding: F-001 -> WO-001.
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


FIELD_TOOLS = [
    get_work_order,
    get_tower,
    get_safety_checklist,
    get_drone_finding,
    log_check,
    log_finding,
    get_procedure,
    log_step,
    get_weather_alert,
    report_defect,
    handoff,
    confirm_fix,
    close_work_order,
    call_transcript,
]

OFFICE_TOOLS = [get_risk_overview, get_work_order, get_tower, get_weather_alert]

DISPATCH_TOOLS = [
    list_approved_orders,
    get_work_order,
    get_tower,
    get_weather_alert,
    dispatch,
    get_outage_windows,
    book_outage,
    reserve_part,
    purchase_request,
    handoff,
]
