"""The hosted office and local rehearsal have separate workspace defaults."""

import os
import unittest
from unittest.mock import patch

from backend.storage import workspace_mode


class WorkspaceModeTest(unittest.TestCase):
    def test_local_rehearsal_default(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(workspace_mode(), "demo")

    def test_hosted_default_has_no_fixtures(self):
        with patch.dict(os.environ, {"VERCEL": "1"}, clear=True):
            self.assertEqual(workspace_mode(), "operational")
            os.environ["ELO_WORKSPACE"] = "   "
            self.assertEqual(workspace_mode(), "operational")
            os.environ["ELO_WORKSPACE"] = "demo"
            self.assertEqual(workspace_mode(), "demo")

    def test_explicit_modes(self):
        for value, expected in [("demo", "demo"), ("operational", "operational"), (" Operational ", "operational"), ("", "demo")]:
            with patch.dict(os.environ, {"ELO_WORKSPACE": value, "VERCEL": ""}):
                self.assertEqual(workspace_mode(), expected)

    def test_unknown_mode_is_refused(self):
        with patch.dict(os.environ, {"ELO_WORKSPACE": "live"}), self.assertRaises(RuntimeError):
            workspace_mode()


if __name__ == "__main__":
    unittest.main()
