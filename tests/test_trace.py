from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from pathoclaw.qupath.models import HandshakeSession
from pathoclaw.qupath.trace import TraceLogger


class TraceLoggerTest(unittest.TestCase):
    def test_trace_logger_writes_jsonl(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            log_path = Path(tmpdir) / "trace.jsonl"
            logger = TraceLogger(log_path)
            logger.log(
                "viewer.get_state",
                {},
                {"ok": True, "data": {"center_x": 1, "center_y": 2, "downsample": 4}},
                session=HandshakeSession(port=8765, token="abc", pid=4321),
                latency_ms=12.5,
            )

            payload = json.loads(log_path.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(payload["action"], "viewer.get_state")
            self.assertEqual(payload["viewer_state"]["center_x"], 1)
            self.assertEqual(payload["session"]["pid"], 4321)
            self.assertEqual(payload["latency_ms"], 12.5)


if __name__ == "__main__":
    unittest.main()
