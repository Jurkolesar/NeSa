import json
import unittest
from copy import deepcopy
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import main


class FieldTest(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        for key in ("orders", "logs", "events"):
            self.enterContext(patch.object(main, key, deepcopy(getattr(main, key))))
        self.ref = {"work_order_id": "WO-001"}

    def post(self, path, status=200, **kwargs):
        response = self.client.post("/" + path, json={**self.ref, **kwargs})
        self.assertEqual(response.status_code, status, response.text)
        return response.json()

    def start(self):
        self.post("approve")
        checks = self.client.get("/safety_checklist/WO-001").json()["checks"]
        self.assertEqual(len(checks), 3)
        for check in checks:
            self.post("log_check", check_id=check["id"], passed=True)

    def test_technician_call(self):
        order = self.client.get("/work_order/WO-001").json()
        self.assertEqual(order["status"], "pending")
        self.assertTrue(self.client.get("/tower/" + order["tower_id"]).json()["history"])
        self.assertEqual(self.client.get("/procedure/P-01/step/1").json()["total"], 3)
        self.assertTrue(self.client.get("/weather_alert/T-001?debug=true").json()["alert"])
        self.start()
        self.post("log_finding", finding="Cracked disc", false_alarm=False)
        self.post("confirm_fix", parts=["insulator"], steps_done=[1, 2, 3])
        self.post("close_work_order")
        report = self.post("call_transcript", transcript="All done.")
        self.assertEqual(report["result"], "closed")
        self.assertEqual(report["parts"], ["insulator"])
        self.assertEqual(len(report["safety_checks"]), 3)
        self.assertEqual(main.events[-1]["type"], "call_transcript")
        json.dumps(main.events)

    def test_gates(self):
        self.post("log_check", 409, check_id="C1", passed=True)
        self.post("approve")
        self.post("log_finding", 409, finding="Clear", false_alarm=True)
        self.post("log_check", 422, check_id="C1", passed="yes")
        self.post("log_check", check_id="C1", passed=False)
        self.post("handoff", who="Supervisor", reason="Unsafe")
        self.post("close_work_order", 409)
        self.post("confirm_fix", 409, parts=[], steps_done=[1, 2, 3])

    def test_false_alarm(self):
        self.start()
        self.post("log_finding", finding="Clear", false_alarm=True)
        self.post("close_work_order")
        self.post("approve", 409)
