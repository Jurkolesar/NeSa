"""Offline operational pipeline tests, independent of storage initialization."""

import base64
import os
import unittest
from contextlib import nullcontext
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from backend import jobs, pipeline, storage
from scripts import run_pipeline as cli
from vision.test_vision import PREDICTION, completion


def upload(color):
    data = BytesIO()
    Image.new("RGB", (5, 5), color).save(data, "PNG")
    return {"name": "T-999.png", "data": base64.b64encode(data.getvalue()).decode()}


class OperationalTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, XAI_API_KEY="test", ELO_ALLOW_PAID="1"))
        self.post = self.enterContext(
            patch("vision.grok.httpx.post", return_value=completion(PREDICTION))
        )
        self.weather = self.enterContext(
            patch.object(pipeline, "fetch_weather", return_value={"source": "unavailable"})
        )
        self.tower = {"id": "West_44", "lat": 50.1, "lon": 17.2, "age": None, "history": []}
        self.state = storage.Workspace(
            operational=True,
            towers={"West_44": self.tower},
            job=None,
            orders={},
            findings=[],
            sequence=0,
            events=[],
            reviews={},
        )
        self.assets = {}
        self.store = unittest.mock.Mock(
            demo=False,
            url="memory",
            read=lambda: self.state,
            edit=lambda: nullcontext(self.state),
            get=self.assets.get,
            put=self.assets.setdefault,
        )
        app = FastAPI()
        app.state.store = self.store
        app.post("/pipeline")(jobs.pipeline)
        self.client = TestClient(app)

    def submit(self, status=200, **body):
        result = self.client.post("/pipeline", json=body)
        self.assertEqual(result.status_code, status, result.text)

    def test_requires_registered_tower_and_bounded_photos(self):
        self.submit(422, images=[upload("red")])
        self.submit(422, tower_id="West_44")
        self.submit(422, sample=True, tower_id="West_44")
        self.submit(404, tower_id="T-001", images=[upload("red")])
        oversized = {"name": "photo.png", "data": "AAAA" * (jobs.MAX_BATCH_BYTES // 3 + 1)}
        self.submit(413, tower_id="West_44", images=[oversized])
        self.assertFalse(self.state["findings"])
        self.weather.assert_not_called()
        self.post.assert_not_called()

    def test_repeat_upload_preserves_active_order_and_prior_reviews(self):
        red, blue = upload("red"), upload("blue")
        self.submit(tower_id="West_44", images=[red, red], live=True)
        self.weather.assert_called_once_with(self.tower)
        (order,) = self.state["orders"].values()
        self.assertEqual(order["tower_id"], "West_44")
        self.assertIsNone(order["technician_id"])
        order.update(status="approved", technician_id="crew-A")
        self.submit(tower_id="West_44", images=[blue, dict(red, name="other.png")])
        first, second = self.state["findings"]
        self.assertEqual(first["source"], "grok")
        self.assertTrue(second["needs_review"])
        self.assertEqual(second["source"], "error")
        second.update(needs_review=False, defect="none")
        self.submit(tower_id="West_44", images=[blue], live=True)
        self.assertEqual(self.state["findings"], [first, second])
        self.assertEqual(self.state["orders"][order["id"]]["status"], "approved")
        self.assertEqual(self.state["orders"][order["id"]]["technician_id"], "crew-A")
        self.post.assert_called_once()

    def test_cli_publishes_only_real_images_and_registered_towers(self):
        with patch.object(storage, "store", self.store), TemporaryDirectory() as tmp:
            with self.assertRaises(SystemExit):
                cli.publish(pipeline.SAMPLES, "West_44", False)
            folder = Path(tmp)
            (folder / "T-001.png").write_bytes(base64.b64decode(upload("orange")["data"]))
            with self.assertRaises(SystemExit):
                cli.publish(folder, "T-001", False)
            rows, orders = cli.publish(folder, "West_44", True)
            self.assertEqual(rows[0]["tower_id"], "West_44")
            self.assertIsNone(next(iter(orders.values()))["technician_id"])
