"""Start the field, dispatcher, and manager workers together.

Each LiveKit worker allows one rtc_session, so these are three processes.
Dev mode picks a free HTTP port, so they can listen at the same time.
"""

import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SCRIPTS = ("field_agent.py", "dispatch_agent.py", "manager_agent.py")


def commands(python=None):
    python = python or sys.executable
    return [[python, str(HERE / name), "dev"] for name in SCRIPTS]


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--dry-run" in argv:
        for cmd in commands():
            print(" ".join(cmd))
        return 0
    processes = [subprocess.Popen(cmd, cwd=ROOT) for cmd in commands()]
    exit_code = 0
    try:
        while True:
            for process in processes:
                code = process.poll()
                if code is not None:
                    exit_code = code
                    return exit_code
            time.sleep(0.5)
    finally:
        for process in processes:
            if process.poll() is None:
                process.terminate()
        for process in processes:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()


if __name__ == "__main__":
    raise SystemExit(main())
