from __future__ import annotations

import os
import signal
import subprocess
from pathlib import Path

from pathoclaw.qupath.errors import QuPathLaunchError
from pathoclaw.qupath.locator import QuPathLocator
from pathoclaw.qupath.models import HandshakeSession
from pathoclaw.qupath.session import QuPathSession


class QuPathProcessManager:
    """Start and stop the local QuPath application."""

    def __init__(self, locator: QuPathLocator) -> None:
        self.locator = locator

    def ensure_started(self, timeout: float = 90.0) -> HandshakeSession:
        session_reader = QuPathSession(self.locator.runtime_paths().session_file)
        existing = session_reader.read_optional()
        if existing is not None and existing.is_process_alive():
            return existing

        session_reader.delete()
        runtime_paths = self.locator.runtime_paths()
        runtime_paths.runtime_dir.mkdir(parents=True, exist_ok=True)

        launcher = self.locator.find_launcher()
        try:
            subprocess.Popen(
                [str(launcher)],
                cwd=str(self.locator.repo_root),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError as exc:
            raise QuPathLaunchError(f"Failed to launch QuPath from {launcher}: {exc}") from exc

        return session_reader.wait(timeout=timeout)

    def terminate(self, session: HandshakeSession) -> None:
        if session.pid is None:
            raise QuPathLaunchError("Cannot terminate QuPath because the session did not include a PID.")
        try:
            os.kill(session.pid, signal.SIGTERM)
        except OSError as exc:
            raise QuPathLaunchError(f"Failed to terminate QuPath process {session.pid}: {exc}") from exc
