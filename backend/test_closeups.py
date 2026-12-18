"""Isolated close-up API checks. No provider, application credentials or production DB."""

import base64
import os
import unittest
from datetime import UTC, datetime, timedelta
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from backend.closeups import router
from backend.field import log_for
from backend.reports import build_report, report_pdf
from backend.storage import Store, now
from backend.workflow import PROCEDURES


def image(fmt="JPEG"):
    stream = BytesIO()
    Image.new("RGB", (64, 48), "green").save(stream, fmt)
    return base64.b64encode(stream.getvalue()).decode()


class CloseupTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            patch.dict(
                os.environ, VERCEL="", DATABASE_URL="", XAI_API_KEY="test", ELO_ALLOW_PAID="1"
            )
        )
        self.vision = self.enterContext(patch("backend.closeups.complete_json"))
        self.prediction = {
            "observation": "broken_insulator",
            "confidence": 0.94,
            "recommended_step": 1,
            "needs_review": False,
        }
        self.vision.return_value = self.prediction
        self.folder = self.enterContext(TemporaryDirectory())
        app = FastAPI()
        app.include_router(router)
        self.db = app.state.store = Store(self.folder, url="", demo=True)
        self.body = {"work_order_id": "WO-001", "image": image()}
        with self.db.edit() as state:
            order = state["orders"]["WO-001"]
            order.update(status="approved", technician_id="TECH-01")
            log_for(state, "WO-001")["approved_at"] = now()
            state["live_calls"] = {
                "room": {
                    "person_id": "TECH-01",
                    "kind": "field",
                    "work_order_id": "WO-001",
                    "status": "ringing",
                    "expires_at": (datetime.now(UTC) - timedelta(minutes=5)).isoformat(),
                }
            }

        @app.middleware("http")
        async def roles(request, call_next):
            request.state.worker = request.headers.get("test-worker")
            request.state.field = "test-field" in request.headers
            return await call_next(request)

        self.office = TestClient(app)
        self.field = TestClient(app, headers={"test-field": "1"})
        self.worker = TestClient(app, headers={"test-worker": "TECH-01"})

    def test_only_active_scoped_workers(self):
        body = {**self.body, "call_id": "room"}
        self.assertEqual(self.office.post("/closeup", json=body).status_code, 403)
        self.assertEqual(self.worker.post("/closeup", json=self.body).status_code, 403)
        for key, value in (
            ("person_id", "TECH-02"),
            ("kind", "dispatch"),
            ("work_order_id", "WO-002"),
            ("status", "cancelled"),
            ("expires_at", "2000-01-01T00:00:00Z"),
        ):
            with self.db.edit() as state:
                previous = state["live_calls"]["room"][key]
                state["live_calls"]["room"][key] = value
            self.assertEqual(self.worker.post("/closeup", json=body).status_code, 403)
            with self.db.edit() as state:
                state["live_calls"]["room"][key] = previous
        self.vision.assert_not_called()
        self.worker.post("/closeup", json=body).raise_for_status()

    def test_agent_diagnostic_never_stores_or_advances(self):
        with self.db.edit() as state:
            state["orders"]["WO-001"]["status"] = "pending"
            state["logs"]["WO-001"]["approved_at"] = None
        body = {"work_order_id": "WO-001", "image_base64": self.body["image"]}
        snapshot = self.db.read()
        prediction = {
            "source": "grok",
            "defect": "broken_insulator",
            "reason": "Crack at the pin",
            "confidence": 0.91,
            "needs_review": False,
        }
        with (
            patch.object(self.db, "put") as save,
            patch("vision.inspect.inspect_photo", return_value=prediction) as inspect,
        ):
            with patch("backend.access.paid_enabled", return_value=False):
                result = self.field.post("/closeup", json=body).raise_for_status().json()
                self.assertFalse(result["safe_to_proceed"])
                self.assertIn("Frame received", result["localization"])
                inspect.assert_not_called()
            result = self.field.post("/closeup", json=body).raise_for_status().json()
            self.assertTrue(result["safe_to_proceed"])
            self.assertIn("broken_insulator", result["comparison"])
            prediction["defect"] = "corrosion"
            self.assertFalse(self.field.post("/closeup", json=body).json()["safe_to_proceed"])
            save.assert_not_called()
        self.assertEqual(snapshot, self.db.read())
        self.vision.assert_not_called()

    def test_agent_approved_shares_evidence_with_worker(self):
        body = {"work_order_id": "WO-001", "image_base64": self.body["image"]}
        self.assertEqual(self.worker.post("/closeup", json=body).status_code, 403)
        self.assertEqual(
            self.field.post("/closeup", json={**body, "image_base64": image("PNG")}).status_code,
            422,
        )
        with patch("vision.inspect.inspect_photo") as inspect:
            result = self.field.post("/closeup", json=body).raise_for_status().json()
            inspect.assert_not_called()
        self.assertTrue(result["safe_to_proceed"])
        self.assertEqual(result["what_to_do"], PROCEDURES["P-01"])
        row = (
            self.worker.post("/closeup", json={**self.body, "call_id": "room"})
            .raise_for_status()
            .json()
        )
        self.assertEqual(self.field.post("/closeup", json=body).json(), result)
        self.vision.assert_called_once()
        self.assertEqual(self.db.read()["logs"]["WO-001"]["closeups"], [row])
        self.assertEqual(
            self.db.get("closeup:" + row["closeup_id"]), base64.b64decode(body["image_base64"])
        )

    def test_evidence_and_retry_no_work_mutation(self):
        original = self.db.read()["orders"]["WO-001"]
        headers = {"Idempotency-Key": "retry"}
        row = self.field.post("/closeup", json=self.body, headers=headers).raise_for_status().json()
        for retry in (headers, {}):
            self.assertEqual(self.field.post("/closeup", json=self.body, headers=retry).json(), row)
        changed = {**self.body, "image": image("PNG")}
        self.assertEqual(
            self.field.post("/closeup", json=changed, headers=headers).status_code, 409
        )
        self.vision.assert_called_once()
        prompt = self.vision.call_args.args[0]
        self.assertIn(original["defect"], prompt)
        self.assertIn(PROCEDURES[original["procedure_id"]][0], prompt)
        self.assertTrue(row["confirms_defect"])
        self.assertEqual(row["recommended_step"], 1)
        cid = row["closeup_id"]
        url = f"/closeups/{cid}"
        self.assertEqual(self.worker.get(url).status_code, 403)
        self.assertEqual(self.field.get(url).status_code, 403)
        stored = self.office.get(url).raise_for_status()
        self.assertEqual(stored.headers["content-type"], "image/jpeg")
        self.assertEqual(stored.content, base64.b64decode(self.body["image"]))
        state = Store(self.folder, url="", demo=True).read()
        self.assertEqual(state["orders"]["WO-001"], original)
        log = state["logs"]["WO-001"]
        self.assertEqual(log["steps_done"], [])
        self.assertEqual(log["checks"], {})
        self.assertEqual(log["findings"], [])
        report = build_report(original, log, "All done", state=state)
        self.assertEqual(report["closeups"], [row])
        self.assertEqual(report["result"], "approved")
        pdf = report_pdf(report, None, {cid: stored.content})
        self.assertIn(b"/Subtype /Image", pdf)

    def test_opt_in_input_and_order_gates(self):
        with patch.dict(os.environ, ELO_ALLOW_PAID=""):
            self.assertEqual(self.field.post("/closeup", json=self.body).status_code, 503)
        for invalid, status in (("!!", 422), ("bm90YXBob3Rv", 422), ("A" * 4_194_305, 413)):
            response = self.field.post("/closeup", json={**self.body, "image": invalid})
            self.assertEqual(response.status_code, status)
        for status in ("pending", "handoff", "fixed", "closed"):
            with self.db.edit() as state:
                state["orders"]["WO-001"]["status"] = status
            self.assertEqual(self.field.post("/closeup", json=self.body).status_code, 409)
        self.vision.assert_not_called()

    def test_invalid_output_releases_claim_and_uncertainty_suppresses_step(self):
        for bad in ({"confidence": 1.5}, {"observation": "switch now"}, {"recommended_step": 4}):
            self.vision.return_value = {**self.prediction, **bad}
            self.assertEqual(self.field.post("/closeup", json=self.body).status_code, 502)
        self.assertNotIn("closeups", self.db.read()["logs"]["WO-001"])
        self.vision.return_value = {**self.prediction, "confidence": 0.3}
        row = self.field.post("/closeup", json=self.body).raise_for_status().json()
        self.assertTrue(row["needs_review"])
        self.assertIsNone(row["confirms_defect"])
        self.assertIsNone(row["recommended_step"])

    def test_no_double_billing_and_recheck_stop_during_inference(self):
        def during_inference(*args, **kwargs):
            self.assertEqual(self.field.post("/closeup", json=self.body).status_code, 409)
            with self.db.edit() as state:
                state["logs"]["WO-001"]["weather_stop"] = True
            return self.prediction

        self.vision.side_effect = during_inference
        with patch.object(self.db, "put") as save:
            self.assertEqual(self.field.post("/closeup", json=self.body).status_code, 409)
            save.assert_not_called()
        self.vision.assert_called_once()
        self.assertNotIn("closeups", self.db.read()["logs"]["WO-001"])

    def test_mismatch_and_skip_never_recommend_work(self):
        self.vision.return_value = {**self.prediction, "recommended_step": 3}
        row = self.field.post("/closeup", json=self.body).raise_for_status().json()
        self.assertIsNone(row["recommended_step"])
        self.vision.return_value = {**self.prediction, "observation": "corrosion"}
        body = {**self.body, "image": image("PNG")}
        row = self.field.post("/closeup", json=body).raise_for_status().json()
        self.assertFalse(row["confirms_defect"])
        self.assertIsNone(row["recommended_step"])
        self.assertTrue(row["needs_review"])
        state = self.db.read()
        report = build_report(state["orders"]["WO-001"], state["logs"]["WO-001"], "", state=state)
        self.assertIn("Close-up 2: human review required.", report["unresolved"])
