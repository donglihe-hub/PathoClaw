from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from pathoclaw.qupath.session import QuPathSession


class QuPathSessionTest(unittest.TestCase):
    def test_read_optional_parses_session_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            session_path = Path(tmpdir) / "session.json"
            session_path.write_text(
                json.dumps(
                    {
                        "pid": 123,
                        "port": 8765,
                        "token": "abc",
                        "qupath_version": "0.7.0",
                        "bridge_version": "0.1.0",
                    }
                ),
                encoding="utf-8",
            )

            session = QuPathSession(session_path).read()
            self.assertEqual(session.pid, 123)
            self.assertEqual(session.port, 8765)
            self.assertEqual(session.token, "abc")


if __name__ == "__main__":
    unittest.main()
