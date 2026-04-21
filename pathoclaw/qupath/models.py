from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class QuPathPaths:
    repo_root: Path
    logs_dir: Path
    bridge_root: Path
    bridge_source_dir: Path
    bridge_dist_dir: Path
    runtime_dir: Path
    session_file: Path
    config_file: Path


@dataclass(frozen=True)
class HandshakeSession:
    port: int
    token: str
    pid: int | None = None
    qupath_version: str | None = None
    bridge_version: str | None = None
    started_at: str | None = None
    path: Path | None = None
    raw: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "port": self.port,
            "token": self.token,
            "pid": self.pid,
            "qupath_version": self.qupath_version,
            "bridge_version": self.bridge_version,
            "started_at": self.started_at,
        }
        if self.path is not None:
            payload["session_file"] = str(self.path)
        return payload

    def is_process_alive(self) -> bool:
        if self.pid is None:
            return False
        try:
            import os

            os.kill(self.pid, 0)
        except OSError:
            return False
        return True
