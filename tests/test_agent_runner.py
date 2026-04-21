from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from pathoclaw.agent.models import AgentConfig, ModelConfig
from pathoclaw.agent.runner import AgentRunner
from pathoclaw.qupath.locator import QuPathLocator
from pathoclaw.qupath.models import HandshakeSession
from pathoclaw.qupath.trace import TraceLogger


class _FakeBuilder:
    def install(self, force: bool = False) -> Path:
        return Path("/tmp/fake-bridge.jar")


class _FakeProcessManager:
    def ensure_started(self, timeout: float = 90.0) -> HandshakeSession:
        return HandshakeSession(port=8765, token="token", pid=1234, qupath_version="0.7.0")


class _FakeQuPathClient:
    def __init__(self) -> None:
        self.annotation_id = "rect-1"
        self.shutdown_called = False

    def open_image(self, path: str) -> dict:
        return {"image_name": Path(path).name, "width": 1000, "height": 800}

    def clear_annotations(self) -> dict:
        return {"count": 0}

    def get_viewer_state(self) -> dict:
        return {"center_x": 500.0, "center_y": 400.0, "downsample": 8.0, "image_name": "slide.svs"}

    def navigate(self, *, center_x: float, center_y: float, downsample: float) -> dict:
        return {"center_x": center_x, "center_y": center_y, "downsample": downsample, "image_name": "slide.svs"}

    def get_thumbnail(self, *, path: str, max_size: int) -> dict:
        Path(path).write_bytes(b"jpeg")
        return {"path": path, "width": min(max_size, 1000), "height": min(max_size, 800)}

    def create_rectangle(
        self,
        *,
        x: float,
        y: float,
        width: float,
        height: float,
        classification: str | None = None,
        name: str | None = None,
    ) -> dict:
        return {
            "annotation": {
                "id": self.annotation_id,
                "bounds": {"x": x, "y": y, "width": width, "height": height},
                "classification": classification,
                "name": name,
            }
        }

    def list_annotations(self) -> dict:
        return {"count": 1, "annotations": [{"id": self.annotation_id, "type": "RectangleROI"}]}

    def export_geojson(self, *, path: str) -> dict:
        Path(path).write_text(
            json.dumps({"type": "FeatureCollection", "features": [{"id": self.annotation_id}]}),
            encoding="utf-8",
        )
        return {"path": path, "count": 1}

    def save_project(self) -> dict:
        return {"project_path": "/tmp/pathclaw-runtime.qpproj"}

    def shutdown(self) -> dict:
        self.shutdown_called = True
        return {"scheduled": True}


class _FakeModelClient:
    def __init__(self) -> None:
        self.config = ModelConfig(
            api_key="test-key",
            base_url="https://example.invalid/v1",
            model="mock-model",
            timeout=10.0,
        )
        self._responses = [
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "tool-1",
                        "type": "function",
                        "function": {"name": "viewer_get_state", "arguments": "{}"},
                    }
                ],
            },
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "tool-2",
                        "type": "function",
                        "function": {
                            "name": "viewer_navigate",
                            "arguments": '{"center_x": 500, "center_y": 400, "downsample": 8}',
                        },
                    }
                ],
            },
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "tool-3",
                        "type": "function",
                        "function": {
                            "name": "annotations_create_rectangle",
                            "arguments": '{"x": 450, "y": 350, "width": 100, "height": 80, "name": "Suspect"}',
                        },
                    }
                ],
            },
            {
                "role": "assistant",
                "content": "This is not JSON.",
            },
            {
                "role": "assistant",
                "content": json.dumps(
                    {
                        "answer": "Most suspicious region is the central rectangular annotation.",
                        "rationale": "The inspected central region was marked with a rectangle for follow-up evidence.",
                        "evidence_annotation_ids": ["rect-1"],
                        "confidence": 0.72,
                    }
                ),
            },
        ]

    def chat(self, messages: list[dict], tools: list[dict]) -> dict:
        return self._responses.pop(0)


class _FakeModelClientWithRecoverableToolError:
    def __init__(self) -> None:
        self.config = ModelConfig(
            api_key="test-key",
            base_url="https://example.invalid/v1",
            model="mock-model",
            timeout=10.0,
        )
        self._responses = [
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "tool-1",
                        "type": "function",
                        "function": {"name": "annotations_list", "arguments": '{"annotations": []}'},
                    }
                ],
            },
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "tool-2",
                        "type": "function",
                        "function": {
                            "name": "annotations_create_rectangle",
                            "arguments": '{"x": 450, "y": 350, "width": 100, "height": 80, "name": "Suspect"}',
                        },
                    }
                ],
            },
            {
                "role": "assistant",
                "content": json.dumps(
                    {
                        "answer": "Most suspicious region is the central rectangular annotation.",
                        "rationale": "The inspected central region was marked with a rectangle for follow-up evidence.",
                        "evidence_annotation_ids": ["rect-1"],
                        "confidence": 0.72,
                    }
                ),
            },
        ]

    def chat(self, messages: list[dict], tools: list[dict]) -> dict:
        return self._responses.pop(0)


class _FakeModelClientWithMultiToolImageCheck:
    def __init__(self) -> None:
        self.config = ModelConfig(
            api_key="test-key",
            base_url="https://example.invalid/v1",
            model="mock-model",
            timeout=10.0,
        )
        self._call_count = 0

    def chat(self, messages: list[dict], tools: list[dict]) -> dict:
        self._call_count += 1
        if self._call_count == 1:
            return {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "tool-1",
                        "type": "function",
                        "function": {"name": "viewer_get_thumbnail", "arguments": '{"max_size": 256}'},
                    },
                    {
                        "id": "tool-2",
                        "type": "function",
                        "function": {"name": "annotations_list", "arguments": "{}"},
                    },
                ],
            }

        first_tool_index = next(index for index, message in enumerate(messages) if message.get("role") == "tool")
        self._assert_contiguous_tool_messages(messages, first_tool_index)
        return {
            "role": "assistant",
            "content": json.dumps(
                {
                    "answer": "Most suspicious region is the central rectangular annotation.",
                    "rationale": "A thumbnail was reviewed and the current annotation list was checked.",
                    "evidence_annotation_ids": ["rect-1"],
                    "confidence": 0.51,
                }
            ),
        }

    @staticmethod
    def _assert_contiguous_tool_messages(messages: list[dict], first_tool_index: int) -> None:
        trailing_roles = [message.get("role") for message in messages[first_tool_index:]]
        tool_prefix_length = 0
        for role in trailing_roles:
            if role == "tool":
                tool_prefix_length += 1
                continue
            break
        assert tool_prefix_length == 2, f"Expected two contiguous tool messages, got roles: {trailing_roles}"
        assert trailing_roles[2] == "user", f"Expected image observation after tool responses, got: {trailing_roles}"


class AgentRunnerTest(unittest.TestCase):
    def test_runner_completes_mocked_viewer_only_episode(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            image_path = repo_root / "data" / "slide.svs"
            image_path.parent.mkdir(parents=True, exist_ok=True)
            image_path.write_bytes(b"slide")

            locator = QuPathLocator(repo_root)
            trace_logger = TraceLogger(repo_root / "logs" / "qupath_trace.jsonl")
            fake_client = _FakeQuPathClient()
            runner = AgentRunner(
                locator=locator,
                bridge_builder=_FakeBuilder(),
                process_manager=_FakeProcessManager(),
                trace_logger=trace_logger,
                model_client=_FakeModelClient(),
                qupath_client_factory=lambda session, trace: fake_client,
            )

            result = runner.run(
                image_path=image_path,
                prompt="Locate the most suspicious tissue region and summarize it.",
                config=AgentConfig(max_steps=6, max_tool_calls=6),
            )

            run_dir = Path(result["run_dir"])
            self.assertEqual(result["final_answer"]["evidence_annotation_ids"], ["rect-1"])
            self.assertEqual(result["tool_calls"], 3)
            self.assertTrue((run_dir / "final_answer.json").exists())
            self.assertTrue((run_dir / "messages.json").exists())
            self.assertTrue((run_dir / "tool_calls.jsonl").exists())
            self.assertTrue((run_dir / "evidence.geojson").exists())
            self.assertTrue((run_dir / "qupath_trace.jsonl").exists())
            self.assertTrue(fake_client.shutdown_called)

    def test_runner_recovers_from_invalid_tool_arguments(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            image_path = repo_root / "data" / "slide.svs"
            image_path.parent.mkdir(parents=True, exist_ok=True)
            image_path.write_bytes(b"slide")

            locator = QuPathLocator(repo_root)
            trace_logger = TraceLogger(repo_root / "logs" / "qupath_trace.jsonl")
            fake_client = _FakeQuPathClient()
            runner = AgentRunner(
                locator=locator,
                bridge_builder=_FakeBuilder(),
                process_manager=_FakeProcessManager(),
                trace_logger=trace_logger,
                model_client=_FakeModelClientWithRecoverableToolError(),
                qupath_client_factory=lambda session, trace: fake_client,
            )

            result = runner.run(
                image_path=image_path,
                prompt="Locate the most suspicious tissue region and summarize it.",
                config=AgentConfig(max_steps=6, max_tool_calls=6),
            )

            run_dir = Path(result["run_dir"])
            tool_log = (run_dir / "tool_calls.jsonl").read_text(encoding="utf-8")
            messages = (run_dir / "messages.json").read_text(encoding="utf-8")
            self.assertEqual(result["final_answer"]["evidence_annotation_ids"], ["rect-1"])
            self.assertIn('"error_code": "TOOL_EXECUTION_ERROR"', tool_log)
            self.assertIn("This tool does not accept any arguments", messages)

    def test_runner_batches_tool_messages_before_image_observations(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            image_path = repo_root / "data" / "slide.svs"
            image_path.parent.mkdir(parents=True, exist_ok=True)
            image_path.write_bytes(b"slide")

            locator = QuPathLocator(repo_root)
            trace_logger = TraceLogger(repo_root / "logs" / "qupath_trace.jsonl")
            fake_client = _FakeQuPathClient()
            fake_client.annotation_id = "rect-1"
            runner = AgentRunner(
                locator=locator,
                bridge_builder=_FakeBuilder(),
                process_manager=_FakeProcessManager(),
                trace_logger=trace_logger,
                model_client=_FakeModelClientWithMultiToolImageCheck(),
                qupath_client_factory=lambda session, trace: fake_client,
            )

            result = runner.run(
                image_path=image_path,
                prompt="Locate the most suspicious tissue region and summarize it.",
                config=AgentConfig(max_steps=4, max_tool_calls=4),
            )

            self.assertEqual(result["final_answer"]["evidence_annotation_ids"], ["rect-1"])


if __name__ == "__main__":
    unittest.main()
