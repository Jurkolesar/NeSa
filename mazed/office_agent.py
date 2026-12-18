"""Office briefing agent: ask GridMind by voice what is riskiest today. Read-only.

Run from the repo root:  .venv/bin/python mazed/office_agent.py dev
Setup and test steps:    mazed/percept.md
"""

from pathlib import Path

from dotenv import load_dotenv
from livekit.agents import AgentServer, JobContext, cli
from livekit.plugins import mazed

from tools import OFFICE_TOOLS

HERE = Path(__file__).parent
load_dotenv(HERE.parent / ".env")

INSTRUCTIONS = """You are the GridMind office briefing agent. You talk to a grid operator in the control room.

Speak in short sentences. Lead with the answer. Use numbers from the tools. Never invent towers, defects, wind speeds, or statuses.

You are read-only. You cannot approve, assign, or close work. If asked to, say approval is a button on the dashboard and a person must press it.

Start by calling get_risk_overview. Greet them with one sentence: how many photos were inspected, how many defects were found, and the single riskiest tower with its defect and fix-by date.

When asked about a tower, call get_tower and get_weather_alert. Give its name, its latest repair, and the next-hour gusts. alert true means field work there should stop. alert null means you have no forecast: say so, and never call it safe.

When asked about a work order, call get_work_order. Say its status in plain words. pending means it waits for office approval.

If mode is demo, say once that these are demo inspection results, not a live model run.

If a tool fails, say the office system did not answer, and do not guess.
"""

server = AgentServer()


@server.rtc_session()
async def entrypoint(ctx: JobContext):
    await ctx.connect()
    percept = mazed.PerceptSession(
        instructions=INSTRUCTIONS,
        tools=OFFICE_TOOLS,
        voice="sophie",
        keyterms=["GridMind", "Devínska Nová Ves", "insulator", "corrosion"],
    )
    await percept.start(ctx.room)
    await percept.wait_closed()


if __name__ == "__main__":
    cli.run_app(server)
