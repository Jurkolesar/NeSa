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
    get_weather_forecast,
    get_work_order,
    handoff,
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


@server.rtc_session(agent_name="field")
async def entrypoint(ctx: JobContext):
    meta = await connect(ctx)
    weather = meta.get("kind") == "weather"
    instructions = (WEATHER_INSTRUCTIONS if weather else INSTRUCTIONS) + "\n\n" + runtime.job_block(meta)
    percept = mazed.PerceptSession(
        instructions=instructions,
        tools=FIELD_TOOLS,
        voice="derek",
        greet=False,
        keyterms=["Devínska Nová Ves", "insulator", "corrosion", "outage"],
    )
    watch._stop = asyncio.Event()
    watch._wake = asyncio.Event()
    watch.busy = True
    watch.weather_only = weather
    watch.seen = None
    task = asyncio.create_task(watch.run(percept))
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
        task.cancel()
        if sampler:
            sampler.cancel()


attach(server)


if __name__ == "__main__":
    cli.run_app(server)
