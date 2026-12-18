"""Exercise the proposal router independently of provider credentials."""

import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import assignments, dispatcher
from backend.storage import Store


class AssignmentTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, VERCEL=""))
        folder = self.enterContext(TemporaryDirectory())
        app = FastAPI()
        self.store = app.state.store = Store(folder, url="", demo=True)
        app.include_router(assignments.router)
        app.include_router(dispatcher.router)

        @app.middleware("http")
        async def role(request, call_next):
            request.state.field = request.headers.get("authorization") == "Bearer crew"
            request.state.simulated = False
            return await call_next(request)

        self.office = TestClient(app)
        self.field = TestClient(app, headers={"Authorization": "Bearer crew"})
        self.body = {"work_order_id": "WO-001", "technician_id": "TECH-02", "reason": "Nearby"}

    def propose(self):
        proposal = self.field.post("/propose_assignment", json=self.body).raise_for_status().json()
        self.assertEqual(
            proposal, dict(self.body, proposal_id=proposal["proposal_id"], status="pending")
        )
        return {"proposal_id": proposal["proposal_id"]}

    def test_release_is_office_only_and_does_not_accept(self):
        self.assertEqual(self.office.post("/propose_assignment", json=self.body).status_code, 403)
        before = self.store.read()["orders"]["WO-001"]
        ref = self.propose()
        self.assertEqual(self.field.post("/approve_assignment", json=ref).status_code, 403)
        self.assertEqual(self.store.read()["orders"]["WO-001"], before)
        approved = self.office.post("/approve_assignment", json=ref).raise_for_status().json()
        self.assertEqual(approved, dict(self.body, **ref, status="approved"))
        state = self.store.read()
        self.assertEqual(state["orders"]["WO-001"]["technician_id"], "TECH-02")
        self.assertEqual(state["orders"]["WO-001"]["status"], "approved")
        self.assertTrue(state["logs"]["WO-001"]["approved_at"])
        self.assertIsNone(state["logs"]["WO-001"].get("dispatch"))
        decision = self.field.post("/dispatch", json=dict(self.body, accepted=True))
        self.assertEqual(decision.raise_for_status().json()["dispatch"], "accepted")
        self.assertEqual(self.office.post("/approve_assignment", json=ref).status_code, 409)

    def test_conflicting_proposals_and_concurrent_approval(self):
        ref = self.propose()
        self.assertEqual(self.propose(), ref)
        for change, code in (
            ({"technician_id": "TECH-01"}, 409),
            ({"reason": "Changed"}, 409),
            ({"technician_id": "missing"}, 404),
            ({"work_order_id": "missing"}, 404),
        ):
            response = self.field.post("/propose_assignment", json={**self.body, **change})
            self.assertEqual(response.status_code, code)

        def approve(_):
            return self.office.post("/approve_assignment", json=ref).raise_for_status().json()

        with ThreadPoolExecutor(3) as pool:
            results = list(pool.map(approve, range(3)))
        self.assertEqual(results, [results[0]] * 3)
        self.assertEqual(
            [event["type"] for event in self.store.after(0)],
            ["propose_assignment", "approve", "approve_assignment"],
        )

    def test_approval_guards_and_stale_order(self):
        ref = self.propose()
        with self.store.edit() as state:
            state["job"] = {"id": "busy"}
        self.assertEqual(self.office.post("/approve_assignment", json=ref).status_code, 409)
        with self.store.edit() as state:
            state["job"] = None
            state["orders"]["WO-001"]["defect"] = "changed"
        self.assertEqual(self.office.post("/approve_assignment", json=ref).status_code, 409)
        state = self.store.read()
        self.assertEqual(state["orders"]["WO-001"]["status"], "pending")
        self.assertEqual(state["assignments"][ref["proposal_id"]]["status"], "pending")
        self.assertEqual(len(self.store.after(0)), 1)

    def test_receipts_reject_reused_key(self):
        headers = {"Idempotency-Key": "assignment-request"}
        url = "/propose_assignment"
        first = self.field.post(url, json=self.body, headers=headers).raise_for_status()
        self.assertEqual(first.json(), self.field.post(url, json=self.body, headers=headers).json())
        changed = dict(self.body, work_order_id="WO-002")
        self.assertEqual(self.field.post(url, json=changed, headers=headers).status_code, 409)

    def test_operational_approval_rechecks_registry(self):
        with self.store.edit() as state:
            state["operational"] = True
            state["technicians"] = [{"id": "Crew-A", "name": "North team"}]
            state["towers"] = {}
            state["orders"]["WO-001"]["technician_id"] = None
        self.assertEqual(self.field.post("/propose_assignment", json=self.body).status_code, 404)
        self.body["technician_id"] = "Crew-A"
        ref = self.propose()
        self.assertEqual(self.office.post("/approve_assignment", json=ref).status_code, 404)
        with self.store.edit() as state:
            self.assertIsNone(state["orders"]["WO-001"]["technician_id"])
            state["towers"]["T-001"] = {"id": "T-001"}
        self.office.post("/approve_assignment", json=ref).raise_for_status()
        self.assertEqual(self.store.read()["orders"]["WO-001"]["technician_id"], "Crew-A")

    def test_finding_proposal_replaces_stale_office_request(self):
        stale = self.propose()
        url = "/propose_assignment"
        body = {"finding_id": "F-001", "person_id": "TECH-02"}
        first = self.field.post(url, json=body).raise_for_status().json()
        self.assertEqual(first["person_name"], "Eva Nováková")
        self.assertEqual(first["status"], "proposed")
        self.assertEqual(self.store.read()["proposals"], [first])
        self.assertEqual(len(self.store.after(0)), 1)
        body["person_id"] = "TECH-01"
        moved = self.field.post(url, json=body).raise_for_status().json()
        self.assertEqual(self.field.post(url, json=body).json(), moved)
        state = self.store.read()
        self.assertEqual(state["proposals"], [moved])
        self.assertEqual(state["orders"]["WO-001"]["status"], "pending")
        self.assertNotIn(stale["proposal_id"], state["proposal_orders"])
        self.assertEqual(self.office.post("/approve_assignment", json=stale).status_code, 404)
        (pending,) = state["assignments"].values()
        self.assertEqual(pending["technician_id"], "TECH-01")
        ref = {"proposal_id": pending["proposal_id"]}
        self.office.post("/approve_assignment", json=ref).raise_for_status()
        self.assertEqual(self.store.read()["orders"]["WO-001"]["status"], "approved")

    def test_finding_without_order_uses_live_roster_but_never_creates_work(self):
        with self.store.edit() as state:
            state["operational"] = True
            state["technicians"] = [{"id": "Crew", "name": "North"}]
        url = "/propose_assignment"
        body = {"finding_id": "F-004", "person_id": "Crew"}
        self.assertEqual(self.field.post(url, json=dict(body, person_id="TECH-01")).status_code, 409)
        self.assertEqual(self.field.post(url, json=dict(body, finding_id="missing")).status_code, 404)
        item = self.field.post(url, json=body).raise_for_status().json()
        self.assertEqual(item["person_name"], "North")
        self.assertIsNone(item["work_order_id"])
        self.assertFalse(self.store.read().get("assignments"))
