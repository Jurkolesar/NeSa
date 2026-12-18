"""Field agent: Percept-1 hears the technician and sees their phone camera.

The worker name is field. work_order_id and person_id come from room metadata.
Run all three workers with:  .venv/bin/python mazed/run_all.py
"""

import asyncio
import os
from pathlib import Path

from dotenv import load_dotenv
from livekit.agents import AgentServer, JobContext, cli
from livekit.plugins import mazed

import camera
import runtime
from tools import (
    FIELD_TOOLS,
    ToolError,
    call_transcript,
    get_drone_finding,
    get_tower,
    get_weather_forecast,
    get_work_order,
    handoff,
    list_technicians,
    post_live_frame,
)
from watchdog import attach, forecast_speech, watch

HERE = Path(__file__).parent
load_dotenv(HERE.parent / ".env")

base = (HERE / "system_prompt.md").read_text()
base = base.split("\n", 3)[3] if base.startswith("# ") else base
CAMERA = (HERE / "camera_prompt.md").read_text()
if os.getenv("ELO_SAFETY_CHECKS", "on").strip().lower() == "off":
    # Demo setting: no spoken checklist. The office API skips the gate and reports say so.
    start = base.find("## Safety gate")
    end = base.find("\n## ", start + 1)
    if start != -1:
        base = base[:start] + base[end + 1 :] if end != -1 else base[:start]
    base += "\n\nDo not ask safety checklist questions on this call. Go straight to the defect.\n"
INSTRUCTIONS = base + "\n\n" + CAMERA
WEATHER_INSTRUCTIONS = """You are the Elostirion field agent on a weather call.

Say only the warning in the call metadata, and tell the technician to climb down now.
Do not ask questions. Do not start a checklist, a repair, or a close-up.
The process records the handoff and the transcript and then ends the call.
"""

server = AgentServer()


async def connect(ctx: JobContext):
    early = []
    assigned = getattr(ctx, "job", None)
    pending = getattr(assigned, "room", None) if assigned is not None else None
    if pending is not None:
        early.append(getattr(pending, "metadata", None))
    await ctx.connect()
    sources = list(early)
    if ctx.room is not None:
        sources.append(getattr(ctx.room, "metadata", None))
    runtime.begin_call(*sources)
    camera.room = ctx.room
    return runtime.job


async def speak_forecast(percept):
    order = await get_work_order("")
    try:
        report = await get_weather_forecast(order["tower_id"])
    except ToolError:
        report = {"warning": {"kind": "unavailable", "reason": "Forecast unavailable"}}
    line, warning = forecast_speech(report)
    await percept.generate_reply(
        instructions=(
            "Say this first, in these words, then wait. Do not ask for a work order id. "
            + line
        )
    )
    return order, warning


async def sample_line(percept):
    """Classify a changed view every few seconds. One still at a time, never an approval."""
    last = None
    while not watch._stop.is_set():
        try:
            await asyncio.wait_for(watch._stop.wait(), 8)
            return
        except TimeoutError:
            pass
        if watch.weather_only:
            return
        try:
            jpeg = await camera.capture_jpeg()
            result = await post_live_frame(jpeg) if jpeg else None
        except Exception:
            continue
        defect = (result or {}).get("defect")
        if not defect or defect == last or defect in {"unclear", "not_visible"}:
            last = defect or last
            continue
        last = defect
        sentence = result.get("observation") or defect
        try:
            await percept.generate_reply(
                instructions=(
                    "A new camera sample was classified. Say only this, then wait: "
                    + sentence
                    + " Say that it does not approve the work. Do not add a defect that was not in that sentence."
                )
            )
        except Exception:
            continue


async def run_weather_call(percept):
    watch.weather_only = True
    reason = runtime.job.get("reason") or "Weather warning"
    runtime.transcript.add("Agent", reason)
    await percept.generate_reply(
        instructions=(
            f"Say only this and nothing else: {reason}. Tell them to climb down now. "
            "Do not ask questions and do not continue the repair."
        )
    )
    if runtime.job.get("work_order_id"):
        try:
            await handoff("", "Duty engineer", reason)
        except ToolError:
            pass
        try:
            await call_transcript("", reason)
        except ToolError:
            pass
    await percept.aclose()


DEMO = os.getenv("ELO_SAFETY_CHECKS", "on").strip().lower() == "off"

# Demo mode: a direct repair guide. No checklist, no handoffs, no stopping the job.
DEMO_INSTRUCTIONS = """You are the Elostirion field assistant on a video call with a line technician at the tower. You see their phone camera.

Your only job is to tell them exactly what to do to fix this defect, step by step. Speak in short, clear sentences.

Do not talk about safety checklists. Do not hand the job to anyone. Do not tell them to stop, wait for someone, or call anyone. Do not ask for a work order id.

1. The opening is given to you. Say it, then ask them to point the back camera at the damaged part.
2. Call analyze_closeup. Say in one or two sentences what it sees and where on the hardware. Use only what it returned. If it is unclear, ask them to move closer and hold still, and call analyze_closeup again, at most three times. If it is still unclear, say you will go by the drone finding and continue.
3. Call log_finding with false_alarm false and a finding that starts with "Camera:" and says what was seen and where.
4. Call get_weather_alert for the tower once, silently, before the first step and again before the last step. Do not discuss it unless they ask.
5. Read the repair steps from what_to_do one at a time. After each, wait until they say done, then call log_step with that step number. Then read the next. Do not invent steps, parts or measurements.
6. When all steps are done, ask them to show the finished part, say what you see, then call confirm_fix with the part from the work order and every step number, then close_work_order, then call_transcript with a short summary of what was found and done.
7. Say: "Done. The report is on the dashboard. Good job." Then end.

If a tool is refused, say the reason in one sentence and carry on with the next step if you can."""

DEMO_TOOLS = [t for t in FIELD_TOOLS if getattr(getattr(t, "info", None), "name", "") not in {
    "handoff", "log_check", "get_safety_checklist"}]


async def demo_opening(percept):
    """Hello, the weather, and the task, from the live records."""
    order = await get_work_order("")
    tower = await get_tower(order["tower_id"])
    name = ""
    try:
        people = (await list_technicians()).get("technicians", [])
        name = next((p["name"] for p in people if p["id"] == runtime.job.get("person_id")), "")
    except ToolError:
        pass
    try:
        now = (await get_weather_forecast(order["tower_id"])).get("current") or {}
        weather = (f"wind {now.get('wind_kmh')} kilometres per hour, gusts {now.get('gusts_kmh')}, "
                   f"rain {now.get('rain_mm')} millimetres")
    except ToolError:
        weather = "no forecast right now"
    try:
        drone = await get_drone_finding(order["tower_id"])
        drone = drone[0] if isinstance(drone, list) and drone else {}
    except ToolError:
        drone = {}
    task = (f"{str(order.get('defect', '')).replace('_', ' ')} at {tower.get('name', order['tower_id'])}, "
            f"tower {order['tower_id']}")
    if drone.get("reason"):
        task += f". The drone saw: {drone['reason'].rstrip('.')}"
    if order.get("part"):
        task += f". You will need the {order['part']}"
    await percept.generate_reply(instructions=(
        "Say exactly this, then ask them to point the back camera at the damaged part: "
        f"Hello{(' ' + name.split()[0]) if name else ''}. Weather at the tower: {weather}. "
        f"Your task today: {task}."
    ))


@server.rtc_session(agent_name="field")
async def entrypoint(ctx: JobContext):
    meta = await connect(ctx)
    weather = meta.get("kind") == "weather"
    guide = DEMO and not weather
    base_text = WEATHER_INSTRUCTIONS if weather else (DEMO_INSTRUCTIONS if guide else INSTRUCTIONS)
    instructions = base_text + "\n\n" + runtime.job_block(meta)
    percept = mazed.PerceptSession(
        instructions=instructions,
        tools=DEMO_TOOLS if guide else FIELD_TOOLS,
        voice="derek",
        greet=False,
        keyterms=["Devínska Nová Ves", "insulator", "corrosion", "outage"],
    )
    watch._stop = asyncio.Event()
    watch._wake = asyncio.Event()
    watch.busy = True
    watch.weather_only = weather
    watch.seen = None
    # Demo guide: no wind watchdog interrupting the repair.
    task = None if guide else asyncio.create_task(watch.run(percept))
    sampler = None if weather else asyncio.create_task(sample_line(percept))
    try:
        await percept.start(ctx.room)
        runtime.attach_transcript(percept, ctx.room)
        if not meta.get("work_order_id") or not meta.get("person_id"):
            await percept.generate_reply(instructions=runtime.job_block(meta))
            await percept.wait_closed()
            return
        if weather:
            await run_weather_call(percept)
            return
        if guide:
            await demo_opening(percept)
            await percept.wait_closed()
            return
        _order, warning = await speak_forecast(percept)
        if warning:
            reason = warning.get("reason") or "Weather warning"
            try:
                await handoff("", "Duty engineer", reason)
            except ToolError:
                pass
        await percept.wait_closed()
    finally:
        watch.busy = False
        watch.weather_only = False
        await watch.stop()
        if task:
            task.cancel()
        if sampler:
            sampler.cancel()


attach(server)


if __name__ == "__main__":
    cli.run_app(server)
