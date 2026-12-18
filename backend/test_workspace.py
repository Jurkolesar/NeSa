"""ELO_WORKSPACE picks demo (default) or operational without touching the other."""

import os
import unittest
from unittest.mock import patch

from backend.storage import workspace_mode


class WorkspaceModeTest(unittest.TestCase):
    def test_default_is_demo(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ELO_WORKSPACE", None)
            self.assertEqual(workspace_mode(), "demo")

    def test_explicit_modes(self):
        for value, expected in [("demo", "demo"), ("operational", "operational"), (" Operational ", "operational"), ("", "demo")]:
            with patch.dict(os.environ, {"ELO_WORKSPACE": value}):
                self.assertEqual(workspace_mode(), expected)

    def test_unknown_mode_is_refused(self):
        with patch.dict(os.environ, {"ELO_WORKSPACE": "live"}), self.assertRaises(RuntimeError):
            workspace_mode()


if __name__ == "__main__":
    unittest.main()
