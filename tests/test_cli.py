from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pathoclaw.cli import _resolve_slide_path
from pathoclaw.qupath.errors import PathClawError


class CliPathResolutionTest(unittest.TestCase):
    def test_resolve_slide_path_finds_repo_relative_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            slide_path = repo_root / "CMU-1.svs"
            slide_path.write_bytes(b"slide")

            with patch("pathoclaw.cli._repo_root", return_value=repo_root):
                resolved = _resolve_slide_path("CMU-1.svs")

            self.assertEqual(resolved, slide_path.resolve())

    def test_resolve_slide_path_finds_data_dir_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            slide_path = repo_root / "data" / "CMU-1.svs"
            slide_path.parent.mkdir(parents=True, exist_ok=True)
            slide_path.write_bytes(b"slide")

            with patch("pathoclaw.cli._repo_root", return_value=repo_root):
                resolved = _resolve_slide_path("CMU-1.svs")

            self.assertEqual(resolved, slide_path.resolve())

    def test_resolve_slide_path_raises_with_checked_locations(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)

            with patch("pathoclaw.cli._repo_root", return_value=repo_root):
                with self.assertRaises(PathClawError) as exc:
                    _resolve_slide_path("missing.svs")

            message = str(exc.exception)
            self.assertIn(str((repo_root / "missing.svs").resolve()), message)
            self.assertIn(str((repo_root / "data" / "missing.svs").resolve()), message)


if __name__ == "__main__":
    unittest.main()
