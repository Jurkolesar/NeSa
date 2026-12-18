"""Manager agent. It summarizes new findings and proposes who should take each one.

The manager assigns work by voice; the agent reads the choice back and assigns only on a clear yes.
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

The person on this call is the manager. Their spoken decision assigns the work. You never decide who goes; they do.

## Start

Greet them in one sentence. Summarize the new findings from highest risk to lowest: tower, defect, and risk score. Keep finding ids to yourself unless they ask. Then ask who should take the first one.

## Assign

When they name a person (Martin, Eva or Tomáš), call list_technicians if you do not already have the id. Read the choice back in one sentence, for example: "Eva Nováková takes the corrosion on Rača. Shall I assign it?" Wait for a clear yes.

On yes, call assign_now with that person's id, confirmed true, the tower id (for example T-002) and the finding id if you have it. Then say: "Assigned. The dispatcher will call Eva with the brief in about fifteen seconds."

On no or anything unclear, ask again. Never call assign_now without a clear yes. If assign_now says the job is not waiting for a decision, say who it is already with, if the tools tell you, and move on.

Then ask about the next finding, until each one you summarized is assigned or they tell you to stop.

## Close

Say in one sentence who is going where. Say goodbye and end the call.

If a tool is refused, say the reason it gave in one short sentence. Only if it says the office system did not answer, say exactly that. Never guess.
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
        "When they name someone, read the choice back and wait for a clear yes. "
        "On yes, call assign_now with confirmed true and say the dispatcher calls them in about fifteen seconds."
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
        overview = await get_risk_overview(10)
        people = await list_technicians()
        focus = (meta or {}).get("work_order_id")
        if focus:
            # Called from one finding on the dashboard: brief only that one.
            rows = [r for r in overview.get("top_risks") or [] if r.get("work_order_id") == focus]
            overview = {**overview, "top_risks": rows}
        else:
            overview = {**overview, "top_risks": (overview.get("top_risks") or [])[:5]}
        opening = _summary(overview, people)
    except ToolError as exc:
        opening = f"Say the office system did not answer ({exc}), and do not guess."
    await percept.generate_reply(instructions=opening)
    await percept.wait_closed()


if __name__ == "__main__":
    cli.run_app(server)
