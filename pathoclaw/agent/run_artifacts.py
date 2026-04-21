from __future__ import annotations

import base64
import json
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pathoclaw.agent.models import ModelConfig, RunPaths


class RunArtifactWriter:
    """Persist auditable artifacts for a single viewer-only agent run."""

    def __init__(self, logs_dir: Path, task_type: str) -> None:
        self.paths = self._create_paths(logs_dir, task_type)
        self._snapshot_index = 0

    def write_request(
        self,
        *,
        image_path: Path,
        prompt: str,
        task_type: str,
        agent_config: dict[str, Any],
    ) -> None:
        self._write_json(
            self.paths.request_path,
            {
                "image_path": str(image_path),
                "prompt": prompt,
                "task_type": task_type,
                "agent_config": agent_config,
            },
        )

    def write_system_prompt(self, prompt: str) -> None:
        self.paths.system_prompt_path.write_text(prompt, encoding="utf-8")

    def write_model_config(self, config: ModelConfig) -> None:
        self._write_json(self.paths.model_config_path, config.to_public_dict())

    def write_messages(self, messages: list[dict[str, Any]]) -> None:
        self._write_json(self.paths.messages_path, messages)

    def append_tool_call(self, payload: dict[str, Any]) -> None:
        with self.paths.tool_calls_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True))
            handle.write("\n")

    def write_final_answer(self, payload: dict[str, Any]) -> None:
        self._write_json(self.paths.final_answer_path, payload)

    def write_summary(self, payload: dict[str, Any]) -> None:
        self._write_json(self.paths.summary_path, payload)

    def next_snapshot_path(self, kind: str, suffix: str = ".jpg") -> Path:
        self._snapshot_index += 1
        return self.paths.snapshots_dir / f"{self._snapshot_index:03d}-{kind}{suffix}"

    def data_url_for_image(self, image_path: Path, mime_type: str) -> str:
        encoded = base64.b64encode(image_path.read_bytes()).decode("ascii")
        return f"data:{mime_type};base64,{encoded}"

    def copy_qupath_trace(self, source_path: Path, start_offset: int) -> None:
        if not source_path.exists():
            self.paths.qupath_trace_path.write_text("", encoding="utf-8")
            return

        with source_path.open("rb") as source:
            source.seek(max(0, start_offset))
            payload = source.read()
        self.paths.qupath_trace_path.write_bytes(payload)

    @staticmethod
    def capture_trace_offset(source_path: Path) -> int:
        if not source_path.exists():
            return 0
        return source_path.stat().st_size

    @staticmethod
    def _create_paths(logs_dir: Path, task_type: str) -> RunPaths:
        run_root = logs_dir / "runs"
        run_root.mkdir(parents=True, exist_ok=True)

        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        run_id = f"{ts}-{task_type}-{secrets.token_hex(4)}"
        run_dir = run_root / run_id
        snapshots_dir = run_dir / "snapshots"
        snapshots_dir.mkdir(parents=True, exist_ok=True)

        return RunPaths(
            run_id=run_id,
            run_dir=run_dir,
            snapshots_dir=snapshots_dir,
            request_path=run_dir / "request.json",
            system_prompt_path=run_dir / "system_prompt.txt",
            model_config_path=run_dir / "model_config.json",
            messages_path=run_dir / "messages.json",
            tool_calls_path=run_dir / "tool_calls.jsonl",
            qupath_trace_path=run_dir / "qupath_trace.jsonl",
            final_answer_path=run_dir / "final_answer.json",
            evidence_path=run_dir / "evidence.geojson",
            summary_path=run_dir / "run_summary.json",
        )

    @staticmethod
    def _write_json(path: Path, payload: Any) -> None:
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
