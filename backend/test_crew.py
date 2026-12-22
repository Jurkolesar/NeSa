"""Technician sessions and live line samples. No provider and no production DB."""

import base64
import os
import unittest
from datetime import UTC, datetime, timedelta
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

from backend import main
from backend.pipeline import mock
from backend.storage import Store


def jpeg(color):
    stream = BytesIO()
    Image.new("RGB", (32, 24), color).save(stream, "JPEG")
    return base64.b64encode(stream.getvalue()).decode()


class CrewTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "OFFICE_USER": "office",
                    "OFFICE_API_KEY": "desk",
                    "FIELD_API_KEY": "voice",
                    "CREW_PASSWORD": "linework",
                    "DATABASE_URL": "",
                    "VERCEL": "",
                    "XAI_API_KEY": "test",
                    "ELO_ALLOW_PAID": "1",
                    "LIVEKIT_URL": "",
                    "LIVEKIT_API_KEY": "",
                    "LIVEKIT_API_SECRET": "",
                    "LIVEKIT_PUBLIC_URL": "",
                },
            )
        )
        self.folder = self.enterContext(TemporaryDirectory())
        self.db = Store(self.folder, url="", demo=True)
        self.enterContext(patch.object(main.app.state, "store", self.db))
        self.vision = self.enterContext(patch("backend.closeups.complete_json"))
        self.vision.return_value = {
            "observation": "corrosion",
            "confidence": 0.91,
            "recommended_step": 1,
            "needs_review": False,
        }
        self.office = TestClient(main.app)
        self.office.auth = ("office", "desk")
        self.martin = TestClient(main.app)
        self.martin.auth = ("TECH-01", "linework")
        self.eva = TestClient(main.app)
        self.eva.auth = ("TECH-02", "linework")
        self.field = TestClient(main.app, headers={"Authorization": "Bearer voice"})

    def test_separate_dashboard_pages_and_rosters(self):
        for path in ("/technician.html", "/technician_roster"):
            self.assertEqual(TestClient(main.app).get(path).status_code, 401)
            self.assertEqual(self.field.get(path).status_code, 403)
        self.assertIn('/app.js', self.office.get("/office.html").text)
        self.assertNotIn('/crew.js', self.office.get("/office.html").text)
        page = self.martin.get("/office.html")
        self.assertEqual(page.url.path, "/technician.html")
        self.assertIn('/crew.js', page.text)
        self.assertNotIn('/app.js', page.text)
        self.assertEqual(self.martin.get("/technician_roster").json(), {
            "role": "technician",
            "technicians": [{"id": "TECH-01", "name": "Martin Horváth"}],
        })
        self.assertEqual(self.martin.get("/technician.html?as=TECH-02").status_code, 403)
        self.assertEqual(self.martin.get("/dashboard?as=TECH-02").status_code, 403)
        self.assertEqual(self.office.get("/technician_roster").json()["role"], "manager")

    def test_local_and_office_previews_remain_scoped(self):
        for local in (False, True):
            with self.subTest(local=local), patch.dict(
                os.environ, {"OFFICE_API_KEY": "", "FIELD_API_KEY": ""} if local else {}
            ):
                client = TestClient(main.app) if local else self.office
                self.assertEqual(client.get("/technician.html?as=TECH-02").status_code, 200)
                self.assertEqual(client.get("/technician.html?as=unknown").url.query, b"")
                headers = {"X-View-As": "TECH-02"}
                preview = client.get("/dashboard", headers=headers).json()
                self.assertEqual(preview["role"], "technician")
                self.assertEqual(preview["person_id"], "TECH-02")
                self.assertNotIn("stock", preview)
                self.assertTrue(all(row["technician_id"] == "TECH-02" for row in preview["orders"]))
                self.assertEqual(client.post("/approve", headers=headers, json={"work_order_id": "WO-001"}).status_code, 403)
                self.assertEqual(client.get("/dashboard").json()["role"], "manager")
                self.assertEqual(client.get("/dashboard?as=unknown").status_code, 404)
                self.assertEqual(client.get("/events?as=unknown&once=true").status_code, 404)
                self.assertEqual(client.get("/dashboard", headers={"X-View-As": ""}).status_code, 404)
                if local:
                    self.assertEqual(client.get("/technician_roster", headers={"X-Forwarded-Host": "example.org"}).status_code, 401)

    def test_sessions_stay_separate_and_do_not_invent_a_job(self):
        denied = self.martin.get("/dashboard", auth=("TECH-01", "desk"))
        self.assertEqual(denied.status_code, 401)
        martin = self.martin.get("/dashboard").json()
        eva = self.eva.get("/dashboard").json()
        office = self.office.get("/dashboard").json()
        self.assertEqual(martin["role"], "technician")
        self.assertEqual(martin["person_id"], "TECH-01")
        self.assertEqual(martin["name"], "Martin Horváth")
        self.assertIsNone(martin["place"])
        self.assertNotIn("chief", martin)
        self.assertNotIn("stock", martin)
        self.assertTrue(martin["orders"])
        self.assertTrue(all(row["technician_id"] == "TECH-01" for row in martin["orders"]))
        self.assertTrue(all(row["technician_id"] == "TECH-02" for row in eva["orders"]))
        self.assertEqual(office["role"], "manager")
        self.assertGreater(len(office["orders"]), len(martin["orders"]))
        before = self.db.read()["orders"]["WO-001"]["status"]
        self.assertEqual(self.martin.post("/approve", json={"work_order_id": "WO-001"}).status_code, 403)
        self.assertEqual(self.martin.post("/chief", json={"message": "Approve it"}).status_code, 403)
        self.assertEqual(
            self.martin.post(
                "/calls", json={"kind": "manager", "person_id": "MANAGER", "work_order_id": "WO-001"}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.martin.post(
                "/calls", json={"kind": "field", "person_id": "TECH-02", "work_order_id": "WO-001"}
            ).status_code,
            403,
        )
        refused = self.martin.post(
            "/calls", json={"kind": "field", "person_id": "TECH-01", "work_order_id": "WO-001"}
        )
        self.assertEqual(refused.status_code, 409)
        self.assertEqual(self.db.read()["orders"]["WO-001"]["status"], before)
        self.assertNotIn("live_calls", self.db.read())
        self.vision.assert_not_called()
        with patch.dict(os.environ, CREW_PASSWORD="desk"):
            self.assertEqual(self.martin.get("/dashboard").status_code, 401)
            self.assertEqual(self.office.get("/dashboard").status_code, 200)

    def test_place_uses_the_recorded_tower_and_a_frame_does_not_approve(self):
        self.office.post("/approve", json={"work_order_id": "WO-001"}).raise_for_status()
        view = self.martin.get("/dashboard").json()
        tower = next(item for item in mock["towers"] if item["id"] == "T-001")
        self.assertEqual(view["place"]["work_order_id"], "WO-001")
        self.assertEqual(view["place"]["tower"]["name"], tower["name"])
        self.assertEqual(view["place"]["tower"].get("lat"), tower.get("lat"))
        eva = self.eva.get("/dashboard").json()
        own = {row["tower_id"] for row in eva["orders"]}
        self.assertTrue(all(item["id"] in own for item in eva["towers"]))
        bare = {"work_order_id": "WO-001", "call_id": "room", "image": jpeg("green")}
        self.assertEqual(self.martin.post("/live_frame", json=bare).status_code, 403)
        self.assertEqual(self.office.post("/live_frame", json=bare).status_code, 401)
        self.vision.assert_not_called()
        with self.db.edit() as state:
            state["live_calls"] = {
                "room": {
                    "person_id": "TECH-01",
                    "kind": "field",
                    "work_order_id": "WO-001",
                    "status": "ringing",
                    "expires_at": (datetime.now(UTC) + timedelta(minutes=20)).isoformat(),
                }
            }
        first = self.martin.post("/live_frame", json=bare)
        self.assertEqual(first.status_code, 200, first.text)
        body = first.json()
        self.assertTrue(body["fresh"])
        self.assertEqual(body["defect"], "corrosion")
        self.assertNotIn("digest", body)
        self.assertEqual(self.vision.call_count, 1)
        again = self.martin.post("/live_frame", json={**bare, "image": jpeg("blue")})
        self.assertFalse(again.json()["fresh"])
        self.assertEqual(self.vision.call_count, 1)
        saved = self.db.read()
        self.assertEqual(saved["orders"]["WO-001"]["status"], "approved")
        self.assertFalse(saved["logs"]["WO-001"].get("closeups"))
        self.assertEqual(saved["events"][-1]["type"], "live_watch")
        watch = self.field.get("/live_watch/WO-001").json()["watch"]
        self.assertEqual(watch["defect"], "corrosion")
        self.assertEqual(self.eva.get("/live_watch/WO-001").status_code, 403)
        self.assertEqual(self.eva.get("/photo/F-001").status_code, 404)
        self.assertEqual(self.martin.get("/photo/F-001").status_code, 200)
        office = self.office.get("/dashboard").json()
        self.assertEqual(office["watches"][0]["defect"], "corrosion")

    def test_operational_place_does_not_invent_a_missing_tower(self):
        self.enterContext(patch.object(main.app.state, "store", Store(self.folder, url="", demo=False)))
        db = main.app.state.store
        with db.edit() as state:
            state["technicians"] = [
                {"id": "TECH-01", "name": "Martin Horváth"},
                {"id": "TECH-02", "name": "Eva Nováková"},
            ]
            state["towers"]["T-real"] = {
                "id": "T-real",
                "name": "North",
                "section": "L9",
                "lat": 48.1,
                "lon": 17.2,
            }
            state["orders"]["WO-wait"] = {
                "id": "WO-wait",
                "tower_id": "GONE",
                "technician_id": "TECH-01",
                "status": "approved",
                "defect": "corrosion",
                "procedure_id": "P-02",
            }
            state["orders"]["WO-now"] = {
                "id": "WO-now",
                "tower_id": "T-real",
                "technician_id": "TECH-01",
                "status": "in_progress",
                "defect": "missing_part",
                "procedure_id": "P-03",
            }
            state["logs"]["WO-wait"] = {"approved_at": "2026-12-18T12:00:00Z"}
            state["logs"]["WO-now"] = {"approved_at": "2026-12-18T12:05:00Z"}
        view = self.martin.get("/dashboard").json()
        self.assertEqual(view["place"]["work_order_id"], "WO-now")
        self.assertEqual(view["place"]["tower"], {
            "id": "T-real",
            "name": "North",
            "section": "L9",
            "lat": 48.1,
            "lon": 17.2,
        })
        self.assertEqual([item["id"] for item in view["towers"]], ["T-real"])
        self.assertIsNone(view["watch"])
        self.assertEqual(self.eva.get("/dashboard").json()["orders"], [])
        self.assertIsNone(self.eva.get("/dashboard").json()["place"])
        self.assertEqual(db.read()["towers"].keys(), {"T-real"})


if __name__ == "__main__":
    unittest.main()
