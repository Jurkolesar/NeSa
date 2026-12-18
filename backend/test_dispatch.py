"""Dispatcher contract against an isolated, restartable demo workspace."""

import os
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.main import app
from backend.storage import Store


class DispatchTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            patch.dict(
                os.environ,
                FIELD_API_KEY="crew",
                OFFICE_API_KEY="desk",
                VERCEL="",
                DATABASE_URL="",
                XAI_API_KEY="",
                ELO_ALLOW_PAID="",
            )
        )
        self.folder = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(app.state, "store", Store(self.folder, url="", demo=True)))
        self.field = TestClient(app, headers={"Authorization": "Bearer crew"})
        self.office = TestClient(app)
        self.office.auth = ("office", "desk")

    def approve(self, oid="WO-001"):
        self.office.post("/approve", json={"work_order_id": oid}).raise_for_status()

    def post(self, route, status=200, *, oid="WO-001", key=None, **data):
        if route != "report_defect":
            data["work_order_id"] = oid
        headers = {"Idempotency-Key": key} if key else {}
        result = self.field.post("/" + route, json=data, headers=headers)
        self.assertEqual(result.status_code, status, result.text)
        return result.json()

    def order(self, oid="WO-001"):
        return self.field.get("/work_order/" + oid).raise_for_status().json()

    def events(self, route):
        return [e for e in app.state.store.after(0) if e["type"] == route]

    def test_dispatch_approval_retry_and_reassignment(self):
        view = self.field.get("/dashboard").raise_for_status().json()
        self.assertEqual(set(view), {"findings", "orders", "towers"})
        self.post("approve", 403)
        decline = {"technician_id": "TECH-01", "accepted": False, "reason": "Busy"}
        self.post("dispatch", 409, **decline)
        self.approve()
        first = self.post("dispatch", key="offer-1", **decline)
        self.assertEqual(first["dispatch"], "declined")
        self.assertEqual(first["next_technician_id"], "TECH-02")
        self.assertEqual(self.post("dispatch", key="offer-1", **decline), first)
        self.post("dispatch", 409, key="offer-1", technician_id="TECH-02", accepted=True)
        result = self.post("dispatch", technician_id="TECH-02", accepted=True)
        self.assertEqual(result["dispatch"], "accepted")
        self.assertIsNone(result["next_technician_id"])
        self.assertEqual(self.order()["technician_id"], "TECH-02")
        self.assertEqual(self.order()["dispatch"], result)
        self.assertEqual(len(self.events("dispatch")), 2)

    def test_all_declined_hands_off(self):
        self.approve()
        for tech in ("TECH-01", "TECH-02"):
            result = self.post("dispatch", technician_id=tech, accepted=False)
        self.assertIsNone(result["next_technician_id"])
        self.assertEqual(self.order()["status"], "handoff")
        self.post("reserve_part", 409)

    def test_outage_section_deadline_availability_and_double_booking(self):
        with app.state.store.edit() as state:
            for order in state["orders"].values():
                order["fix_by"] = "2099-01-01"
        self.approve()
        self.approve("WO-002")
        self.approve("WO-005")
        self.post("book_outage", 409, outage_id="OUT-3")
        self.post("book_outage", 409, oid="WO-002", outage_id="OUT-2")
        with app.state.store.edit() as state:
            state["orders"]["WO-001"]["fix_by"] = "2000-01-01"
        self.post("book_outage", 409, outage_id="OUT-1")
        windows = self.field.get("/outage_windows/WO-005").raise_for_status().json()
        self.assertEqual(windows["section"], "West")
        slot = next(w for w in windows["windows"] if w["id"] == "OUT-1")
        self.assertTrue(slot["available"])
        booked = self.post("book_outage", oid="WO-005", outage_id=slot["id"])
        self.assertEqual(booked["start"], slot["start"])
        self.assertEqual(self.order("WO-005")["outage"], booked)
        with app.state.store.edit() as state:
            state["orders"]["WO-001"]["fix_by"] = "2099-01-01"
        self.post("book_outage", 409, outage_id=slot["id"])
        self.assertEqual(len(self.events("book_outage")), 1)

    def test_stock_shortage_request_and_restart(self):
        self.post("reserve_part", 409)
        self.approve()
        reserved = self.post("reserve_part", key="reserve-once")
        self.assertEqual(reserved, {"part": "insulator", "reserved": True, "stock_left": 4})
        self.assertEqual(self.post("reserve_part", key="reserve-once"), reserved)
        with app.state.store.edit() as state:
            state["orders"]["WO-099"] = dict(
                state["orders"]["WO-005"],
                id="WO-099",
                status="pending",
                defect="missing_part",
                part="fastener",
                procedure_id="P-03",
            )
        self.approve("WO-099")
        shortage = self.post("reserve_part", oid="WO-099")
        self.assertFalse(shortage["reserved"])
        self.assertEqual(shortage["stock_left"], 0)
        self.assertIn("supplier", shortage)
        self.post("purchase_request", 409, oid="WO-099", part="unknown", quantity=1)
        self.post("purchase_request", 422, oid="WO-099", part="fastener", quantity=0)
        request = self.post("purchase_request", oid="WO-099", part="fastener", quantity=1)
        self.assertEqual(request["status"], "requested")
        self.post("purchase_request", 409, oid="WO-099", part="fastener", quantity=2)
        app.state.store = Store(self.folder, url="", demo=True)
        self.assertEqual(self.order()["reservation"], reserved)
        self.assertEqual(self.order("WO-099")["purchase_request"], request)
        self.assertEqual(len(self.events("purchase_request")), 1)

    def test_request_additional_fastener_without_buying_or_reserving(self):
        self.approve("WO-005")
        result = self.post("purchase_request", oid="WO-005", part="fastener", quantity=1)
        self.assertEqual(result, {"request_id": "PR-001", "status": "requested"})
        self.assertIsNone(self.order("WO-005")["reservation"])
        self.assertEqual(self.office.get("/dashboard").json()["stock"]["fastener"], 0)

    def test_camera_report_needs_human_review(self):
        report = {
            "tower_id": "T-001",
            "defect": "birds_nest",
            "severity": 2,
            "description": "Nest on the east cross-arm",
            "reported_by": "field_agent",
        }
        self.post("report_defect", 422, **{**report, "defect": "none"})
        result = self.post("report_defect", **report)
        self.assertTrue(result["needs_review"])
        self.assertEqual(self.post("report_defect", **report), result)
        self.office.post("/pipeline", json={}).raise_for_status()
        fid = result["finding_id"]
        oid = fid.replace("F-", "WO-")
        view = self.field.get("/dashboard").raise_for_status().json()
        finding = next(f for f in view["findings"] if f["id"] == fid)
        self.assertIsNone(finding.get("prediction"))
        self.assertNotIn(oid, [o["id"] for o in view["orders"]])
        self.assertEqual(self.office.get("/photo/" + fid).status_code, 404)
        review = {"finding_id": fid, "defect": "birds_nest", "severity": 3}
        self.assertEqual(self.field.post("/review", json=review).status_code, 403)
        self.office.post("/review", json=review).raise_for_status()
        app.state.store = Store(self.folder, url="", demo=True)
        order = self.order(oid)
        self.assertEqual((order["status"], order["severity"]), ("pending", 3))
        self.assertEqual(len(self.events("report_defect")), 1)
