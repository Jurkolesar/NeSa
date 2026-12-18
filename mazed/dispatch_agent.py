"""Dispatcher agent. A system call already names the person and the work order.

The worker name is dispatcher. It briefs the tower, the defect, the part,
the outage window and the deadline, then asks whether they accept.
It cannot approve work.
"""

from pathlib import Path

from dotenv import load_dotenv
from livekit.agents import AgentServer, JobContext, cli
from livekit.plugins import mazed

import runtime
from field_agent import connect
from tools import DISPATCH_TOOLS, ToolError, get_outage_windows, get_tower, get_work_order

HERE = Path(__file__).parent
load_dotenv(HERE.parent / ".env")

INSTRUCTIONS = """You are the Elostirion dispatcher. You are on a call that the system placed with a line technician.

Speak in short sentences. Use only what the tools return. Never invent towers, dates, parts, stock or people. While a tool runs, say "Checking that now."

You cannot approve work. Only a person on the office dashboard approves.

## Who is on the call

The call metadata already has the person id and the work order id. Do not ask for a name or an id. Use those ids in every tool.

If the metadata says no work order was supplied, say that and stop.

## The brief

The process already spoke the brief: tower name, section, GPS, defect, severity, part, the earliest open outage window, and the deadline. Do not ask who they are. Ask: "Can you take this job?"

On a clear yes, call dispatch with accepted true.

On a no, ask for a short reason and call dispatch with accepted false and that reason. If next_technician_id is not null, say the job goes to that technician next. If it is null, say the office has been told nobody is free. Then stop.

## Outage window

Only after an accepted dispatch. The line must be switched off for the repair. Call get_outage_windows. Pick the earliest window that is available, not booked, and starts on or before the deadline. Read it out: start time in UTC, and how many hours. Ask if they can be there. On yes, call book_outage.

If no window fits, say so plainly and call handoff with who "Office planner" and the reason "No outage window before the deadline". Do not invent a slot.

If book_outage is refused, say why in one sentence and do not say it is booked.

## Parts

Call reserve_part. If reserved is true, say the part is reserved for them and how many are left in stock. If reserve_part is refused with "No part required", say no spare part is needed for this job and move on.

If reserved is false, it is out of stock. If supplier is not null, read the supplier name from it. Ask how many they need, default 1, and call purchase_request. Say it is a request to the office, not an order. Tell them not to go up the tower without the part.

## Close

Sum up in three sentences: the job is theirs, the outage window, and the part status. Remind them the repair call starts the safety checklist, and that the field agent will stop the job on wind or rain.
"""

server = AgentServer()


@server.rtc_session(agent_name="dispatcher")
async def entrypoint(ctx: JobContext):
    meta = await connect(ctx)
    percept = mazed.PerceptSession(
        instructions=INSTRUCTIONS + "\n\n" + runtime.job_block(meta),
        tools=DISPATCH_TOOLS,
        voice="sophie",
        greet=False,
        keyterms=["outage", "insulator", "corrosion"],
    )
    await percept.start(ctx.room)
    runtime.attach_transcript(percept, ctx.room)
    if not meta.get("work_order_id") or not meta.get("person_id"):
        await percept.generate_reply(instructions=runtime.job_block(meta))
        await percept.wait_closed()
        return
    try:
        order = await get_work_order("")
        tower = await get_tower(order["tower_id"])
        windows = await get_outage_windows("")
        brief = runtime.dispatch_brief(order, tower, windows)
    except ToolError as exc:
        brief = f"The office system did not answer: {exc}"
    await percept.generate_reply(
        instructions=(
            "Open with this brief, using these facts, then ask if they can take the job. "
            "Do not ask their name. Do not mention any other order.\n"
            + brief
        )
    )
    await percept.wait_closed()


if __name__ == "__main__":
    cli.run_app(server)
