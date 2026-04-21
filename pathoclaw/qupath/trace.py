from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pathoclaw.qupath.models import HandshakeSession


class TraceLogger:
    """Write JSONL traces for all bridge actions."""

    def __init__(self, log_path: Path) -> None:
        self.log_path = log_path
        self.log_path.parent.mkdir(parents=True, exist_ok=True)

    def log(
        self,
        action: str,
        request: dict[str, Any],
        response: dict[str, Any],
        *,
        session: HandshakeSession | None = None,
        viewer_state: dict[str, Any] | None = None,
        image: str | None = None,
        latency_ms: float | None = None,
    ) -> None:
        event = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "action": action,
            "request": self._to_jsonable(request),
            "response": self._to_jsonable(response),
            "viewer_state": self._to_jsonable(viewer_state)
            if viewer_state is not None
            else self._extract_viewer_state(response),
            "image": image if image is not None else self._extract_image_name(response),
        }
        if session is not None:
            event["session_id"] = f"{session.pid or 'unknown'}:{session.port}"
            event["session"] = session.to_dict()
        if latency_ms is not None:
            event["latency_ms"] = latency_ms
        with self.log_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, ensure_ascii=False, sort_keys=True))
            handle.write("\n")

    def _extract_image_name(self, response: dict[str, Any]) -> str | None:
        data = response.get("data")
        if isinstance(data, dict):
            image_name = data.get("image_name")
            if isinstance(image_name, str):
                return image_name
            state = data.get("state")
            if isinstance(state, dict) and isinstance(state.get("image_name"), str):
                return state["image_name"]
        return None

    def _extract_viewer_state(self, response: dict[str, Any]) -> dict[str, Any] | None:
        data = response.get("data")
        if isinstance(data, dict):
            if "center_x" in data and "center_y" in data:
                return {
                    "center_x": data.get("center_x"),
                    "center_y": data.get("center_y"),
                    "downsample": data.get("downsample"),
                    "rotation": data.get("rotation"),
                    "z": data.get("z"),
                    "t": data.get("t"),
                }
            state = data.get("state")
            if isinstance(state, dict) and "center_x" in state and "center_y" in state:
                return {
                    "center_x": state.get("center_x"),
                    "center_y": state.get("center_y"),
                    "downsample": state.get("downsample"),
                    "rotation": state.get("rotation"),
                    "z": state.get("z"),
                    "t": state.get("t"),
                }
        return None

    def _to_jsonable(self, value: Any) -> Any:
        if is_dataclass(value):
            return asdict(value)
        if isinstance(value, Path):
            return str(value)
        if isinstance(value, dict):
            return {str(key): self._to_jsonable(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self._to_jsonable(item) for item in value]
        return value
