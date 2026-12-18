"""Exercise real SDK request messages and JWT grants, without a remote provider."""

import json
import os
import secrets
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch

import jwt
from fastapi.testclient import TestClient

from backend.main import app
from backend.storage import Store


class CallsTest(unittest.TestCase):
    def setUp(self):
        self.secret = secrets.token_hex(32)
        self.enterContext(
            patch.dict(
                os.environ,
                OFFICE_USER="desk",
                OFFICE_API_KEY="desk-test",
                FIELD_API_KEY="field-test",
                VERCEL="",
                LIVEKIT_API_KEY="test-project",
                LIVEKIT_API_SECRET=self.secret,
                LIVEKIT_URL="https://internal.invalid",
                LIVEKIT_PUBLIC_URL="wss://public.invalid",
                XAI_API_KEY="",
                ELO_ALLOW_PAID="",
            )
        )
        self.store = Store(self.enterContext(TemporaryDirectory()), url="", demo=True)
        self.enterContext(patch.object(app.state, "store", self.store))
        self.office = TestClient(app)
        self.office.auth = ("desk", "desk-test")
        self.field = TestClient(app, headers={"Authorization": "Bearer field-test"})
        client = self.enterContext(patch("backend.calls.api.LiveKitAPI")).return_value
        self.provider = client.__aenter__.return_value
        self.room = self.provider.room.create_room = AsyncMock()
        self.dispatch = self.provider.agent_dispatch.create_dispatch = AsyncMock()
        self.provider.room.delete_room = AsyncMock()
        self.ref = {"work_order_id": "WO-001"}

    def worker(self, person):
        r = self.office.post("/worker_access", json={"person_id": person}).raise_for_status()
        return TestClient(app, headers={"Authorization": "Worker " + r.json()["token"]})

    def test_manager_call_and_token(self):
        result = self.office.post("/calls", json={"kind": "manager"}).raise_for_status().json()
        self.assertEqual(result["person_id"], "MANAGER")
        self.assertEqual(self.dispatch.await_args.args[0].agent_name, "manager")
        url = "/call_token?call_id=" + result["call_id"]
        self.assertEqual(self.worker("TECH-01").get(url).status_code, 403)
        self.assertEqual(self.field.get(url).status_code, 403)
        response = self.office.get(url).raise_for_status()
        self.assertNotIn("internal.invalid", response.text)
        self.assertNotIn(self.secret, response.text)
        claims = jwt.decode(response.json()["token"], self.secret, algorithms=["HS256"])
        self.assertEqual(claims["video"]["room"], result["room"])
        self.assertEqual(claims["video"]["canPublishSources"], ["microphone"])
        self.assertFalse(claims["video"].get("roomAdmin"))
        self.assertLessEqual(claims["exp"] - claims["nbf"], 91)
        with self.store.edit() as state:
            state["live_calls"][result["call_id"]]["expires_at"] = "2000-01-01T00:00:00Z"
        self.assertEqual(self.office.get(url).status_code, 410)

    def test_worker_scope_and_dispatch(self):
        a, b = self.worker("TECH-01"), self.worker("TECH-02")
        body = {**self.ref, "person_id": "TECH-01", "kind": "dispatch"}
        self.assertEqual(self.field.post("/calls", json=body).status_code, 409)
        self.office.post("/approve", json=self.ref).raise_for_status()
        headers = {"Idempotency-Key": "first"}
        first = self.field.post("/calls", json=body, headers=headers).raise_for_status().json()
        self.assertEqual(first, self.field.post("/calls", json=body, headers=headers).json())
        self.assertEqual(
            self.field.post(
                "/calls", json={**body, "person_id": "TECH-02"}, headers=headers
            ).status_code,
            409,
        )
        self.dispatch.assert_awaited_once()
        job = self.dispatch.await_args.args[0]
        self.assertEqual(job.agent_name, "dispatcher")
        self.assertEqual(job.room, self.room.await_args.args[0].name)
        self.assertEqual(json.loads(job.metadata), {**body, "call_id": first["call_id"]})
        self.assertEqual(self.room.await_args.args[0].metadata, job.metadata)
        url = "/call_token?call_id=" + first["call_id"]
        self.assertEqual(b.get(url).status_code, 403)
        self.assertEqual(self.office.get(url).status_code, 403)
        grant = jwt.decode(
            a.get(url).raise_for_status().json()["token"], self.secret, algorithms=["HS256"]
        )
        self.assertEqual(grant["sub"], "TECH-01")
        self.assertIn("camera", grant["video"]["canPublishSources"])
        stream = a.get("/events?once=true").text
        self.assertIn("incoming_call", stream)
        self.assertNotIn("approve", stream)
        self.assertNotIn(first["call_id"], b.get("/events?once=true").text)
        self.assertEqual(a.get("/dashboard").status_code, 403)
        self.assertEqual(a.post("/approve", json=self.ref).status_code, 403)
        self.assertEqual(
            self.field.post("/worker_access", json={"person_id": "TECH-01"}).status_code, 403
        )
        self.worker("TECH-01")
        self.assertEqual(a.get(url).status_code, 401)
        self.assertEqual(set(self.field.get("/dashboard").json()), {"findings", "towers", "orders"})
        self.field.post(
            "/dispatch", json={**self.ref, "technician_id": "TECH-01", "accepted": True}
        ).raise_for_status()
        self.office.post("/calls", json={**body, "kind": "field"}).raise_for_status()
        self.assertEqual(self.dispatch.await_args.args[0].agent_name, "field")

    def test_no_false_ring_or_provider_errors_disclosed(self):
        with patch.dict(os.environ, LIVEKIT_API_SECRET=""):
            self.assertEqual(self.office.post("/calls", json={"kind": "manager"}).status_code, 503)
        self.dispatch.side_effect = RuntimeError(self.secret)
        result = self.office.post("/calls", json={"kind": "manager"})
        self.assertEqual(result.status_code, 502)
        self.assertNotIn(self.secret, result.text)
        self.provider.room.delete_room.assert_awaited_once()
        self.assertNotIn("incoming_call", self.office.get("/events?once=true").text)
        self.assertNotIn(self.secret, str(self.store.read()))

    def test_office_proposal_to_dispatch(self):
        body = {**self.ref, "technician_id": "TECH-02"}
        proposal = self.field.post("/propose_assignment", json=body).raise_for_status().json()
        ref = {"proposal_id": proposal["proposal_id"]}
        self.assertEqual(self.field.post("/approve_assignment", json=ref).status_code, 403)
        self.assertNotIn("proposals", self.field.get("/dashboard").json())
        self.assertEqual(self.office.get("/dashboard").json()["proposals"], [proposal])
        self.office.post("/approve_assignment", json=ref).raise_for_status()
        call = {**self.ref, "kind": "dispatch", "person_id": "TECH-02"}
        wrong = self.field.post("/calls", json={**call, "person_id": "TECH-01"})
        self.assertEqual(wrong.status_code, 409)
        created = self.office.post("/calls", json=call).raise_for_status().json()
        saved = self.office.get("/dashboard").json()["proposals"][0]
        self.assertEqual(saved["call_id"], created["call_id"])
        self.assertEqual(saved["status"], "approved")
        self.dispatch.assert_awaited_once()
        fallback = {**self.ref, "technician_id": "TECH-01", "accepted": True}
        self.assertEqual(self.field.post("/dispatch", json=fallback).status_code, 409)
        declined = self.field.post("/dispatch", json={**body, "accepted": False}).raise_for_status()
        self.assertEqual(declined.json()["next_technician_id"], "TECH-01")
        self.assertEqual(self.dispatch.await_count, 2)
        self.assertEqual(json.loads(self.dispatch.await_args.args[0].metadata)["person_id"], "TECH-01")
        self.field.post("/dispatch", json=fallback).raise_for_status()

    def test_approval_rings_assigned_technician_and_decline_rings_eva(self):
        result = self.office.post("/approve", json=self.ref).raise_for_status().json()
        self.assertEqual(result["technician_id"], "TECH-01")
        self.assertEqual(result["call_id"], json.loads(self.dispatch.await_args.args[0].metadata)["call_id"])
        self.assertEqual(self.dispatch.await_args.args[0].agent_name, "dispatcher")
        declined = self.field.post(
            "/dispatch",
            json={**self.ref, "technician_id": "TECH-01", "accepted": False, "reason": "Busy"},
        ).raise_for_status()
        self.assertEqual(declined.json()["next_technician_id"], "TECH-02")
        self.assertEqual(self.dispatch.await_count, 2)
        meta = json.loads(self.dispatch.await_args.args[0].metadata)
        self.assertEqual(meta["person_id"], "TECH-02")
        self.assertEqual(meta["kind"], "dispatch")
        self.assertEqual(meta["work_order_id"], "WO-001")

    @patch("backend.forecast.fetch_forecast")
    def test_watch_calls_once_per_adverse_period(self, fetch):
        fetch.return_value = {"tower_id": "T-001", "alert": True}
        self.assertTrue(
            self.office.get("/weather_forecast/T-001").raise_for_status().json()["alert"]
        )
        with patch(
            "backend.field.half_hour", return_value={"warning": None, "source": "open-meteo"}
        ):
            self.assertIsNone(
                self.field.get("/weather_forecast/T-001").raise_for_status().json()["warning"]
            )
        self.assertEqual(self.field.post("/weather_watch", json=self.ref).status_code, 403)
        self.office.post("/approve", json=self.ref).raise_for_status()
        self.assertEqual(self.office.post("/weather_watch", json=self.ref).status_code, 409)
        self.field.post(
            "/dispatch", json={**self.ref, "accepted": True, "technician_id": "TECH-01"}
        ).raise_for_status()
        for alert in (True, True, None, True, False, True):
            fetch.return_value["alert"] = alert
            self.office.post("/weather_watch", json=self.ref).raise_for_status()
        self.assertEqual(self.dispatch.await_count, 3)
        job = self.dispatch.await_args.args[0]
        self.assertEqual(job.agent_name, "field")
        self.assertEqual(json.loads(job.metadata)["kind"], "weather")
        self.assertEqual(json.loads(job.metadata)["person_id"], "TECH-01")

    def test_legacy_ring_reaches_the_same_scoped_worker(self):
        worker = self.worker("TECH-01")
        self.office.post("/approve", json=self.ref).raise_for_status()
        body = {**self.ref, "kind": "dispatch", "person_id": "TECH-01", "reason": "Briefing"}
        ring = self.office.post("/ring", json=body).raise_for_status().json()
        self.assertEqual(self.office.get("/ringing?person=TECH-01").json()["call"], ring)
        self.assertIn(ring["id"], worker.get("/events?once=true").text)
        self.assertEqual(self.field.post("/ring", json=body).status_code, 403)
        reply = {"call_id": ring["id"], "accept": True}
        res = self.office.post("/answer", json=reply).raise_for_status().json()
        self.assertEqual(res["url"], "wss://public.invalid")
        self.assertEqual(self.office.post("/answer", json=reply).status_code, 409)
        self.assertIsNone(self.office.get("/ringing?person=TECH-01").json()["call"])
        self.dispatch.assert_awaited_once()

    def test_watchdog_and_dashboard_share_one_weather_ring(self):
        worker = self.worker("TECH-01")
        self.office.post("/approve", json=self.ref).raise_for_status()
        self.field.post(
            "/dispatch", json={**self.ref, "accepted": True, "technician_id": "TECH-01"}
        ).raise_for_status()
        for check in ("C1", "C2", "C3"):
            self.field.post(
                "/log_check", json={**self.ref, "check_id": check, "passed": True}
            ).raise_for_status()
        body = {**self.ref, "kind": "weather", "person_id": "TECH-01", "reason": "Strong gusts"}
        result = self.field.post("/calls", json=body).raise_for_status().json()
        self.assertEqual(result["calls"][0]["status"], "requested")
        with patch("backend.forecast.fetch_forecast", return_value={"alert": True}):
            self.office.post("/weather_watch", json=self.ref).raise_for_status()
        self.assertEqual(self.room.await_count, 2)
        self.assertEqual(self.dispatch.await_count, 1)
        self.assertEqual(self.dispatch.await_args.args[0].agent_name, "dispatcher")
        self.assertIn("weather-WO-001", worker.get("/events?once=true").text)
        self.assertEqual(
            json.loads(self.room.await_args.args[0].metadata)["reason"], "Strong gusts"
        )

    def test_worker_closeup_persists_into_report_and_pdf(self):
        from backend.test_closeups import image

        self.office.post("/approve", json=self.ref).raise_for_status()
        self.field.post(
            "/dispatch", json={**self.ref, "technician_id": "TECH-01", "accepted": True}
        ).raise_for_status()
        call = (
            self.office.post("/calls", json={**self.ref, "kind": "field", "person_id": "TECH-01"})
            .raise_for_status()
            .json()
        )
        body = {**self.ref, "image": image(), "call_id": call["call_id"]}
        a = self.worker("TECH-01")
        self.assertEqual(self.worker("TECH-02").post("/closeup", json=body).status_code, 403)
        self.assertEqual(a.post("/closeup", json=body).status_code, 503)
        prediction = {
            "observation": "broken_insulator",
            "confidence": 0.9,
            "recommended_step": 1,
            "needs_review": False,
        }
        with (
            patch.dict(os.environ, ELO_ALLOW_PAID="1", XAI_API_KEY="test"),
            patch("backend.closeups.complete_json", return_value=prediction),
        ):
            evidence = a.post("/closeup", json=body).raise_for_status().json()
        report = (
            self.field.post("/call_transcript", json={**self.ref, "transcript": "Inspection"})
            .raise_for_status()
            .json()
        )
        self.assertEqual(report["closeups"], [evidence])
        self.assertEqual(report["steps_done"], [])
        self.assertNotIn("closeups", self.field.get("/dashboard").json())
        self.assertEqual(self.office.get("/dashboard").json()["closeups"], [evidence])
        pdf = self.office.get("/reports/WO-001.pdf").raise_for_status().content
        self.assertGreaterEqual(pdf.count(b"/Subtype /Image"), 2)

    def test_only_new_grok_defects_notify_once_after_batch(self):
        from backend.test_closeups import image
        from vision.test_vision import FINDING

        body = {
            "tower_id": "T-001",
            "images": [{"name": "a.jpg", "data": image()}, {"name": "b.png", "data": image("PNG")}],
        }
        self.office.post("/pipeline", json=body).raise_for_status()
        self.dispatch.assert_not_awaited()
        with (
            patch.dict(os.environ, XAI_API_KEY="test", ELO_ALLOW_PAID="1"),
            patch("backend.pipeline.inspect_photo", return_value=FINDING),
        ):
            for _ in range(2):
                self.office.post("/pipeline", json={**body, "live": True}).raise_for_status()
        self.dispatch.assert_awaited_once()
        self.assertEqual(self.dispatch.await_args.args[0].agent_name, "manager")
        state = self.store.read()
        self.assertEqual(len(state["findings"]), 32)
        events = [e["type"] for e in state["events"]]
        self.assertEqual(events[events.index("incoming_call") - 1], "pipeline")
        with patch.dict(os.environ, LIVEKIT_API_KEY=""):
            self.office.post("/pipeline", json={**body, "tower_id": "T-002"}).raise_for_status()
        state = self.store.read()
        self.assertIsNone(state["job"])
        self.assertEqual(state["events"][-1]["type"], "fallback")
        self.assertEqual(len(state["findings"]), 34)

    def test_weather_call_after_completed_field_report_does_not_reopen_work(self):
        def tool(path, **fields):
            return (
                self.field.post("/" + path, json={**self.ref, **fields}).raise_for_status().json()
            )

        proposal = tool("propose_assignment", technician_id="TECH-01")
        self.office.post(
            "/approve_assignment", json={"proposal_id": proposal["proposal_id"]}
        ).raise_for_status()
        tool("calls", kind="dispatch", person_id="TECH-01")
        tool("dispatch", accepted=True, technician_id="TECH-01")
        tool("calls", kind="field", person_id="TECH-01")
        for check in ("C1", "C2", "C3"):
            tool("log_check", check_id=check, passed=True)
        tool("log_finding", finding="Cracked disc", false_alarm=False)
        with patch(
            "backend.field.fetch_weather", return_value={"next_hour_gusts": 15, "source": "test"}
        ):
            for step in (1, 2, 3):
                self.field.get("/weather_alert/T-001").raise_for_status()
                tool("log_step", step=step)
        tool("confirm_fix", parts=["insulator"], steps_done=[1, 2, 3])
        tool("close_work_order")
        report = tool("call_transcript", transcript="Completed")
        self.assertEqual(report["result"], "closed")
        with patch("backend.forecast.fetch_forecast", return_value={"alert": True}):
            self.office.post("/weather_watch", json=self.ref).raise_for_status()
        state = self.store.read()
        self.assertEqual(state["events"][-1]["kind"], "weather")
        self.assertEqual(state["orders"]["WO-001"]["status"], "closed")
        self.assertEqual(state["logs"]["WO-001"]["report"], report)
        with self.store.edit() as state:
            state["logs"]["WO-001"]["report"]["generated_at"] = "2000-01-01T00:00:00Z"
        self.assertEqual(self.office.post("/weather_watch", json=self.ref).status_code, 409)
