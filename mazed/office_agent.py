"""Office entry. The briefing agent is now the manager agent.

Run from the repo root:  .venv/bin/python mazed/office_agent.py dev
Or start all three:      .venv/bin/python mazed/run_all.py
"""

from livekit.agents import cli

from manager_agent import server

if __name__ == "__main__":
    cli.run_app(server)
