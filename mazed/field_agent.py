"""Field agent: Percept-1 hears the technician and sees their phone camera.

Run from the repo root:  .venv/bin/python mazed/field_agent.py dev
Setup and test steps:    mazed/percept.md
"""

import asyncio
from pathlib import Path

from dotenv import load_dotenv
from livekit.agents import AgentServer, JobContext, cli
from livekit.plugins import mazed

from tools import FIELD_TOOLS
from watchdog import watch

HERE = Path(__file__).parent
load_dotenv(HERE.parent / ".env")

base = (HERE / "system_prompt.md").read_text()
base = base.split("\n", 3)[3] if base.startswith("# ") else base  # drop the paste-me header
INSTRUCTIONS = base + "\n\n" + (HERE / "camera_prompt.md").read_text()

server = AgentServer()


@server.rtc_session()
async def entrypoint(ctx: JobContext):
    await ctx.connect()
    percept = mazed.PerceptSession(
        instructions=INSTRUCTIONS,
        tools=FIELD_TOOLS,
        voice="derek",
        keyterms=["WO-001", "T-001", "Devínska Nová Ves", "insulator", "P-01"],
    )
    task = asyncio.create_task(watch.run(percept))
    try:
        await percept.start(ctx.room)
        await percept.wait_closed()
    finally:
        await watch.stop()
        task.cancel()


if __name__ == "__main__":
    cli.run_app(server)
