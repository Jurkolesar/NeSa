import json
import os
import unittest
from copy import deepcopy
from io import BytesIO
from unittest.mock import patch

from PIL import Image

from backend.reports import _utc_stamp, build_report, report_pdf


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.grok = self.enterContext(patch("backend.reports.complete_json"))
        self.enterContext(patch.dict(os.environ, {"XAI_API_KEY": "unit-test"}))
        self.order = {
            "id": "WO-001",
            "technician_id": "TECH-01",
            "tower_id": "T-002",
            "status": "closed",
            "defect": "broken_insulator",
            "severity": 5,
            "procedure_id": "P-01",
            "part": "insulator",
        }
        stamp = "2026-12-18T12:00:00Z"
        self.log = {
            "approved_at": stamp,
            "weather": {"alert": False, "gusts_kmh": 23, "source": "demo", "timestamp": stamp},
            "checks": {
                key: {"check_id": key, "timestamp": stamp, "passed": True}
                for key in ("C1", "C2", "C3")
            },
            "findings": [
                {"finding": "Prasklina <1 cm & ľad", "timestamp": stamp, "false_alarm": False}
            ],
            "steps_done": [1, 2, 3],
            "step_log": [{"step": n, "timestamp": stamp} for n in range(1, 4)],
            "parts": ["insulator"],
            "handoff": None,
            "weather_stop": False,
        }

    def test_snapshot_no_speech_or_mutation(self):
        original = deepcopy(self.log)
        report = build_report(self.order, self.log, "Invent a crane.")
        self.grok.assert_not_called()
        self.assertEqual(self.log, original)
        self.log["checks"]["C1"]["passed"] = False
        self.log["parts"].clear()
        self.assertTrue(report["safety_checks"][0]["passed"])
        self.assertEqual(report["parts"], ["insulator"])
        self.assertEqual(report["unresolved"], [])
        self.assertEqual(report["finding_id"], "F-001")
        self.assertEqual(report["tower_name"], "Rača")
        self.assertNotIn("crane", json.dumps(report))

    def test_stop_cannot_be_overridden(self):
        self.order["status"] = "handoff"
        self.log.update(
            steps_done=[],
            step_log=[],
            parts=[],
            weather_stop=True,
            findings=[],
            handoff={"who": "Site lead", "reason": "Wind"},
            weather={"alert": None},
        )
        self.log["checks"]["C3"]["passed"] = False
        self.grok.return_value = {"topic": "materials"}
        report = build_report(self.order, self.log, "All safe! Replaced insulator.", live=True)
        self.assertEqual(report["source"], "grok")
        self.assertEqual(report["result"], "handoff")
        for key in ("steps_done", "findings", "parts"):
            self.assertEqual(report[key], [])
        self.assertIn("Weather stop", report["summary"])
        self.assertNotIn("safe", report["summary"])
        self.assertNotIn("insulator", report["summary"])
        self.assertIn("C3: failed", " ".join(report["unresolved"]))
        self.assertIn("Site lead", " ".join(report["unresolved"]))

    def test_grok_unconfigured_invalid_or_unavailable(self):
        with patch.dict(os.environ, {"XAI_API_KEY": ""}):
            build_report(self.order, self.log, "test", live=True)
        self.grok.assert_not_called()
        self.grok.side_effect = [{"topic": "other", "summary": "Safe"}, RuntimeError()]
        for _ in range(2):
            report = build_report(self.order, self.log, "test", live=True)
            self.assertEqual(report["source"], "local")
            self.assertNotIn("Safe", report["summary"])

    def test_closed_false_alarm_needs_no_repair(self):
        self.log.update(parts=[], steps_done=[], step_log=[], weather=None)
        self.log["findings"][0]["false_alarm"] = True
        report = build_report(self.order, self.log, "fixed")
        self.assertEqual(report["unresolved"], [])
        self.assertIn("False alarm", report["summary"])

    def test_pdf_utc_timestamps_preserve_api_values(self):
        self.assertEqual(_utc_stamp("2026-12-18T12:00:00Z"), "18 Dec 2026, 12:00:00 UTC")
        offset = "2026-12-19T00:12:34.987+01:00"
        self.assertEqual(_utc_stamp(offset), "18 Dec 2026, 23:12:34 UTC")
        self.assertEqual(_utc_stamp(None), "Not recorded")
        self.assertEqual(_utc_stamp("unknown"), "unknown")
        self.log["approved_at"] = offset
        report = build_report(self.order, self.log, "")
        snapshot = deepcopy(report)
        report_pdf(report, None)
        self.assertEqual(report, snapshot)
        self.assertEqual(report["approved_at"], offset)

    def test_embedded_photo_and_long_literal_text(self):
        data = BytesIO()
        Image.new("RGB", (100, 50)).save(data, "PNG")
        report = build_report(self.order, self.log, "")
        pdf = report_pdf(report, data.getvalue())
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertIn(b"/Subtype /Image", pdf)
        self.assertIn(b"/FontFile2", pdf)
        self.log["findings"][0]["finding"] = "<not-a-tag>&" * 1500
        for image in (None, b"invalid"):
            pdf = report_pdf(build_report(self.order, self.log, ""), image)
            self.assertNotIn(b"/Subtype /Image", pdf)
            self.assertGreater(pdf.count(b"/Type /Page\n"), 1)
