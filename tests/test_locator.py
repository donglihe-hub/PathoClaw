from __future__ import annotations

import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pathoclaw.qupath.locator import QuPathLocator


class QuPathLocatorTest(unittest.TestCase):
    def setUp(self) -> None:
        self.repo_root = Path(__file__).resolve().parents[1]

    def test_runtime_paths_are_repo_relative(self) -> None:
        locator = QuPathLocator(self.repo_root)
        runtime_paths = locator.runtime_paths()
        self.assertEqual(runtime_paths.logs_dir, self.repo_root / "logs")
        self.assertEqual(runtime_paths.bridge_source_dir, self.repo_root / "qupath-bridge" / "src" / "main" / "groovy")

    def test_find_launcher_uses_env_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            app = Path(tmpdir) / "QuPath-0.7.0-arm64.app"
            launcher = app / "Contents" / "MacOS" / app.stem
            launcher.parent.mkdir(parents=True)
            launcher.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            launcher.chmod(launcher.stat().st_mode | stat.S_IEXEC)

            with patch.dict(os.environ, {"PATHOCLAW_QUPATH_APP": str(app)}, clear=False):
                locator = QuPathLocator(self.repo_root)
                self.assertEqual(locator.find_launcher(), launcher.resolve())


if __name__ == "__main__":
    unittest.main()
