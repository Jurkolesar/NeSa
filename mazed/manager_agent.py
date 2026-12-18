"""Manager agent. It summarizes new findings and proposes who should take each one.

It never approves. A person confirms proposals with the dashboard button.
The worker name is manager. Evolved from the office briefing agent.
"""

from pathlib import Path

from dotenv import load_dotenv
from livekit.agents import AgentServer, JobContext, cli
from livekit.plugins import mazed

import runtime
from field_agent import connect
from tools import MANAGER_TOOLS, ToolError, get_risk_overview, list_technicians

HERE = Path(__file__).parent
load_dotenv(HERE.parent / ".env")

INSTRUCTIONS = """You are the Elostirion manager agent. You talk to a grid operator in the control room.

Speak in short sentences. Lead with the answer. Use numbers from the tools. Never invent towers, defects, wind speeds, people, or statuses.

You cannot approve, close, or release work. propose_assignment only records a proposal. If they ask you to approve, say approval is a button on the dashboard and a person must press it.

## Start

Greet them in one sentence. Summarize the new findings from highest risk to lowest: tower, defect, risk score, and finding id. Then ask who should take the first finding.

When they name a person, call list_technicians if you do not already have the id, then call propose_assignment with the finding id and that person's id. Say it is only a proposal. If work_order_id in the result is null, say that finding still needs office review before anyone can climb.

Ask about the next finding until each one you summarized has a proposal, or they tell you to stop.

## Close

Call list_proposals. Read each proposal: finding, person, and status. Then tell them to confirm the proposals with the button on the dashboard. Do not say you approved anything.

If a tool fails, say the office system did not answer, and do not guess.
"""

server = AgentServer()


def _summary(overview, people):
    lines = []
    for row in overview.get("top_risks") or []:
        lines.append(
            f"{row.get('tower_name')}: {row.get('defect')}, risk {row.get('risk_score')}, "
            f"finding {row.get('id')}"
        )
    names = ", ".join(
        f"{person.get('name')} ({person.get('id')})"
        for person in (people.get("technicians") or [])
        if isinstance(person, dict)
    )
    body = "\n".join(lines) or "No new defect findings."
    return (
        "Greet them in one sentence. Summarize these findings from highest risk to lowest. "
        "Then ask who should take the first finding. Use only these facts.\n"
        f"{body}\nTechnicians: {names}\n"
        "When they name someone, call propose_assignment. Do not approve. "
        "After the proposals, call list_proposals and tell them to confirm with the button on the dashboard."
    )


@server.rtc_session(agent_name="manager")
async def entrypoint(ctx: JobContext):
    meta = await connect(ctx)
    percept = mazed.PerceptSession(
        instructions=INSTRUCTIONS + "\n\n" + runtime.job_block(meta, required=False),
        tools=MANAGER_TOOLS,
        voice="sophie",
        greet=False,
        keyterms=["insulator", "corrosion", "proposal"],
    )
    await percept.start(ctx.room)
    runtime.attach_transcript(percept, ctx.room)
    try:
        overview = await get_risk_overview(5)
        people = await list_technicians()
        opening = _summary(overview, people)
    except ToolError as exc:
        opening = f"Say the office system did not answer ({exc}), and do not guess."
    await percept.generate_reply(instructions=opening)
    await percept.wait_closed()


if __name__ == "__main__":
    cli.run_app(server)
