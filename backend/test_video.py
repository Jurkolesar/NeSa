"""Exercise actual decoding, with mocked providers and isolated SQLite stores."""

import base64
import os
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import jobs, video
from backend.main import app
from backend.storage import Store
from vision.test_vision import FINDING


class VideoTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(
            os.environ, VERCEL="", DATABASE_URL="", OFFICE_API_KEY="desk", FIELD_API_KEY="crew",
            ELO_ALLOW_PAID="", XAI_API_KEY="", LIVEKIT_API_KEY="", LIVEKIT_API_SECRET="",
        ))
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(app.state, "store", Store(self.folder, url="", demo=True)))
        self.inspect = self.enterContext(patch("backend.pipeline.inspect_photo", return_value=FINDING))
        self.enterContext(patch("backend.pipeline.fetch_weather", return_value={"source": "unavailable"}))
        self.client = TestClient(app)
        self.client.auth = ("office", "desk")

    def clip(self, duration, extension="mp4"):
        path = self.folder / ("flight." + extension)
        subprocess.run([
            video.executable(), "-loglevel", "error", "-f", "lavfi", "-i",
            f"color=c=green:s=96x64:r=4:d={duration}", "-threads", "1",
            "-c:v", "libvpx" if extension == "webm" else "mpeg4", str(path),
        ], check=True, timeout=10)
        return {"name": path.name, "data": base64.b64encode(path.read_bytes()).decode()}

    def test_repeated_frames_are_distinct_but_inferred_once(self):
        before = app.state.store.read()
        body = {"tower_id": "T-004", "video": self.clip(32), "live": True}
        self.assertEqual(self.client.post("/pipeline", json=body).status_code, 403)
        os.environ.update(ELO_ALLOW_PAID="1", XAI_API_KEY="test")
        for _ in range(2):
            response = self.client.post("/pipeline", json=body)
            self.assertEqual(response.status_code, 202, response.text)
        self.inspect.assert_called_once()
        state = app.state.store.read()
        self.assertEqual(state["mode"], "demo")
        self.assertEqual(state["orders"]["WO-001"], before["orders"]["WO-001"])
        self.assertEqual(state["findings"][:30], before["findings"])
        frames = state["findings"][30:]
        self.assertEqual([row["frame_time"] for row in frames], list(range(30)))
        self.assertEqual(len({row["id"] for row in frames}), 30)
        for row in frames:
            self.assertEqual(row["tower_id"], "T-004")
            self.assertTrue(app.state.store.get("photo:" + row["id"]).startswith(b"\xff\xd8"))

    def test_short_operational_webm_without_paid_opt_in(self):
        app.state.store = Store(self.folder, url="", demo=False)
        tower = {"id": "Hill", "lat": 45, "lon": 15, "name": "Hill", "section": "South"}
        self.client.post("/resources/towers", json=tower).raise_for_status()
        body = {"tower_id": "Hill", "video": self.clip(2.25, "webm")}
        self.client.post("/pipeline", json=body).raise_for_status()
        state = app.state.store.read()
        self.assertEqual([r["frame_time"] for r in state["findings"]], [0, 1, 2])
        self.assertTrue(all(r["needs_review"] for r in state["findings"]))
        self.assertFalse(state["orders"])
        self.inspect.assert_not_called()

    def test_invalid_media_never_starts_a_job(self):
        fake = {"name": "flight.mp4", "data": base64.b64encode(b"0000ftypbad").decode()}
        body = {"tower_id": "T-001", "video": fake}
        for payload in (
            {"video": fake}, {**body, "images": [fake]}, {**body, "sample": True},
            {**body, "video": dict(fake, data="invalid!")}, body,
        ):
            self.assertEqual(self.client.post("/pipeline", json=payload).status_code, 422)
        large = dict(fake, data="AAAA" * (jobs.MAX_BATCH_BYTES // 3 + 1))
        self.assertEqual(self.client.post("/pipeline", json={**body, "video": large}).status_code, 413)
        self.assertIsNone(app.state.store.read()["job"])
        self.assertEqual(len(app.state.store.read()["findings"]), 30)
        self.inspect.assert_not_called()
