"""End-to-end inspection tests with no outbound requests."""

import json
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from backend import pipeline
from scripts import run_pipeline as cli
from vision.test_vision import PREDICTION, completion, response


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, XAI_API_KEY="fake"))
        self.enterContext(patch.object(pipeline, "fetch_weather", pipeline.demo_weather))
        self.post = self.enterContext(patch("vision.grok.httpx.post"))
        self.post.return_value = completion(PREDICTION)

    def test_offline_and_missing_key(self):
        rows = pipeline.run(pipeline.SAMPLES)
        self.assertEqual(pipeline.accuracy(rows)["eligible"], 25)
        self.assertEqual(pipeline.accuracy(rows)["coverage"], 0)
        self.assertFalse(pipeline.work_orders(rows))
        os.environ["XAI_API_KEY"] = " "
        (self.folder / "photo.jpg").write_bytes(b"image")
        self.assertTrue(pipeline.run(self.folder, live=True)[0]["needs_review"])
        self.post.assert_not_called()

    def test_cached_inspection_is_independent_of_assignment_and_labels(self):
        labels = {"T-001_rust.jpg": "corrosion", "T-002_clean.jpg": "none"}
        for name in labels:
            (self.folder / name).write_bytes(b"image")
        pipeline.save(self.folder / "labels.json", labels)
        events, cache = [], {}
        rows = pipeline.run(
            self.folder,
            live=True,
            progress=lambda *event: events.append(event),
            cache_get=cache.get,
            cache_put=cache.__setitem__,
        )
        self.post.assert_called_once()
        self.assertEqual([r["label"] for r in rows], list(labels.values()))
        self.assertEqual(
            list(cache.values()), [{**PREDICTION, "source": "grok", "needs_review": False}]
        )
        self.assertEqual(
            [stage for stage, n, total, _ in events if n == total == 2],
            ["inspecting", "ranking", "planning"],
        )
        self.assertEqual(pipeline.run(self.folder, cache_get=cache.get), rows)
        os.environ["XAI_MODEL"] = "different-model"
        self.post.return_value = response({}, 403)
        failed = pipeline.run(
            self.folder, live=True, cache_get=cache.get, cache_put=cache.__setitem__
        )
        self.assertEqual(len(cache), 1)
        self.assertEqual(pipeline.accuracy(failed)["failed"], 2)
        self.assertEqual(self.post.call_count, 2)

    def test_evaluation_before_manual_review(self):
        rows = [
            {"label": label, "prediction": prediction, "source": source, "defect": "missing_part"}
            for label, prediction, source in [
                ("none", "corrosion", "grok"),
                ("birds_nest", "none", "grok"),
                ("birds_nest", "corrosion", "grok"),
                ("corrosion", "corrosion", "grok"),
                ("none", "unknown", "error"),
                ("none", "none", "demo"),
                (None, "none", "grok"),
            ]
        ]
        scores = pipeline.accuracy(rows)
        self.assertEqual(scores["accuracy"], 0.25)
        self.assertEqual(scores["coverage"], 0.8)
        self.assertEqual(scores["false_negatives"], 1)
        self.assertEqual(scores["false_alarms"], 1)
        for metric in ("precision", "recall", "f1"):
            self.assertEqual(scores[metric], 2 / 3)
        self.assertEqual(
            scores["per_class"]["corrosion"],
            {"support": 1, "precision": 1 / 3, "recall": 1, "f1": 0.5},
        )
        self.assertIsNone(scores["per_class"]["missing_part"]["f1"])
        index = scores["classes"].index
        self.assertEqual(scores["matrix"][index("birds_nest")][index("corrosion")], 1)

    def test_cli_demo(self):
        output = StringIO()
        with (
            patch.object(cli, "DATA", self.folder),
            patch("sys.argv", ["cli", "--demo"]),
            redirect_stdout(output),
            redirect_stderr(StringIO()),
        ):
            self.assertEqual(cli.main(), 0)
        summary = json.loads(output.getvalue())
        self.assertIsNone(summary["accuracy"]["accuracy"])
        self.assertIsNone(summary["accuracy"]["coverage"])
        self.assertEqual(
            summary["accuracy"], json.loads((self.folder / "accuracy.json").read_text())
        )
        rows = json.loads((self.folder / "findings.json").read_text())
        self.assertEqual(rows[0]["weather"]["next_hour_gusts"], 57)
        self.assertIn("WO-001", pipeline.work_orders(rows))
        self.post.assert_not_called()
