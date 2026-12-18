"""The written chief acts on the live workspace and does not invent stock or approval."""

import os
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.main import app
from backend.storage import Store


def decision(**overrides):
    body = {
        "action": "reply",
        "work_order_id": "",
        "technician_id": "",
        "part": "",
        "quantity": 0,
        "outage_id": "",
        "note": "Board checked.",
    }
    body.update(overrides)
    return body


class ChiefTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            patch.dict(
                os.environ,
                FIELD_API_KEY="crew",
                OFFICE_API_KEY="desk",
                OFFICE_USER="office",
                VERCEL="",
                DATABASE_URL="",
                XAI_API_KEY="",
                ELO_ALLOW_PAID="",
                LIVEKIT_URL="",
                LIVEKIT_API_KEY="",
                LIVEKIT_API_SECRET="",
                LIVEKIT_PUBLIC_URL="",
            )
        )
        self.folder = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(app.state, "store", Store(self.folder, url="", demo=True)))
        self.field = TestClient(app, headers={"Authorization": "Bearer crew"})
        self.office = TestClient(app)
        self.office.auth = ("office", "desk")
        self.grok = self.enterContext(patch("backend.chief.complete_json", return_value=decision()))

    def post(self, message, status=200, **choice):
        self.grok.return_value = decision(**choice)
        result = self.office.post("/chief", json={"message": message})
        self.assertEqual(result.status_code, status, result.text)
        return result.json() if status == 200 else result

    def enable_paid(self):
        self.enterContext(patch.dict(os.environ, XAI_API_KEY="test-key", ELO_ALLOW_PAID="1"))

    def state(self):
        return app.state.store.read()

    def test_field_key_cannot_use_the_chief(self):
        self.enable_paid()
        response = self.field.post("/chief", json={"message": "Order the insulator"})
        self.assertEqual(response.status_code, 403)
        self.grok.assert_not_called()
        self.assertNotIn("purchase_requests", self.state())

    def test_paid_off_reads_the_board_and_orders_nothing(self):
        result = self.post("Order the insulator", action="order_part", part="insulator", quantity=1)
        self.assertIn("Paid Grok is off", result["reply"])
        self.assertEqual(result["action"], "reply")
        self.assertIsNone(result["call_id"])
        self.grok.assert_not_called()
        self.assertNotIn("purchase_requests", self.state())
        self.assertEqual(len(result["messages"]), 2)

    def test_orders_a_known_part_without_taking_stock_or_approving(self):
        self.enable_paid()
        result = self.post(
            "Order a fastener for WO-001",
            action="order_part",
            work_order_id="WO-001",
            part="fastener",
            quantity=1,
        )
        self.assertEqual(result["action"], "order_part")
        self.assertIn("PR-001", result["reply"])
        self.assertIn("did not approve", result["reply"])
        state = self.state()
        self.assertEqual(state["orders"]["WO-001"]["status"], "pending")
        self.assertEqual(
            state["purchase_requests"]["PR-001"],
            {
                "work_order_id": "WO-001",
                "part": "fastener",
                "quantity": 1,
                "timestamp": state["purchase_requests"]["PR-001"]["timestamp"],
            },
        )
        self.assertNotIn("stock", state)
        order = self.office.get("/dashboard").json()["orders"]
        row = next(item for item in order if item["id"] == "WO-001")
        self.assertEqual(row["purchase_request"]["quantity"], 1)
        self.assertEqual(row["purchase_request"]["part"], "fastener")
        again = self.post(
            "Order a fastener for WO-001",
            action="order_part",
            work_order_id="WO-001",
            part="fastener",
            quantity=1,
        )
        self.assertIn("already", again["reply"])
        self.assertEqual(list(self.state()["purchase_requests"]), ["PR-001"])

    def test_refuses_an_unknown_part_and_a_missing_order(self):
        self.enable_paid()
        refused = self.post(
            "Order a widget for WO-001",
            action="order_part",
            work_order_id="WO-001",
            part="widget",
            quantity=1,
        )
        self.assertNotIn("purchase_requests", self.state())
        self.assertIn("insulator", refused["reply"])
        missing = self.post(
            "Order the insulator",
            action="order_part",
            work_order_id="WO-missing",
            part="insulator",
            quantity=1,
        )
        self.assertIn("not on the board", missing["reply"])
        self.assertNotIn("purchase_requests", self.state())

    def test_status_question_cannot_be_turned_into_an_order(self):
        self.enable_paid()
        result = self.post(
            "What is on the board?",
            action="order_part",
            work_order_id="WO-001",
            part="insulator",
            quantity=20,
            note="I ordered PR-001",
        )
        self.assertEqual(result["action"], "reply")
        self.assertNotIn("PR-", result["reply"])
        self.assertNotIn("purchase_requests", self.state())

    def test_a_reply_cannot_claim_an_order_that_was_not_placed(self):
        self.enable_paid()
        result = self.post("What is on the board?", action="reply", note="I ordered PR-009 for a new tower")
        self.assertNotIn("PR-009", result["reply"])
        self.assertIn("Open work", result["reply"])

    def test_model_failure_changes_nothing(self):
        self.enable_paid()
        self.grok.side_effect = RuntimeError("down")
        result = self.office.post("/chief", json={"message": "Order the insulator"})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertIn("Nothing was changed", result.json()["reply"])
        self.assertNotIn("purchase_requests", self.state())

    def test_propose_does_not_assign_or_approve(self):
        self.enable_paid()
        result = self.post(
            "Propose Eva for WO-001",
            action="propose",
            work_order_id="WO-001",
            technician_id="TECH-02",
        )
        self.assertEqual(result["action"], "propose")
        self.assertIn("Eva Nováková", result["reply"])
        self.assertIn("did not approve", result["reply"])
        state = self.state()
        order = state["orders"]["WO-001"]
        self.assertEqual(order["status"], "pending")
        self.assertEqual(order["technician_id"], "TECH-01")
        proposal = next(iter(state["assignments"].values()))
        self.assertEqual(proposal["technician_id"], "TECH-02")
        self.assertEqual(proposal["status"], "pending")
        self.assertIsNone(state["logs"]["WO-001"].get("approved_at"))

    def test_reserve_waits_for_approval_then_decrements_recorded_stock(self):
        self.enable_paid()
        early = self.post("Reserve the stock for WO-001", action="reserve", work_order_id="WO-001")
        self.assertIn("not approved", early["reply"])
        self.assertNotIn("stock", self.state())
        self.office.post("/approve", json={"work_order_id": "WO-001"}).raise_for_status()
        saved = self.post("Reserve the stock for WO-001", action="reserve", work_order_id="WO-001")
        self.assertIn("Reserved one insulator", saved["reply"])
        self.assertEqual(self.state()["stock"]["insulator"], 4)
        self.assertEqual(saved["call_id"], None)

    def test_ring_only_the_approved_assignee(self):
        self.enable_paid()
        with patch("backend.calls.offer_dispatch", return_value={"call_id": "call-1"}) as ring:
            early = self.post("Call Martin", action="ring", work_order_id="WO-001", technician_id="TECH-01")
        self.assertEqual(ring.call_count, 0)
        self.assertIsNone(early["call_id"])
        self.office.post("/approve", json={"work_order_id": "WO-001"}).raise_for_status()
        with patch("backend.calls.offer_dispatch", return_value={"call_id": "call-1"}) as ring:
            other = self.post("Call Eva", action="ring", work_order_id="WO-001", technician_id="TECH-02")
            self.assertEqual(ring.call_count, 0)
            self.assertIn("Martin Horváth is assigned", other["reply"])
            placed = self.post("Call Martin", action="ring", work_order_id="WO-001", technician_id="TECH-01")
            self.assertEqual(ring.call_count, 1)
        self.assertEqual(placed["call_id"], "call-1")
        self.assertIn("ringing", placed["reply"])
        self.assertEqual(placed["messages"][-1]["text"], placed["reply"])

    def test_books_a_listed_window_after_approval(self):
        self.enable_paid()
        with app.state.store.edit() as state:
            state["orders"]["WO-001"]["fix_by"] = "2099-01-01"
        refused = self.post("Book the outage for WO-001", action="book", work_order_id="WO-001", outage_id="OUT-9")
        self.assertIn("not approved", refused["reply"])
        self.office.post("/approve", json={"work_order_id": "WO-001"}).raise_for_status()
        missing = self.post("Book the outage for WO-001", action="book", work_order_id="WO-001", outage_id="OUT-9")
        self.assertIn("not on the board", missing["reply"])
        booked = self.post("Book the outage for WO-001", action="book", work_order_id="WO-001", outage_id="OUT-1")
        self.assertEqual(booked["action"], "book")
        self.assertEqual(self.state()["logs"]["WO-001"]["outage"]["outage_id"], "OUT-1")

    def test_several_open_orders_need_an_id(self):
        self.enable_paid()
        result = self.post("Order the part", action="order_part", part="", quantity=1)
        self.assertIn("WO-001", result["reply"])
        self.assertIn("Say which work order", result["reply"])
        self.assertNotIn("purchase_requests", self.state())


class OperationalChiefTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            patch.dict(
                os.environ,
                FIELD_API_KEY="crew",
                OFFICE_API_KEY="desk",
                OFFICE_USER="office",
                VERCEL="",
                DATABASE_URL="",
                XAI_API_KEY="test-key",
                ELO_ALLOW_PAID="1",
                ELO_WORKSPACE="operational",
                LIVEKIT_URL="",
                LIVEKIT_API_KEY="",
                LIVEKIT_API_SECRET="",
                LIVEKIT_PUBLIC_URL="",
            )
        )
        folder = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(app.state, "store", Store(folder, url="", demo=False)))
        self.office = TestClient(app)
        self.office.auth = ("office", "desk")
        self.grok = self.enterContext(
            patch(
                "backend.chief.complete_json",
                return_value=decision(
                    action="order_part",
                    part="insulator",
                    quantity=2,
                ),
            )
        )
        with app.state.store.edit() as state:
            state["orders"]["WO-live"] = {
                "id": "WO-live",
                "tower_id": "Ridge_A",
                "defect": "broken_insulator",
                "severity": 4,
                "procedure_id": "P-01",
                "technician_id": None,
                "part": "insulator",
                "fix_by": "2026-12-20",
                "status": "pending",
            }
            state["technicians"] = [{"id": "Crew_7", "name": "Alex Ridge"}]

    def test_orders_the_orders_part_without_inventing_stock(self):
        result = self.office.post("/chief", json={"message": "Order the insulator"})
        self.assertEqual(result.status_code, 200, result.text)
        body = result.json()
        self.assertEqual(body["action"], "order_part")
        self.assertIn("2 × insulator", body["reply"])
        state = app.state.store.read()
        self.assertEqual(state["stock"], {})
        self.assertEqual(state["purchase_requests"]["PR-001"]["part"], "insulator")
        self.assertEqual(state["purchase_requests"]["PR-001"]["quantity"], 2)
        self.assertEqual(state["orders"]["WO-live"]["status"], "pending")
        self.assertIsNone(state["orders"]["WO-live"]["technician_id"])

    def test_reserve_does_not_invent_a_count(self):
        with app.state.store.edit() as state:
            state["orders"]["WO-live"]["status"] = "approved"
            state["logs"]["WO-live"] = {"approved_at": "2026-12-18T12:00:00Z"}
        self.grok.return_value = decision(action="reserve", work_order_id="WO-live")
        result = self.office.post("/chief", json={"message": "Reserve the stock"})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertIn("not recorded", result.json()["reply"])
        self.assertEqual(app.state.store.read()["stock"], {})

    def test_empty_board_does_not_invent_work(self):
        with app.state.store.edit() as state:
            state["orders"].clear()
        self.grok.return_value = decision(action="reply", note="")
        result = self.office.post("/chief", json={"message": "What is on the board?"})
        self.assertIn("No open work orders", result.json()["reply"])
        self.assertEqual(app.state.store.read()["orders"], {})
        self.assertEqual(app.state.store.read()["stock"], {})
