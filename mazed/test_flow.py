"""Local API checks for assignment, close-up, forecast, calls, and the agents."""

import asyncio
import base64
import io
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(1, str(ROOT))

os.environ["XAI_API_KEY"] = ""
os.environ["ELO_ALLOW_PAID"] = ""

from backend import jobs, main  # noqa: E402
from backend.storage import Store  # noqa: E402
from vision.rank import half_hour, warning_from_slots  # noqa: E402

import camera  # noqa: E402
import runtime  # noqa: E402
import tools  # noqa: E402
from watchdog import (  # noqa: E402
    active_warning,
    dispatch_livekit,
    forecast_speech,
    outbound_once,
    patrol_once,
    watch,
)


def jpeg_bytes(fmt="JPEG"):
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), (180, 20, 20)).save(buffer, format=fmt)
    return buffer.getvalue()


class FlowTest(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "XAI_API_KEY": "",
                    "FIELD_API_KEY": "voice",
                    "OFFICE_API_KEY": "dashboard",
                    "OFFICE_USER": "office",
                    "DATABASE_URL": "",
                    "VERCEL": "",
                    "ELO_ALLOW_PAID": "",
                },
            )
        )
        self.enterContext(patch.object(jobs, "FOLDER", directory))
        self.db = Store(directory, url="", demo=True)
        self.enterContext(patch.object(main.app.state, "store", self.db))
        self.voice = TestClient(main.app, headers={"Authorization": "Bearer voice"})
        self.office = TestClient(main.app)
        self.office.auth = ("office", "dashboard")
        runtime.begin_call()
        camera.frame_source = None
        camera.room = None
        watch.busy = False
        watch.weather_only = False
        watch.seen = None
        watch.tower_id = None
        watch.work_order_id = None

    def finding_and_order(self):
        data = self.voice.get("/dashboard").json()
        orders = {row["id"]: row for row in data["orders"]}
        for row in data["findings"]:
            order_id = row["id"].replace("F-", "WO-", 1)
            if row.get("defect") not in (None, "none") and order_id in orders:
                return row, orders[order_id]
        self.fail("demo batch has no released finding")

    def release(self, order_id):
        self.assertEqual(self.office.post("/approve", json={"work_order_id": order_id}).status_code, 200)
        checks = self.voice.get(f"/safety_checklist/{order_id}").json()["checks"]
        for check in checks:
            response = self.voice.post(
                "/log_check",
                json={"work_order_id": order_id, "check_id": check["id"], "passed": True},
            )
            self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.voice.get(f"/work_order/{order_id}").json()["status"], "in_progress")

    def test_warning_window_is_fifteen_to_thirty_minutes(self):
        self.assertEqual(
            warning_from_slots([{"minutes": 0, "gusts_kmh": 80, "rain_mm": 1}]),
            None,
        )
        self.assertEqual(
            warning_from_slots([{"minutes": 45, "gusts_kmh": 80, "rain_mm": 1}]),
            None,
        )
        rain = warning_from_slots([{"minutes": 15, "gusts_kmh": 10, "rain_mm": 0.2}])
        self.assertEqual(rain["kind"], "rain")
        wind = warning_from_slots([{"minutes": 30, "gusts_kmh": 51, "rain_mm": 0}])
        self.assertEqual(wind["kind"], "wind")
        both = warning_from_slots([{"minutes": 15, "gusts_kmh": 60, "rain_mm": 1}])
        self.assertEqual(both["kind"], "wind_rain")
        self.assertIsNone(active_warning({"warning": {"kind": "wind", "minutes": 45}}))
        missing = active_warning({"warning": {"kind": "unavailable", "reason": "Forecast unavailable"}})
        self.assertEqual(missing["kind"], "unavailable")

    def test_half_hour_reports_unavailable_when_the_forecast_fails(self):
        with (
            patch("vision.rank.httpx.get", side_effect=httpx.ConnectError("down")),
            patch("vision.rank.time.sleep"),
        ):
            report = half_hour({"id": "T-9", "lat": 48.2, "lon": 17.1})
        self.assertEqual(report["source"], "unavailable")
        self.assertEqual(report["warning"]["kind"], "unavailable")
        self.assertIsNone(report["current"]["wind_kmh"])

    def test_forecast_speech_says_current_wind_and_thirty_minutes(self):
        line, warning = forecast_speech(
            {
                "current": {"wind_kmh": 12},
                "next_30_min": {"gusts_kmh": 18, "rain_mm": 0.4},
                "warning": {
                    "kind": "rain",
                    "minutes": 30,
                    "gusts_kmh": 18,
                    "rain_mm": 0.4,
                    "reason": "rain 0.4 mm expected in about 30 minutes",
                },
            }
        )
        self.assertIn("12", line)
        self.assertIn("30 minutes", line)
        self.assertIn("climb down", line)
        self.assertEqual(warning["kind"], "rain")

    def test_propose_assignment_does_not_approve(self):
        finding, order = self.finding_and_order()
        before = order["status"]
        self.assertEqual(self.voice.post("/approve", json={"work_order_id": order["id"]}).status_code, 403)
        body = {"finding_id": finding["id"], "person_id": "TECH-02"}
        first = self.voice.post("/propose_assignment", json=body)
        self.assertEqual(first.status_code, 200, first.text)
        proposal = first.json()
        self.assertEqual(proposal["status"], "proposed")
        self.assertEqual(proposal["work_order_id"], order["id"])
        self.assertEqual(proposal["person_name"], "Eva Nováková")
        again = self.voice.post("/propose_assignment", json=body)
        self.assertEqual(again.json(), proposal)
        moved = self.voice.post(
            "/propose_assignment", json={"finding_id": finding["id"], "person_id": "TECH-01"}
        )
        self.assertEqual(moved.status_code, 200, moved.text)
        listed = self.voice.get("/proposals").json()["proposals"]
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["person_id"], "TECH-01")
        current = self.voice.get(f"/work_order/{order['id']}").json()
        self.assertEqual(current["status"], before)
        self.assertEqual(current["proposal"]["person_id"], "TECH-01")
        self.assertEqual(self.voice.post("/propose_assignment", json={"finding_id": "F-missing", "person_id": "TECH-01"}).status_code, 404)
        self.assertEqual(
            self.voice.post(
                "/propose_assignment", json={"finding_id": finding["id"], "person_id": "NOBODY"}
            ).status_code,
            409,
        )
        names = {row["id"] for row in self.voice.get("/technicians").json()["technicians"]}
        self.assertEqual(names, {"TECH-01", "TECH-02"})

    def test_forecast_does_not_latch_a_stop_and_calls_need_progress(self):
        _finding, order = self.finding_and_order()
        warned = {
            "tower_id": order["tower_id"],
            "source": "open-meteo",
            "current": {"wind_kmh": 12.0, "gusts_kmh": 20.0, "rain_mm": 0.0},
            "next_30_min": {"gusts_kmh": 61.0, "rain_mm": 0.4},
            "warning": {
                "kind": "wind_rain",
                "minutes": 30,
                "gusts_kmh": 61.0,
                "rain_mm": 0.4,
                "reason": "gusts 61 km/h and rain 0.4 mm expected in about 30 minutes",
            },
        }
        with patch("backend.field.half_hour", return_value=warned):
            report = self.voice.get(f"/weather_forecast/{order['tower_id']}")
        self.assertEqual(report.status_code, 200, report.text)
        self.assertEqual(report.json()["warning"]["kind"], "wind_rain")
        self.assertFalse(self.voice.get(f"/work_order/{order['id']}").json()["weather_stop"])
        refused = self.voice.post(
            "/calls",
            json={"kind": "weather", "work_order_id": order["id"], "reason": "too early"},
        )
        self.assertEqual(refused.status_code, 409, refused.text)
        self.release(order["id"])
        accepted = self.voice.post(
            "/calls",
            json={"kind": "weather", "work_order_id": order["id"], "reason": warned["warning"]["reason"]},
        )
        self.assertEqual(accepted.status_code, 200, accepted.text)
        self.assertEqual(accepted.json()["calls"][0]["status"], "requested")
        self.assertEqual(accepted.json()["calls"][0]["person_id"], order["technician_id"])
        again = self.voice.post("/calls", json={"kind": "weather", "reason": "again"})
        self.assertEqual(again.status_code, 200, again.text)
        self.assertEqual(len(self.db.read()["calls"]), 1)
        unknown = self.voice.post(
            "/calls",
            json={"kind": "weather", "work_order_id": order["id"], "person_id": "NOBODY"},
        )
        self.assertEqual(unknown.status_code, 409, unknown.text)

    def test_closeup_uses_a_jpeg_and_does_not_store_it(self):
        _finding, order = self.finding_and_order()
        raw = jpeg_bytes()
        encoded = base64.b64encode(raw).decode()
        bad = self.voice.post(
            "/closeup",
            json={"work_order_id": order["id"], "image_base64": base64.b64encode(b"not-a-jpeg").decode()},
        )
        self.assertEqual(bad.status_code, 422, bad.text)
        saved = self.voice.post(
            "/closeup", json={"work_order_id": order["id"], "image_base64": encoded}
        )
        self.assertEqual(saved.status_code, 200, saved.text)
        body = saved.json()
        self.assertFalse(body["safe_to_proceed"])
        self.assertIn("Frame received", body["localization"])
        self.assertGreaterEqual(len(body["what_to_do"]), 1)
        self.assertEqual(body["drone"]["defect"], order["defect"])
        self.assertNotIn(encoded[:40], json.dumps(self.db.read()))
        classified = {
            "source": "grok",
            "defect": order["defect"],
            "severity": order["severity"],
            "confidence": 0.91,
            "reason": "Crack at the pin",
            "needs_review": False,
        }
        with (
            patch("backend.access.paid_enabled", return_value=True),
            patch("vision.inspect.inspect_photo", return_value=classified),
        ):
            match = self.voice.post(
                "/closeup", json={"work_order_id": order["id"], "image_base64": encoded}
            )
        self.assertEqual(match.status_code, 200, match.text)
        self.assertTrue(match.json()["safe_to_proceed"])
        self.assertIn(order["defect"], match.json()["comparison"])
        classified["defect"] = "corrosion" if order["defect"] != "corrosion" else "birds_nest"
        with (
            patch("backend.access.paid_enabled", return_value=True),
            patch("vision.inspect.inspect_photo", return_value=classified),
        ):
            differ = self.voice.post(
                "/closeup", json={"work_order_id": order["id"], "image_base64": encoded}
            )
        self.assertFalse(differ.json()["safe_to_proceed"])

    def test_tools_post_closeup_transcript_and_proposal(self):
        finding, order = self.finding_and_order()

        async def scenario():
            transport = httpx.ASGITransport(app=main.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as http:
                tools.client = http
                runtime.begin_call(
                    json.dumps({"work_order_id": order["id"], "person_id": order["technician_id"]})
                )
                camera.frame_source = lambda: jpeg_bytes()
                closeup = await tools.analyze_closeup("other-order")
                self.assertEqual(closeup["work_order_id"], order["id"])
                self.assertIs(runtime.transcript.closeup, closeup)
                runtime.transcript.absorb('{"role":"Technician","text":"The disc is cracked."}')
                runtime.transcript.add("Agent", "Comparing that with the drone finding.")
                filed = await tools.call_transcript(order["id"], "model summary that must not be filed")
                text = filed["summary"] if isinstance(filed.get("summary"), str) else ""
                stored = self.db.read()["logs"][order["id"]]["transcripts"]
                blob = json.dumps(stored)
                self.assertIn("The disc is cracked.", blob)
                self.assertNotIn("model summary that must not be filed", blob)
                self.assertIn("safe_to_proceed", blob)
                self.assertTrue(runtime.transcript.filed)
                proposal = await tools.propose_assignment(finding["id"], "TECH-02")
                self.assertEqual(proposal["status"], "proposed")
                listed = await tools.list_proposals()
                self.assertEqual(listed["proposals"][0]["finding_id"], finding["id"])
                return text

        asyncio.run(scenario())
        self.assertEqual(self.voice.get(f"/work_order/{order['id']}").json()["status"], "pending")

    def test_dispatcher_brief_comes_from_the_order(self):
        _finding, order = self.finding_and_order()
        tower = self.voice.get(f"/tower/{order['tower_id']}").json()
        windows = self.voice.get(f"/outage_windows/{order['id']}").json()
        brief = runtime.dispatch_brief(order, tower, windows)
        self.assertIn(tower["name"], brief)
        self.assertIn(tower["section"], brief)
        self.assertIn(str(tower["lat"]), brief)
        self.assertIn(str(tower["lon"]), brief)
        self.assertIn(order["defect"], brief)
        self.assertIn(str(order["severity"]), brief)
        self.assertIn(str(order["part"]), brief)
        self.assertIn(order["fix_by"], brief)
        self.assertIn("Outage", brief)

    def test_watchdog_interrupts_in_a_call_and_pages_outside_one(self):
        _finding, order = self.finding_and_order()
        self.release(order["id"])
        warning = {
            "kind": "wind",
            "minutes": 15,
            "gusts_kmh": 70,
            "rain_mm": 0,
            "reason": "gusts 70 km/h expected in about 15 minutes",
        }
        forecast = {
            "tower_id": order["tower_id"],
            "source": "open-meteo",
            "current": {"wind_kmh": 22, "gusts_kmh": 30, "rain_mm": 0},
            "next_30_min": {"gusts_kmh": 70, "rain_mm": 0},
            "warning": warning,
        }

        class Fake:
            def __init__(self):
                self.events = []

            async def interrupt(self):
                self.events.append("interrupt")

            async def generate_reply(self, instructions=None):
                self.events.append(instructions or "")

            async def aclose(self):
                self.events.append("close")

        async def fetch(method, path, body=None):
            response = self.voice.get(path) if method == "GET" else self.voice.post(path, json=body)
            response.raise_for_status()
            return response.json()

        async def scenario():
            with patch("backend.field.half_hour", return_value=forecast):
                watch.busy = False
                async def no_dispatch(_call):
                    return None

                with patch("watchdog.dispatch_livekit", no_dispatch):
                    made = await outbound_once(fetch)
                self.assertEqual(len(made), 1)
                self.assertEqual(made[0]["kind"], "weather")
                self.assertEqual(made[0]["work_order_id"], order["id"])
                percept = Fake()
                watch.busy = True
                watch.weather_only = False
                watch.tower_id = order["tower_id"]
                watch.work_order_id = order["id"]
                watch.seen = None
                first = await patrol_once(percept, fetch)
                second = await patrol_once(percept, fetch)
                self.assertIsNotNone(first)
                self.assertIsNone(second)
                self.assertEqual(percept.events[0], "interrupt")
                self.assertIn("climb down", percept.events[1])
                self.assertEqual(self.voice.get(f"/work_order/{order['id']}").json()["status"], "handoff")

        asyncio.run(scenario())

    def test_weather_call_warns_hands_off_and_hangs_up(self):
        _finding, order = self.finding_and_order()

        class Fake:
            def __init__(self):
                self.spoken = ""
                self.closed = False

            async def generate_reply(self, instructions=None):
                self.spoken = instructions or ""

            async def interrupt(self):
                return None

            async def aclose(self):
                self.closed = True

        async def scenario():
            transport = httpx.ASGITransport(app=main.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as http:
                tools.client = http
                runtime.begin_call(
                    json.dumps(
                        {
                            "work_order_id": order["id"],
                            "person_id": order["technician_id"],
                            "kind": "weather",
                            "reason": "gusts 70 km/h expected in about 15 minutes",
                        }
                    )
                )
                from field_agent import run_weather_call

                percept = Fake()
                await run_weather_call(percept)
                self.assertIn("climb down", percept.spoken)
                self.assertNotIn("checklist", percept.spoken.lower())
                self.assertTrue(percept.closed)
                self.assertTrue(runtime.transcript.filed)

        asyncio.run(scenario())
        self.assertEqual(self.voice.get(f"/work_order/{order['id']}").json()["status"], "handoff")
        blob = json.dumps(self.db.read()["logs"][order["id"]]["transcripts"])
        self.assertIn("gusts 70 km/h", blob)

    def test_missing_livekit_keys_do_not_page(self):
        async def check():
            with patch.dict(
                os.environ,
                {"LIVEKIT_URL": "", "LIVEKIT_API_KEY": "", "LIVEKIT_API_SECRET": ""},
            ):
                return await dispatch_livekit(
                    {"work_order_id": "WO-1", "person_id": "TECH-01", "reason": "rain"}
                )

        self.assertIsNone(asyncio.run(check()))

    def test_metadata_transcript_and_launcher(self):
        parsed = runtime.parse_metadata(
            '{"work_order_id":"A","person_id":"P"}',
            "not-json",
            {"work_order_id": "B", "kind": "weather"},
        )
        self.assertEqual(parsed["work_order_id"], "B")
        self.assertEqual(parsed["person_id"], "P")
        self.assertEqual(parsed["kind"], "weather")
        runtime.begin_call(parsed)
        runtime.transcript.absorb("Room line")
        runtime.transcript.note_closeup({"safe_to_proceed": False})
        text = runtime.transcript.render("ignore this summary")
        self.assertIn("Room line", text)
        self.assertNotIn("ignore this summary", text)
        self.assertIn("safe_to_proceed", text)
        prompts = [
            "mazed/system_prompt.md",
            "mazed/camera_prompt.md",
            "mazed/field_agent.py",
            "mazed/dispatch_agent.py",
            "mazed/manager_agent.py",
            "mazed/office_agent.py",
            "mazed/tools.py",
            "mazed/actions.md",
            "mazed/knowledge_base/procedure-P-01.md",
        ]
        for name in prompts:
            text = (ROOT / name).read_text()
            self.assertNotIn("WO-001", text, name)
            self.assertNotIn("T-001", text, name)
        completed = subprocess.run(
            [sys.executable, str(ROOT / "mazed" / "run_all.py"), "--dry-run"],
            check=True,
            capture_output=True,
            text=True,
        )
        for script in ("field_agent.py", "dispatch_agent.py", "manager_agent.py"):
            self.assertIn(script, completed.stdout)
            self.assertIn(" dev", completed.stdout)

    def test_workers_register_their_names(self):
        import dispatch_agent
        import field_agent
        import manager_agent
        import office_agent

        self.assertEqual(field_agent.server._agent_name, "field")
        self.assertEqual(dispatch_agent.server._agent_name, "dispatcher")
        self.assertEqual(manager_agent.server._agent_name, "manager")
        self.assertIs(office_agent.server, manager_agent.server)
        self.assertIn("propose_assignment", manager_agent.INSTRUCTIONS)
        self.assertIn("dashboard", manager_agent.INSTRUCTIONS)
        self.assertIn("Can you take this job?", dispatch_agent.INSTRUCTIONS)
        frame_jpeg = camera.jpeg_from_frame(
            __import__("livekit.rtc", fromlist=["VideoFrame"]).VideoFrame(
                2,
                2,
                __import__("livekit.rtc", fromlist=["VideoBufferType"]).VideoBufferType.RGB24,
                bytes([255, 0, 0] * 4),
            )
        )
        self.assertTrue(frame_jpeg.startswith(b"\xff\xd8"))


if __name__ == "__main__":
    unittest.main()
