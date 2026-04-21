from __future__ import annotations

import json
import time
from pathlib import Path

from pathoclaw.qupath.errors import SessionTimeoutError
from pathoclaw.qupath.models import HandshakeSession


class QuPathSession:
    """Read and wait for the bridge handshake file."""

    def __init__(self, session_file: Path) -> None:
        self.session_file = session_file

    def delete(self) -> None:
        self.session_file.unlink(missing_ok=True)

    def read_optional(self) -> HandshakeSession | None:
        if not self.session_file.exists():
            return None
        payload = json.loads(self.session_file.read_text(encoding="utf-8"))
        return HandshakeSession(
            port=int(payload["port"]),
            token=str(payload["token"]),
            pid=int(payload["pid"]) if payload.get("pid") is not None else None,
            qupath_version=payload.get("qupath_version"),
            bridge_version=payload.get("bridge_version"),
            started_at=payload.get("started_at"),
            path=self.session_file,
            raw=payload,
        )

    def read(self) -> HandshakeSession:
        session = self.read_optional()
        if session is None:
            raise SessionTimeoutError(f"Handshake file not found: {self.session_file}")
        return session

    def wait(self, timeout: float = 60.0, poll_interval: float = 0.25) -> HandshakeSession:
        deadline = time.monotonic() + timeout
        last_error: Exception | None = None
        while time.monotonic() < deadline:
            try:
                session = self.read()
                if session.port > 0 and session.token:
                    return session
            except Exception as exc:  # pragma: no cover - transient during file writes
                last_error = exc
            time.sleep(poll_interval)
        details = f" after waiting {timeout:.1f}s"
        if last_error is not None:
            details += f" ({last_error})"
        raise SessionTimeoutError(f"Timed out waiting for the QuPath bridge handshake{details}")
