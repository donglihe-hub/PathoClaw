from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path


@unittest.skipUnless(
    os.getenv("PATHOCLAW_RUN_INTEGRATION") == "1",
    "Set PATHOCLAW_RUN_INTEGRATION=1 to run the real QuPath integration smoke test.",
)
class QuPathIntegrationTest(unittest.TestCase):
    def test_demo_smoke(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        image_path = repo_root / "data" / "CMU-1.svs"
        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "pathoclaw.cli",
                "qupath",
                "demo",
                "--image",
                str(image_path),
            ],
            cwd=str(repo_root),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, msg=completed.stdout)


if __name__ == "__main__":
    unittest.main()
