from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ModelConfig:
    api_key: str
    base_url: str
    model: str
    timeout: float = 120.0

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "base_url": self.base_url,
            "model": self.model,
            "timeout": self.timeout,
        }


@dataclass(frozen=True)
class AgentConfig:
    task_type: str = "viewer-only"
    max_steps: int = 12
    max_tool_calls: int = 16
    qupath_timeout: float = 90.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_type": self.task_type,
            "max_steps": self.max_steps,
            "max_tool_calls": self.max_tool_calls,
            "qupath_timeout": self.qupath_timeout,
        }


@dataclass(frozen=True)
class ToolSpec:
    action: str
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True)
class ToolExecutionResult:
    action: str
    tool_name: str
    payload: dict[str, Any]
    image_path: Path | None = None
    image_mime_type: str | None = None


@dataclass(frozen=True)
class RunPaths:
    run_id: str
    run_dir: Path
    snapshots_dir: Path
    request_path: Path
    system_prompt_path: Path
    model_config_path: Path
    messages_path: Path
    tool_calls_path: Path
    qupath_trace_path: Path
    final_answer_path: Path
    evidence_path: Path
    summary_path: Path


@dataclass(frozen=True)
class FinalAnswer:
    answer: str
    rationale: str
    evidence_annotation_ids: list[str]
    confidence: float
    raw: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "FinalAnswer":
        answer = _require_non_empty_string(payload, "answer")
        rationale = _require_non_empty_string(payload, "rationale")

        evidence_ids = payload.get("evidence_annotation_ids")
        if not isinstance(evidence_ids, list) or not evidence_ids:
            raise ValueError("Field 'evidence_annotation_ids' must be a non-empty list of annotation IDs.")
        normalized_ids: list[str] = []
        for item in evidence_ids:
            if not isinstance(item, str) or not item.strip():
                raise ValueError("Field 'evidence_annotation_ids' must only contain non-empty strings.")
            normalized_ids.append(item.strip())

        confidence = payload.get("confidence")
        if isinstance(confidence, str):
            try:
                confidence = float(confidence)
            except ValueError as exc:  # pragma: no cover - defensive, exercised through failure test
                raise ValueError("Field 'confidence' must be a numeric value between 0 and 1.") from exc
        if not isinstance(confidence, (int, float)):
            raise ValueError("Field 'confidence' must be a numeric value between 0 and 1.")
        normalized_confidence = float(confidence)
        if normalized_confidence < 0.0 or normalized_confidence > 1.0:
            raise ValueError("Field 'confidence' must be between 0 and 1.")

        return cls(
            answer=answer,
            rationale=rationale,
            evidence_annotation_ids=normalized_ids,
            confidence=normalized_confidence,
            raw=dict(payload),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "answer": self.answer,
            "rationale": self.rationale,
            "evidence_annotation_ids": list(self.evidence_annotation_ids),
            "confidence": self.confidence,
        }


def _require_non_empty_string(payload: dict[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Field '{key}' must be a non-empty string.")
    return value.strip()
