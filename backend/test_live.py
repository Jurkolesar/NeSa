"""Operational HTTP contract, using a fresh workspace and no external services."""

import base64
import os
import unittest
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

from backend.main import app
from backend.storage import Store


def image(color):
    data = BytesIO()
    Image.new("RGB", (64, 48), color).save(data, format="JPEG")
    # A filename resembling a demo asset must not determine the location.
    return {"name": "T-001_frame.jpg", "data": base64.b64encode(data.getvalue()).decode()}


class LiveWorkspaceTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(
            patch.dict(
                os.environ,
                OFFICE_API_KEY="desk",
                FIELD_API_KEY="crew",
                VERCEL="",
                DATABASE_URL="",
                ELO_ALLOW_PAID="",
                ELO_WORKSPACE="operational",
                XAI_API_KEY="",
                LIVEKIT_URL="",
                LIVEKIT_API_KEY="",
                LIVEKIT_API_SECRET="",
                LIVEKIT_PUBLIC_URL="",
            )
        )
        self.enterContext(patch.object(app.state, "store", Store(self.folder, url="")))
        self.enterContext(
            patch(
                "vision.rank._forecast",
                return_value={
                    "source": "open-meteo",
                    "wind": 10,
                    "gusts": 17,
                    "next_hour_gusts": 18,
                    "humidity": 45,
                    "temperature": 16,
                    "ice_risk": False,
                },
            )
        )
        self.enterContext(patch("socket.create_connection", side_effect=AssertionError("network")))
        auth = base64.b64encode(b"office:desk").decode()
        self.office = self.enterContext(TestClient(app, headers={"Authorization": f"Basic {auth}"}))
        self.field = self.enterContext(TestClient(app, headers={"Authorization": "Bearer crew"}))
        self.tower = {
            "id": "Ridge_A",
            "name": "North Ridge",
            "lat": 48.2,
            "lon": 17.1,
            "section": "Ridge",
            "age": None,
        }
        self.tech = {"id": "Crew_7", "name": "Alex Ridge"}
        self.window = {
            "id": "Slot_A",
            "section": "Ridge",
            "hours": 2,
            "start": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        }

    def post(self, client, path, body, status=200):
        response = client.post(path, json=body)
        self.assertEqual(response.status_code, status, f"{path}: {response.text}")
        return response.json()

    def dashboard(self):
        return self.office.get("/dashboard").raise_for_status().json()

    def test_live_and_legacy_records_never_share_assets_events_or_approvals(self):
        legacy = Store(self.folder, url="", demo=True)
        with legacy.edit() as state:
            state["orders"]["WO-001"]["status"] = "approved"
            state.emit("approve", "Approved during rehearsal", "WO-001")
        original = legacy.get("photo:F-001")
        self.assertTrue(original)
        self.assertFalse(self.dashboard()["orders"])
        self.assertIsNone(app.state.store.get("photo:F-001"))
        self.assertFalse(app.state.store.after(0))
        self.post(self.office, "/resources/towers", self.tower)
        self.assertEqual(self.office.get("/grid").status_code, 404)
        self.assertEqual(self.field.get("/weather_alert/Ridge_A?debug=true").status_code, 403)
        self.assertEqual(
            self.office.get("/tower/Ridge_A", headers={"X-Demo-Call": "1"}).status_code, 403
        )
        self.assertEqual(legacy.get("photo:F-001"), original)
        self.assertEqual(legacy.read()["orders"]["WO-001"]["status"], "approved")
        self.assertEqual([e["type"] for e in legacy.after(0)], ["approve"])
        self.assertEqual([e["type"] for e in app.state.store.after(0)], ["resource"])

    def test_empty_even_with_legacy_records(self):
        (self.folder / "batch.json").write_text('{"findings":[{"id":"legacy"}]}')
        (self.folder / "session.json").write_text('{"orders":{"WO-001":{"status":"closed"}}}')
        self.assertEqual(TestClient(app).get("/dashboard").status_code, 401)
        state = self.dashboard()
        self.assertEqual(state["mode"], "inspection")
        for key in ("orders", "findings", "towers", "technicians", "outages", "events", "reports"):
            self.assertEqual(state[key], [], key)
        self.assertEqual(state["stock"], {})
        self.assertEqual(
            self.field.get("/dashboard").json(), {"orders": [], "findings": [], "towers": []}
        )
        self.assertEqual(self.field.get("/tower/T-001").status_code, 404)
        self.assertEqual(self.field.get("/work_order/WO-001").status_code, 404)
        self.assertEqual(self.office.get("/photo/F-001").status_code, 404)
        for body in (
            {},
            {"sample": True},
            {"images": [image("red")]},
            {"tower_id": "T-001", "images": [image("red")]},
        ):
            self.assertIn(
                self.office.post("/pipeline", json=body).status_code, (400, 404, 409, 422)
            )
        self.assertFalse(self.dashboard()["findings"])

    def test_field_tools_use_only_the_registered_roster_and_locations(self):
        self.assertEqual(self.field.get("/technicians").json(), {"technicians": []})
        self.assertEqual(self.field.get("/weather_forecast/T-001").status_code, 404)
        # A real customer can use the same identifier as a rehearsal tower.
        registered = self.post(self.office, "/resources/towers", {**self.tower, "id": "T-001"})
        with patch("backend.field.half_hour", return_value={"source": "unavailable"}) as forecast:
            self.field.get("/weather_forecast/T-001").raise_for_status()
            forecast.assert_called_once_with(registered)
        self.post(self.office, "/resources/technicians", self.tech)
        self.assertEqual(self.field.get("/technicians").json(), {"technicians": [self.tech]})
        self.assertEqual(self.office.get("/people").json()["people"][0], self.tech)
        self.post(self.office, "/pipeline", {"tower_id": "T-001", "images": [image("green")]}, 202)
        (row,) = self.dashboard()["findings"]
        proposal = {"finding_id": row["id"], "person_id": self.tech["id"]}
        self.post(self.field, "/propose_assignment", {**proposal, "person_id": "TECH-01"}, 409)
        saved = self.post(self.field, "/propose_assignment", proposal)
        self.assertEqual(saved["person_name"], self.tech["name"])

    def test_resources_are_office_only_and_persistent(self):
        resources = {
            "towers": self.tower,
            "technicians": self.tech,
            "outages": self.window,
            "stock": {"part": "coating", "quantity": 3},
        }
        for kind, payload in resources.items():
            path = f"/resources/{kind}"
            self.post(self.field, path, payload, 403)
            saved = self.post(self.office, path, payload)
            if kind != "stock":
                self.assertEqual(saved["id"], payload["id"])
                self.post(self.office, path, payload, 409)
        self.post(self.office, "/resources/stock", {"part": "coating", "quantity": 1})
        self.post(self.office, "/resources/stock", {"part": "coating", "quantity": -1}, 422)
        app.state.store = Store(self.folder, url="")
        state = self.dashboard()
        self.assertEqual(state["stock"], {"coating": 1})
        self.assertEqual(state["towers"], [{**self.tower, "history": []}])
        self.assertEqual(state["technicians"], [self.tech])
        (window,) = state["outages"]
        self.assertEqual(window["id"], self.window["id"])
        self.assertTrue(window["available"])
        self.assertIsNone(window["booked_by"])
        self.assertEqual([e["type"] for e in state["events"]], ["resource"] * 5)

    def test_manual_inspection_to_field_report(self):
        tower = self.post(self.office, "/resources/towers", self.tower)
        tech = self.post(self.office, "/resources/technicians", self.tech)
        upload = {"tower_id": tower["id"], "images": [image("blue")]}
        self.post(self.office, "/pipeline", {**upload, "live": True}, 403)
        self.post(self.office, "/pipeline", upload, 202)
        state = self.dashboard()
        (row,) = state["findings"]
        self.assertEqual(row["tower_id"], tower["id"])
        self.assertEqual(row["defect"], "unknown")
        self.assertTrue(row["needs_review"])
        self.assertFalse(any("risk " in e["message"].lower() for e in state["events"]))
        for key in ("severity", "risk_score", "fix_by"):
            self.assertIsNone(row[key])
        self.assertEqual(state["orders"], [])
        self.post(
            self.office,
            "/review",
            {
                "finding_id": row["id"],
                "defect": "broken_insulator",
                "severity": 4,
            },
        )
        (order,) = self.dashboard()["orders"]
        self.assertEqual(order["status"], "pending")
        self.assertIsNone(order["technician_id"])
        ref = {"work_order_id": order["id"]}
        dispatch = {**ref, "technician_id": tech["id"], "accepted": True}
        self.post(self.field, "/dispatch", dispatch, 409)
        self.post(self.field, "/approve", ref, 403)
        approved = self.post(self.office, "/approve", ref)
        self.assertEqual(approved["technician_id"], tech["id"])
        self.assertEqual(self.dashboard()["orders"][0]["technician_id"], tech["id"])
        self.post(self.field, "/reserve_part", ref, 409)
        checks = self.field.get(f"/safety_checklist/{order['id']}").json()["checks"]
        self.assertTrue(checks)
        self.post(
            self.field, "/log_check", {**ref, "check_id": checks[0]["id"], "passed": True}, 409
        )
        self.assertIn(
            self.field.post("/dispatch", json={**dispatch, "technician_id": "TECH-01"}).status_code,
            (404, 409, 422),
        )
        self.assertEqual(self.post(self.field, "/dispatch", dispatch)["dispatch"], "accepted")
        for check in checks:
            self.post(self.field, "/log_check", {**ref, "check_id": check["id"], "passed": True})
        self.post(
            self.field, "/log_finding", {**ref, "finding": "Disc split", "false_alarm": False}
        )
        request = {**ref, "kind": "weather"}
        self.post(self.field, "/calls", {**request, "person_id": "TECH-01"}, 409)
        (call,) = self.post(self.field, "/calls", request)["calls"]
        self.assertEqual(call["person_name"], tech["name"])
        steps = list(range(1, order["total_steps"] + 1))
        self.assertTrue(steps)
        for step in steps:
            if step in (1, steps[-1]):
                reading = self.field.get(f"/weather_alert/{tower['id']}").raise_for_status().json()
                self.assertIs(reading["alert"], False)
            self.post(self.field, "/log_step", {**ref, "step": step})
            if step == 1:
                app.state.store = Store(self.folder, url="")
                resumed = self.field.get(f"/work_order/{order['id']}").json()
                self.assertEqual(resumed["steps_done"], [1])
                self.assertEqual(resumed["technician_id"], tech["id"])
        self.post(self.field, "/confirm_fix", {**ref, "parts": ["insulator"], "steps_done": steps})
        self.post(self.field, "/close_work_order", ref)
        report = self.post(self.field, "/call_transcript", {**ref, "transcript": "Disc replaced."})
        self.assertEqual(report["source"], "local")
        self.assertEqual(report["result"], "closed")
        self.assertEqual(report["tower_name"], tower["name"])
        self.assertEqual(report["technician"], tech["name"])
        self.assertEqual(report["steps_done"], steps)
        self.assertEqual(report["finding_id"], row["id"])
        self.post(self.office, "/pipeline", {**upload, "images": [image("green")]}, 202)
        app.state.store = Store(self.folder, url="")
        final = self.dashboard()
        self.assertEqual(len(final["findings"]), 2)
        self.assertEqual(
            [(o["id"], o["status"]) for o in final["orders"]], [(order["id"], "closed")]
        )
        self.assertEqual(final["reports"], [report])
        self.assertEqual(
            self.office.get(f"/photo/{row['id']}").content,
            base64.b64decode(upload["images"][0]["data"]),
        )
        self.assertTrue(self.office.get(f"/reports/{order['id']}.pdf").content.startswith(b"%PDF"))

    def test_unclassified_west_record_is_removed_without_touching_real_work(self):
        store = app.state.store
        finding_id = "F-32b7b434e216459285836da4"
        order_id = "WO-32b7b434e216459285836da4"
        with store.edit() as state:
            state["towers"]["3"] = {"id": "3", "name": "west", "section": "west", "lat": 45.0, "lon": 45.0}
            state["towers"]["Ridge_A"] = {"id": "Ridge_A", "name": "North Ridge"}
            state["findings"] = [
                {"id": finding_id, "tower_id": "3", "image": "000.png", "source": "error"},
                {"id": "F-real", "tower_id": "Ridge_A", "image": "a.jpg", "source": "grok"},
            ]
            state["orders"][order_id] = {"id": order_id, "status": "approved"}
            state["orders"]["WO-real"] = {"id": "WO-real", "status": "pending"}
            state["logs"][order_id] = {"approved_at": "2026-12-18T14:30:33Z"}
            state["technicians"] = [
                {"id": "TECH-01", "name": "Technician 1"},
                {"id": "TECH-02", "name": "Technician 2"},
                {"id": "Crew_7", "name": "Alex Ridge"},
            ]
            state["events"] = [
                {"id": 1, "type": "review", "message": "3 reviewed · birds_nest"},
                {"id": 2, "type": "resource", "message": "Tower registered · 3"},
                {"id": 3, "type": "resource", "message": "Technician registered · TECH-01"},
            ]
            state["sequence"] = 3
        store.put("photo:" + finding_id, b"not-a-photo")
        store.drop_unclassified_west_record()
        state = store.read()
        self.assertNotIn("3", state["towers"])
        self.assertEqual(state["towers"]["Ridge_A"]["name"], "North Ridge")
        self.assertEqual([item["id"] for item in state["findings"]], ["F-real"])
        self.assertNotIn(order_id, state["orders"])
        self.assertIn("WO-real", state["orders"])
        self.assertNotIn(order_id, state["logs"])
        self.assertIsNone(store.get("photo:" + finding_id))
        names = {item["id"]: item["name"] for item in state["technicians"]}
        self.assertEqual(names["TECH-01"], "Martin Horváth")
        self.assertEqual(names["TECH-02"], "Eva Nováková")
        self.assertEqual(names["Crew_7"], "Alex Ridge")
        self.assertEqual([event["type"] for event in state["events"]], ["resource"])
