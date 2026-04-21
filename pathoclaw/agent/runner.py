from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from pathoclaw.agent.errors import (
    FinalAnswerError,
    MaxStepsExceededError,
    MaxToolCallsExceededError,
    ToolExecutionError,
)
from pathoclaw.agent.model_client import ModelClient
from pathoclaw.agent.models import AgentConfig, FinalAnswer
from pathoclaw.agent.run_artifacts import RunArtifactWriter
from pathoclaw.agent.tool_registry import ViewerOnlyToolRegistry
from pathoclaw.qupath.bridge_builder import QuPathBridgeBuilder
from pathoclaw.qupath.client import QuPathClient
from pathoclaw.qupath.locator import QuPathLocator
from pathoclaw.qupath.models import HandshakeSession
from pathoclaw.qupath.process import QuPathProcessManager
from pathoclaw.qupath.trace import TraceLogger


class AgentRunner:
    """Execute a single viewer-only agent episode over the current QuPath runtime."""

    def __init__(
        self,
        *,
        locator: QuPathLocator,
        bridge_builder: QuPathBridgeBuilder,
        process_manager: QuPathProcessManager,
        trace_logger: TraceLogger,
        model_client: ModelClient,
        qupath_client_factory: Callable[[HandshakeSession, TraceLogger], QuPathClient] | None = None,
        tool_registry_factory: Callable[..., ViewerOnlyToolRegistry] = ViewerOnlyToolRegistry,
        artifact_writer_factory: Callable[[Path, str], RunArtifactWriter] = RunArtifactWriter,
    ) -> None:
        self.locator = locator
        self.bridge_builder = bridge_builder
        self.process_manager = process_manager
        self.trace_logger = trace_logger
        self.model_client = model_client
        self.qupath_client_factory = qupath_client_factory or self._default_qupath_client_factory
        self.tool_registry_factory = tool_registry_factory
        self.artifact_writer_factory = artifact_writer_factory

    def run(
        self,
        *,
        image_path: Path,
        prompt: str,
        config: AgentConfig,
    ) -> dict[str, Any]:
        allowed_image_path = image_path.expanduser().resolve()
        artifacts = self.artifact_writer_factory(self.locator.runtime_paths().logs_dir, config.task_type)
        artifacts.write_model_config(self.model_client.config)
        artifacts.write_system_prompt(_system_prompt())
        artifacts.write_request(
            image_path=allowed_image_path,
            prompt=prompt,
            task_type=config.task_type,
            agent_config=config.to_dict(),
        )

        global_trace_path = self.trace_logger.log_path
        trace_offset = artifacts.capture_trace_offset(global_trace_path)

        messages: list[dict[str, Any]] = []
        qupath_client: QuPathClient | None = None
        tool_calls = 0
        slide_metadata: dict[str, Any] | None = None
        shutdown_scheduled = False

        try:
            self.bridge_builder.install(force=False)
            session = self.process_manager.ensure_started(timeout=config.qupath_timeout)
            qupath_client = self.qupath_client_factory(session, self.trace_logger)
            slide_metadata = qupath_client.open_image(str(allowed_image_path))
            cleared_annotations = qupath_client.clear_annotations()
            initial_state = qupath_client.get_viewer_state()

            registry = self.tool_registry_factory(
                qupath_client,
                artifacts,
                allowed_image_path=allowed_image_path,
            )
            tools = registry.tool_schemas()
            messages = self._initial_messages(
                prompt=prompt,
                slide_metadata=slide_metadata,
                initial_state=initial_state,
            )

            for step in range(config.max_steps):
                assistant_message = self.model_client.chat(messages, tools)
                messages.append(assistant_message)

                tool_messages = assistant_message.get("tool_calls")
                if isinstance(tool_messages, list) and tool_messages:
                    observation_messages: list[dict[str, Any]] = []
                    for tool_call in tool_messages:
                        tool_calls += 1
                        if tool_calls > config.max_tool_calls:
                            raise MaxToolCallsExceededError(
                                f"Agent exceeded max_tool_calls={config.max_tool_calls}."
                            )
                        observation_message = self._execute_tool_call(
                            registry=registry,
                            tool_call=tool_call,
                            messages=messages,
                            artifacts=artifacts,
                            step=step + 1,
                        )
                        if observation_message is not None:
                            observation_messages.append(observation_message)
                    messages.extend(observation_messages)
                    continue

                try:
                    final_answer = self._parse_final_answer(assistant_message.get("content"))
                    annotations = qupath_client.list_annotations()
                    self._validate_evidence_ids(final_answer, annotations)
                except FinalAnswerError as exc:
                    messages.append(
                        {
                            "role": "user",
                            "content": (
                                "Your previous response was not a valid final answer. "
                                f"Fix this issue and continue: {exc}. "
                                "Return only a JSON object with answer, rationale, evidence_annotation_ids, confidence."
                            ),
                        }
                    )
                    continue
                qupath_client.export_geojson(path=str(artifacts.paths.evidence_path))
                saved_project = qupath_client.save_project()
                artifacts.write_final_answer(final_answer.to_dict())
                artifacts.write_messages(messages)
                result = {
                    "run_id": artifacts.paths.run_id,
                    "run_dir": str(artifacts.paths.run_dir),
                    "model": self.model_client.config.model,
                    "task_type": config.task_type,
                    "image_path": str(allowed_image_path),
                    "prompt": prompt,
                    "open_image": slide_metadata,
                    "cleared_annotations": cleared_annotations,
                    "initial_state": initial_state,
                    "final_answer": final_answer.to_dict(),
                    "annotations": annotations,
                    "project_save": saved_project,
                    "tool_calls": tool_calls,
                    "steps": step + 1,
                }
                artifacts.write_summary(result)
                qupath_client.shutdown()
                shutdown_scheduled = True
                return result

            raise MaxStepsExceededError(f"Agent exceeded max_steps={config.max_steps} without a valid final answer.")
        finally:
            artifacts.write_messages(messages)
            artifacts.copy_qupath_trace(global_trace_path, trace_offset)
            if qupath_client is not None and not shutdown_scheduled:
                try:
                    qupath_client.shutdown()
                except Exception:
                    pass

    def _execute_tool_call(
        self,
        *,
        registry: ViewerOnlyToolRegistry,
        tool_call: dict[str, Any],
        messages: list[dict[str, Any]],
        artifacts: RunArtifactWriter,
        step: int,
    ) -> dict[str, Any] | None:
        tool_call_id = tool_call.get("id")
        function = tool_call.get("function")
        if not isinstance(tool_call_id, str) or not isinstance(function, dict):
            raise ToolExecutionError(f"Model returned an invalid tool call payload: {tool_call!r}")

        tool_name = function.get("name")
        raw_arguments = function.get("arguments", "{}")
        if not isinstance(tool_name, str):
            raise ToolExecutionError(f"Model returned a tool call without a valid name: {tool_call!r}")
        action = self._action_name_for_tool(registry, tool_name)
        arguments: dict[str, Any] = {}
        result_payload: dict[str, Any]
        image_path: Path | None = None
        image_mime_type: str | None = None

        try:
            try:
                arguments = json.loads(raw_arguments or "{}")
            except json.JSONDecodeError as exc:
                raise ToolExecutionError(
                    f"Model returned invalid JSON arguments for {tool_name}: {raw_arguments}"
                ) from exc
            if not isinstance(arguments, dict):
                raise ToolExecutionError(f"Tool arguments for {tool_name} must decode to a JSON object.")

            result = registry.execute(tool_name, arguments)
            action = result.action
            result_payload = result.payload
            image_path = result.image_path
            image_mime_type = result.image_mime_type
        except ToolExecutionError as exc:
            result_payload = {
                "ok": False,
                "error_code": "TOOL_EXECUTION_ERROR",
                "message": str(exc),
                "tool_name": tool_name,
            }

        artifacts.append_tool_call(
            {
                "step": step,
                "tool_name": tool_name,
                "action": action,
                "arguments": arguments,
                "result": result_payload,
            }
        )
        messages.append(
            {
                "role": "tool",
                "tool_call_id": tool_call_id,
                "content": json.dumps(result_payload, ensure_ascii=False),
            }
        )
        if image_path is not None and image_mime_type is not None:
            return {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": (
                            f"Tool observation for {action}. "
                            f"Use the attached image and metadata to continue reasoning. "
                            f"Tool result: {json.dumps(result_payload, ensure_ascii=False)}"
                        ),
                    },
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": artifacts.data_url_for_image(image_path, image_mime_type),
                        },
                    },
                ],
            }
        return None

    @staticmethod
    def _action_name_for_tool(registry: ViewerOnlyToolRegistry, tool_name: str) -> str:
        try:
            return registry.action_for_tool(tool_name)
        except ToolExecutionError:
            return tool_name

    def _parse_final_answer(self, content: Any) -> FinalAnswer:
        text = _content_to_text(content)
        if not text:
            raise FinalAnswerError("Model finished without returning a final JSON answer.")
        try:
            payload = _extract_json_object(text)
        except json.JSONDecodeError as exc:
            raise FinalAnswerError(
                "Model finished without valid JSON. The final response must be a single JSON object."
            ) from exc
        try:
            return FinalAnswer.from_payload(payload)
        except ValueError as exc:
            raise FinalAnswerError(str(exc)) from exc

    @staticmethod
    def _validate_evidence_ids(answer: FinalAnswer, annotations: dict[str, Any]) -> None:
        annotation_items = annotations.get("annotations")
        if not isinstance(annotation_items, list):
            raise FinalAnswerError("annotations.list did not return a valid annotations array.")
        known_ids = {
            item.get("id")
            for item in annotation_items
            if isinstance(item, dict) and isinstance(item.get("id"), str)
        }
        missing = [annotation_id for annotation_id in answer.evidence_annotation_ids if annotation_id not in known_ids]
        if missing:
            raise FinalAnswerError(
                f"Final answer referenced unknown annotation IDs: {', '.join(sorted(missing))}"
            )

    @staticmethod
    def _initial_messages(
        *,
        prompt: str,
        slide_metadata: dict[str, Any],
        initial_state: dict[str, Any],
    ) -> list[dict[str, Any]]:
        return [
            {"role": "system", "content": _system_prompt()},
            {
                "role": "user",
                "content": (
                    "The requested slide is already open in QuPath.\n"
                    f"Task: {prompt}\n"
                    f"Slide metadata: {json.dumps(slide_metadata, ensure_ascii=False)}\n"
                    f"Current viewer state: {json.dumps(initial_state, ensure_ascii=False)}\n"
                    "Use the available tools to inspect the whole-slide image, gather evidence, "
                    "create annotations, and then return the final JSON answer."
                ),
            },
        ]

    @staticmethod
    def _default_qupath_client_factory(session: HandshakeSession, trace_logger: TraceLogger) -> QuPathClient:
        return QuPathClient(session, trace_logger=trace_logger, timeout=30.0)


def _content_to_text(content: Any) -> str:
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text" and isinstance(item.get("text"), str):
                parts.append(item["text"])
        return "\n".join(parts).strip()
    return ""


def _extract_json_object(text: str) -> dict[str, Any]:
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = [line for line in stripped.splitlines() if not line.strip().startswith("```")]
        stripped = "\n".join(lines).strip()
    if stripped.startswith("{") and stripped.endswith("}"):
        payload = json.loads(stripped)
        if not isinstance(payload, dict):
            raise json.JSONDecodeError("Root JSON value is not an object.", stripped, 0)
        return payload

    start = stripped.find("{")
    end = stripped.rfind("}")
    if start == -1 or end == -1 or start >= end:
        raise json.JSONDecodeError("No JSON object found.", stripped, 0)
    payload = json.loads(stripped[start : end + 1])
    if not isinstance(payload, dict):
        raise json.JSONDecodeError("Root JSON value is not an object.", stripped, start)
    return payload


def _system_prompt() -> str:
    return (
        "You are PathClaw, a viewer-only whole-slide imaging agent operating QuPath through a bounded tool interface.\n"
        "Rules:\n"
        "1. Use only the returned tool metadata and attached tool images to reason about the slide. Do not invent visual findings.\n"
        "2. Observe before concluding. Use viewer.get_state plus thumbnail/snapshot tools to inspect the study.\n"
        "3. Create one or more evidence annotations before you finalize.\n"
        "4. Your final answer must cite the annotation IDs you created.\n"
        "5. If evidence is insufficient, explicitly state that you are uncertain and explain why.\n"
        "6. Do not output markdown in the final answer. Return only a JSON object with keys: "
        "answer, rationale, evidence_annotation_ids, confidence.\n"
        "7. confidence must be a number between 0 and 1.\n"
        "8. Prefer viewer.get_thumbnail for broad overview and viewer.snapshot for local detail."
    )
