"""Offline checks for the read-only weather advisory router."""

import json
import unittest
from copy import deepcopy
from datetime import UTC, datetime
from unittest.mock import Mock, patch

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.forecast import router

START = int(datetime(2026, 12, 18, 23, 45, tzinfo=UTC).timestamp())
TOWER = {"id": "North", "lat": 48.2, "lon": 17.1}


def readings():
    return {
        "utc_offset_seconds": 0,
        "minutely_15_units": {"time": "unixtime", "wind_gusts_10m": "km/h", "precipitation": "mm"},
        "minutely_15": {
            "time": [START, START + 900, START + 1800],
            "wind_gusts_10m": [70.0, 50, 10],
            "precipitation": [1, 0, 0],
        },
    }


class ForecastTest(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(router)
        self.state = {
            "operational": True,
            "towers": {"North": TOWER.copy()},
            "logs": {"WO-001": {"weather_stop": True}},
        }
        app.state.store = Mock(spec=["read"])
        app.state.store.read.return_value = self.state
        self.client = self.enterContext(TestClient(app))
        self.clock = self.enterContext(patch("backend.forecast.time", return_value=START + 731))
        self.get = self.enterContext(patch("backend.forecast.httpx.get"))

    def forecast(self, data, tower_id="North", status=200):
        self.get.return_value = httpx.Response(
            status, content=json.dumps(data), request=httpx.Request("GET", "https://example.org")
        )
        return self.client.get(f"/weather_forecast/{tower_id}").raise_for_status().json()

    def unavailable(self, data, status=200):
        self.assertEqual(
            self.forecast(data, status=status),
            {"tower_id": "North", "alert": None, "source": "unavailable", "forecast": []},
        )

    def test_next_two_utc_marks_only_even_at_midnight(self):
        before = deepcopy(self.state)
        for now in (START, START + 899.99):
            with self.subTest(now=now):
                self.clock.return_value = now
                self.assertEqual(
                    self.forecast(readings()),
                    {
                        "tower_id": "North",
                        "source": "open-meteo",
                        "alert": False,
                        "forecast": [
                            {
                                "time": "2026-12-19T00:00:00Z",
                                "wind_gusts_10m": 50,
                                "precipitation": 0,
                            },
                            {
                                "time": "2026-12-19T00:15:00Z",
                                "wind_gusts_10m": 10,
                                "precipitation": 0,
                            },
                        ],
                    },
                )
        self.assertEqual(self.state, before)
        params = self.get.call_args.kwargs["params"]
        self.assertEqual((params["latitude"], params["longitude"]), (48.2, 17.1))
        self.assertEqual(params["minutely_15"], "wind_gusts_10m,precipitation")
        self.assertEqual(params["forecast_minutely_15"], 3)
        self.assertEqual(params["timeformat"], "unixtime")

    def test_wind_or_rain_in_either_interval_is_advisory_only(self):
        before = deepcopy(self.state)
        for name, value in (("wind_gusts_10m", 50.01), ("precipitation", 0.01)):
            for i in (1, 2):
                data = readings()
                data["minutely_15"][name][i] = value
                self.assertIs(self.forecast(data)["alert"], True)
        self.assertEqual(self.state, before)

    def test_operational_towers_never_fall_back_to_demo(self):
        self.assertEqual(self.client.get("/weather_forecast/T-001").status_code, 404)
        self.get.assert_not_called()
        self.state.clear()
        self.assertEqual(self.forecast(readings(), "T-001")["tower_id"], "T-001")
        self.assertEqual(self.get.call_args.kwargs["params"]["latitude"], 48.211)

    def test_stale_shifted_duplicate_or_missing_marks(self):
        for delta in (-900, 1, 900):
            data = readings()
            data["minutely_15"]["time"] = [t + delta for t in data["minutely_15"]["time"]]
            self.unavailable(data)
        for stamp in (START + 900, START + 2700, None, str(START + 1800)):
            data = readings()
            data["minutely_15"]["time"][2] = stamp
            self.unavailable(data)

    def test_wrong_units_or_offset(self):
        for key, unit in (("time", "iso8601"), ("wind_gusts_10m", "mph"), ("precipitation", "in")):
            data = readings()
            data["minutely_15_units"][key] = unit
            self.unavailable(data)
        self.unavailable({**readings(), "utc_offset_seconds": 3600})

    def test_incomplete_or_invalid_series_never_emit_partial_data(self):
        for key in readings()["minutely_15"]:
            data = readings()
            data["minutely_15"][key].pop()
            self.unavailable(data)
        for key in ("wind_gusts_10m", "precipitation"):
            for value in (None, -1, False, "0", float("nan"), float("inf")):
                with self.subTest(key=key, value=value):
                    data = readings()
                    data["minutely_15"][key][2] = value
                    self.unavailable(data)

    def test_provider_failure_is_not_an_all_clear(self):
        self.unavailable({})
        self.unavailable(readings(), status=503)
        self.get.side_effect = httpx.ReadTimeout("timeout")
        self.unavailable(None)
