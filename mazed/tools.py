"""GridMind office API as LiveKit function tools for the Percept-1 agents.

FIELD_TOOLS mirror mazed/actions.md, plus get_drone_finding for the camera check.
OFFICE_TOOLS are read-only. Neither list can approve a work order.
"""

import os

import httpx
from livekit.agents import ToolError, function_tool

from watchdog import watch

BASE = os.environ.get("GRIDMIND_API", "https://nesa-dusky.vercel.app").rstrip("/")
client = httpx.AsyncClient(
    base_url=BASE, timeout=20, headers={"Content-Type": "application/json"}
)


async def call(method, path, body=None):
    try:
        response = await client.request(method, path, json=body)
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
    get_weather_alert,
    handoff,
    confirm_fix,
    close_work_order,
    call_transcript,
]

OFFICE_TOOLS = [get_risk_overview, get_work_order, get_tower, get_weather_alert]
