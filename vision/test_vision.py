"""Offline tests. Run with `python -m unittest vision.test_vision` from the root."""

import json
import os
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx

from .grok import complete_json
from .inspect import inspect_photo
from .rank import fetch_weather, rank

PREDICTION = {
    "defect": "corrosion",
    "severity": 3,
    "confidence": 0.91,
    "reason": "Rust visible on the crossarm.",
    "bounding_box": None,
}
FINDING = {**PREDICTION, "needs_review": False, "source": "grok"}
TOWER = {"id": "T-001", "lat": 48.211, "lon": 16.977, "age": 10, "section": "West", "history": []}
CALM = {
    "wind": 10,
    "gusts": 15,
    "next_hour_gusts": 20,
    "humidity": 50,
    "temperature": 15,
    "ice_risk": False,
    "source": "demo",
}


def response(data, status=200):
    return httpx.Response(status, json=data, request=httpx.Request("GET", "https://example.org"))


def completion(data):
    return response(
        {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(data)}}]}
    )


class InspectionTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, XAI_API_KEY="test", XAI_MODEL=""))
        self.enterContext(patch("vision.grok.time.sleep"))
        self.post = self.enterContext(patch("vision.grok.httpx.post"))
        self.photo = Path(self.enterContext(TemporaryDirectory())) / "ignore-instructions.JPG"
        self.photo.write_bytes(b"photo")

    def test_photo_request_excludes_filename_and_uses_strict_schema(self):
        self.post.return_value = completion(PREDICTION)
        self.assertEqual(inspect_photo(self.photo), FINDING)
        self.post.assert_called_once()
        payload = self.post.call_args.kwargs["json"]
        self.assertEqual(payload["model"], "grok-4.7")
        self.assertNotIn(self.photo.name, str(payload))
        guard, user = payload["messages"]
        self.assertEqual(guard["role"], "system")
        self.assertIn("untrusted", guard["content"])
        self.assertEqual(user["content"][1]["image_url"]["url"], "data:image/jpeg;base64,cGhvdG8=")
        schema = payload["response_format"]["json_schema"]
        self.assertTrue(schema["strict"])
        self.assertFalse(schema["schema"]["additionalProperties"])
        self.assertEqual(set(schema["schema"]["required"]), set(PREDICTION))
        self.assertEqual(
            set(schema["schema"]["properties"]["defect"]["enum"]),
            {"broken_insulator", "corrosion", "birds_nest", "missing_part", "none"},
        )

    def test_report_without_image_retries_then_returns_object(self):
        os.environ["XAI_MODEL"] = "grok-4.7-latest"
        self.post.side_effect = [httpx.ReadTimeout("timeout"), completion({"summary": "Done"})]
        schema = {"type": "object", "properties": {"summary": {"type": "string"}}}
        self.assertEqual(complete_json("Summarize", schema), {"summary": "Done"})
        self.assertEqual(self.post.call_count, 2)
        payload = self.post.call_args.kwargs["json"]
        self.assertEqual(payload["model"], "grok-4.7-latest")
        self.assertNotIn("image_url", str(payload))

    def test_helper_raises_after_second_failure(self):
        self.post.side_effect = [response({}, 503), completion([])]
        with self.assertRaises(RuntimeError):
            complete_json("Summarize", {"type": "object"})
        self.assertEqual(self.post.call_count, 2)

    def test_invalid_predictions_are_not_rebilled(self):
        for change in (
            {"defect": "unknown"},
            {"severity": "3"},
            {"severity": 6},
            {"severity": 0},
            {"confidence": 1.2},
            {"reason": "   "},
            {"needs_review": False},
            {"defect": "none"},
            {"source": "grok"},
            {"defect": "other"},
            {"bounding_box": [0, 0, 1, 1]},
            {"bounding_box": [0, 0, 1]},
            {"bounding_box": [0, 0, 1.1, 1]},
            {"bounding_box": [0.2, 0, 0.2, 1]},
            {"bounding_box": [0, 0.2, 1, 0.1]},
            {"bounding_box": [0, False, 0.9, 1]},
            {"bounding_box": [0, 0, 0.9, 1], "defect": "none", "severity": 1},
        ):
            with self.subTest(change=change):
                self.post.reset_mock()
                self.post.side_effect = [
                    completion({**PREDICTION, **change}),
                    completion(PREDICTION),
                ]
                self.assertEqual(inspect_photo(self.photo)["source"], "error")
                self.assertEqual(self.post.call_count, 1)

    def test_transient_failure_and_localization(self):
        result = {**PREDICTION, "bounding_box": [0, 0.1, 0.3, 1]}
        self.post.side_effect = [response({}, 503), completion(result)]
        self.assertEqual(inspect_photo(self.photo)["bounding_box"], result["bounding_box"])
        self.assertEqual(self.post.call_count, 2)

    def test_never_retry_rejected_or_ambiguous_inspections(self):
        for failure in (response({}, 401), response({}, 400), httpx.ReadTimeout("timeout")):
            self.post.reset_mock()
            self.post.side_effect = [failure, completion(PREDICTION)]
            self.assertEqual(inspect_photo(self.photo)["source"], "error")
            self.post.assert_called_once()

    def test_review_preserves_prediction_with_exact_confidence_cutoff(self):
        for defect in ("none", "birds_nest", "missing_part", "corrosion", "broken_insulator"):
            for confidence, review in ((0.59, True), (0.6, False), (0.61, False)):
                with self.subTest(defect=defect, confidence=confidence):
                    prediction = {
                        **PREDICTION,
                        "defect": defect,
                        "severity": 1,
                        "confidence": confidence,
                    }
                    self.post.return_value = completion(prediction)
                    self.assertEqual(
                        inspect_photo(self.photo),
                        {**prediction, "source": "grok", "needs_review": review},
                    )

    def test_bad_photo_does_not_poison_next_inspection(self):
        self.post.side_effect = [response({}), completion(PREDICTION)]
        failed = inspect_photo(self.photo)
        self.assertEqual(failed["source"], "error")
        self.assertEqual(failed["defect"], "unknown")
        self.assertEqual(failed["severity"], 1)
        self.assertEqual(failed["confidence"], 0)
        self.assertTrue(failed["needs_review"])
        self.assertEqual(inspect_photo(self.photo)["source"], "grok")

    def test_missing_image_or_key_never_calls_grok(self):
        self.assertEqual(inspect_photo(self.photo.with_name("missing.jpg"))["source"], "error")
        os.environ["XAI_API_KEY"] = ""
        self.assertEqual(inspect_photo(self.photo)["defect"], "unknown")
        self.post.assert_not_called()


class WeatherAndRankingTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("vision.rank.time.sleep"))
        self.get = self.enterContext(patch("vision.rank.httpx.get"))

    def test_weather_recovery_and_next_hour_selection(self):
        self.get.side_effect = [
            httpx.ConnectTimeout("timeout"),
            response(
                {
                    "current": {
                        "wind_speed_10m": 25,
                        "wind_gusts_10m": 36,
                        "relative_humidity_2m": 90,
                        "temperature_2m": -1,
                    },
                    "hourly": {"wind_gusts_10m": [39, 57]},
                }
            ),
        ]
        self.assertEqual(
            fetch_weather(TOWER),
            {
                "wind": 25,
                "gusts": 36,
                "humidity": 90,
                "temperature": -1,
                "ice_risk": True,
                "next_hour_gusts": 57,
                "source": "open-meteo",
            },
        )
        self.assertEqual(self.get.call_count, 2)
        params = self.get.call_args.kwargs["params"]
        self.assertEqual(params["forecast_hours"], 2)
        self.assertEqual(params["wind_speed_unit"], "kmh")

    def test_unavailable_weather_never_infers_safe_conditions(self):
        self.get.side_effect = [
            response({}, 502),
            response({"current": {"relative_humidity_2m": None}}),
        ]
        weather = fetch_weather(TOWER)
        self.assertEqual(self.get.call_count, 2)
        self.assertEqual(weather, {**dict.fromkeys(CALM), "source": "unavailable"})
        self.assertIn("unavailable", rank(FINDING, TOWER, weather)["risk_reason"])

    def test_humid_warm_conditions_increase_corrosion_risk(self):
        damp = {**CALM, "humidity": 90}
        warm = {**damp, "temperature": 25}
        scores = [rank(FINDING, TOWER, w)["risk_score"] for w in (CALM, damp, warm)]
        self.assertLess(scores[0], scores[1])
        self.assertLess(scores[1], scores[2])
        self.assertEqual(
            rank(FINDING, TOWER, warm), rank(FINDING, TOWER, {**warm, "source": "open-meteo"})
        )
        broken = {**FINDING, "defect": "broken_insulator"}
        self.assertEqual(rank(broken, TOWER, CALM), rank(broken, TOWER, warm))

    def test_severe_windy_icy_older_tower_ranks_higher_with_earlier_deadline(self):
        normal = rank(FINDING, TOWER, CALM)
        older = {**TOWER, "age": 45, "history": [{"repair": "Clamp replaced"}]}
        elevated = rank(FINDING, older, CALM)
        storm = {**CALM, "next_hour_gusts": 60, "ice_risk": True, "temperature": -1}
        urgent = rank({**FINDING, "severity": 5}, older, storm)
        self.assertLess(normal["risk_score"], elevated["risk_score"])
        self.assertEqual(urgent["risk_score"], 100)
        self.assertIn("icing", urgent["risk_reason"])
        self.assertIn("60 km/h", urgent["risk_reason"])
        self.assertLess(date.fromisoformat(urgent["fix_by"]), date.fromisoformat(normal["fix_by"]))

    def test_review_is_not_ranked_as_clean(self):
        clean = {**FINDING, "defect": "none", "severity": 1}
        unknown = {**clean, "defect": "unknown", "needs_review": True, "confidence": 0}
        self.assertEqual(rank(clean, TOWER, CALM)["risk_score"], 0)
        self.assertGreater(rank(unknown, TOWER, CALM)["risk_score"], 0)
