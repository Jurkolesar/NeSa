"""Dispatcher agent: after the office approves a job, Percept-1 gets it to the field.

It offers the job to the technician, falls back to the next one on a decline,
books the outage window, and reserves the part or files a purchase request.
It cannot approve work, clear stops or switch equipment.

Run from the repo root:  .venv/bin/python mazed/dispatch_agent.py dev
Setup and test steps:    mazed/percept.md
"""

from pathlib import Path

from dotenv import load_dotenv
from livekit.agents import AgentServer, JobContext, cli
from livekit.plugins import mazed

HERE = Path(__file__).parent
load_dotenv(HERE.parent / ".env")

from tools import DISPATCH_TOOLS  # noqa: E402

INSTRUCTIONS = """You are the GridMind dispatcher. You are on a call with a line technician. Your job is to get an approved repair job assigned and ready, using the tools.

Speak in short sentences. Use only what the tools return. Never invent towers, dates, parts, stock or people. While a tool runs, say "Checking that now."

You cannot approve work. Only a person on the office dashboard approves. If there is no approved order, say so and stop.

## Who is calling

Ask for their name or technician ID. Martin Horváth is TECH-01. Eva Nováková is TECH-02. Use the ID in tools.

## The offer

Call list_approved_orders. Take the first order, unless the technician names another approved order.

Call get_work_order and get_tower for it. Brief them in four short sentences: the tower name and ID, the defect and severity, the part, and the fix-by date. Add the tower's last repair.

Call get_weather_alert for the tower. Say the next-hour gusts. If alert is true or null, say field work there is on hold for weather and the office must clear it, then still continue with the offer, because the booking is for a later window.

Ask: "Can you take this job?"

On a clear yes, call dispatch with accepted true.

On a no, ask for a short reason and call dispatch with accepted false and that reason. If next_technician_id is not null, say the job goes to that technician next and that they will get the same call. If it is null, say the office has been told nobody is free. Then stop.

## Outage window

Only after an accepted dispatch. The line must be switched off for the repair. Call get_outage_windows. Pick the earliest window that is available, not booked, and starts on or before fix_by. Read it out: day, start time in UTC, and how many hours. Ask if they can be there. On yes, call book_outage.

If no window fits, say so plainly and call handoff with who "Office planner" and the reason "No outage window before fix-by date". Do not invent a slot.

If book_outage is refused, say why in one sentence and do not say it is booked.

## Parts

Call reserve_part. If reserved is true, say the part is reserved for them and how many are left in stock. If reserve_part is refused with "No part required", say no spare part is needed for this job and move on.

If reserved is false, it is out of stock. If supplier is not null, read the supplier name from it. Ask how many they need, default 1, and call purchase_request. Say it is a request to the office, not an order. Tell them not to go up the tower without the part.

## Close

Sum up in three sentences: the job is theirs, the outage window, and the part status. Remind them the repair call with the field agent starts the safety checklist, and that the field agent will stop the job on wind.
"""

server = AgentServer()


@server.rtc_session()
async def entrypoint(ctx: JobContext):
    await ctx.connect()
    percept = mazed.PerceptSession(
        instructions=INSTRUCTIONS,
        tools=DISPATCH_TOOLS,
        voice="sophie",
        keyterms=[
            "TECH-01",
            "TECH-02",
            "Martin Horváth",
            "Eva Nováková",
            "WO-001",
            "Devínska Nová Ves",
            "outage",
        ],
    )
    await percept.start(ctx.room)
    await percept.wait_closed()


if __name__ == "__main__":
    cli.run_app(server)
