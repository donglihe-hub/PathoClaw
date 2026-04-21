from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from pathoclaw.agent.errors import ToolExecutionError
from pathoclaw.agent.models import ToolExecutionResult, ToolSpec
from pathoclaw.agent.run_artifacts import RunArtifactWriter
from pathoclaw.qupath.client import QuPathClient


class ViewerOnlyToolRegistry:
    """Expose a bounded, model-friendly subset of QuPath controls."""

    def __init__(
        self,
        client: QuPathClient,
        artifacts: RunArtifactWriter,
        *,
        allowed_image_path: Path,
    ) -> None:
        self.client = client
        self.artifacts = artifacts
        self.allowed_image_path = allowed_image_path.resolve()
        self._specs = self._build_specs()
        self._handlers: dict[str, Callable[[dict[str, Any]], ToolExecutionResult]] = {
            "app_open_image": self._open_image,
            "viewer_get_state": self._get_state,
            "viewer_navigate": self._navigate,
            "viewer_snapshot": self._snapshot,
            "viewer_get_thumbnail": self._get_thumbnail,
            "annotations_create_point": self._create_point,
            "annotations_create_rectangle": self._create_rectangle,
            "annotations_create_polygon": self._create_polygon,
            "annotations_list": self._list_annotations,
            "annotations_export_geojson": self._export_geojson,
            "project_save": self._save_project,
        }

    def tool_schemas(self) -> list[dict[str, Any]]:
        schemas: list[dict[str, Any]] = []
        for spec in self._specs:
            schemas.append(
                {
                    "type": "function",
                    "function": {
                        "name": spec.name,
                        "description": f"{spec.description} PathClaw action: {spec.action}.",
                        "parameters": spec.parameters,
                    },
                }
            )
        return schemas

    def action_for_tool(self, tool_name: str) -> str:
        for spec in self._specs:
            if spec.name == tool_name:
                return spec.action
        raise ToolExecutionError(f"Unsupported tool name: {tool_name}")

    def execute(self, tool_name: str, arguments: dict[str, Any]) -> ToolExecutionResult:
        handler = self._handlers.get(tool_name)
        if handler is None:
            raise ToolExecutionError(f"Unsupported tool name: {tool_name}")
        return handler(arguments)

    def _build_specs(self) -> list[ToolSpec]:
        return [
            ToolSpec(
                action="app.open_image",
                name="app_open_image",
                description="Open the current run slide. This tool only accepts the slide that is already assigned to the run.",
                parameters={
                    "type": "object",
                    "properties": {"path": {"type": "string", "description": "Absolute path of the current run slide."}},
                    "required": ["path"],
                    "additionalProperties": False,
                },
            ),
            ToolSpec(
                action="viewer.get_state",
                name="viewer_get_state",
                description="Read the current viewer center, zoom, and image metadata.",
                parameters={"type": "object", "properties": {}, "additionalProperties": False},
            ),
            ToolSpec(
                action="viewer.navigate",
                name="viewer_navigate",
                description="Move the viewer to an absolute full-resolution pixel coordinate and downsample level.",
                parameters={
                    "type": "object",
                    "properties": {
                        "center_x": {"type": "number"},
                        "center_y": {"type": "number"},
                        "downsample": {"type": "number"},
                    },
                    "required": ["center_x", "center_y", "downsample"],
                    "additionalProperties": False,
                },
            ),
            ToolSpec(
                action="viewer.snapshot",
                name="viewer_snapshot",
                description="Export the current viewer contents as an image and attach it back to the conversation.",
                parameters={
                    "type": "object",
                    "properties": {
                        "width": {"type": "integer", "minimum": 64},
                        "height": {"type": "integer", "minimum": 64},
                        "include_overlays": {"type": "boolean"},
                    },
                    "additionalProperties": False,
                },
            ),
            ToolSpec(
                action="viewer.get_thumbnail",
                name="viewer_get_thumbnail",
                description="Export a downscaled whole-slide thumbnail and attach it back to the conversation.",
                parameters={
                    "type": "object",
                    "properties": {"max_size": {"type": "integer", "minimum": 64}},
                    "additionalProperties": False,
                },
            ),
            ToolSpec(
                action="annotations.create_point",
                name="annotations_create_point",
                description="Create a point annotation as evidence on the current slide.",
                parameters={
                    "type": "object",
                    "properties": {
                        "x": {"type": "number"},
                        "y": {"type": "number"},
                        "classification": {"type": "string"},
                        "name": {"type": "string"},
                    },
                    "required": ["x", "y"],
                    "additionalProperties": False,
                },
            ),
            ToolSpec(
                action="annotations.create_rectangle",
                name="annotations_create_rectangle",
                description="Create a rectangular evidence annotation on the current slide.",
                parameters={
                    "type": "object",
                    "properties": {
                        "x": {"type": "number"},
                        "y": {"type": "number"},
                        "width": {"type": "number"},
                        "height": {"type": "number"},
                        "classification": {"type": "string"},
                        "name": {"type": "string"},
                    },
                    "required": ["x", "y", "width", "height"],
                    "additionalProperties": False,
                },
            ),
            ToolSpec(
                action="annotations.create_polygon",
                name="annotations_create_polygon",
                description="Create a polygon evidence annotation from at least three full-resolution pixel points.",
                parameters={
                    "type": "object",
                    "properties": {
                        "points": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {"x": {"type": "number"}, "y": {"type": "number"}},
                                "required": ["x", "y"],
                                "additionalProperties": False,
                            },
                            "minItems": 3,
                        },
                        "classification": {"type": "string"},
                        "name": {"type": "string"},
                    },
                    "required": ["points"],
                    "additionalProperties": False,
                },
            ),
            ToolSpec(
                action="annotations.list",
                name="annotations_list",
                description="List the current annotations and their IDs.",
                parameters={"type": "object", "properties": {}, "additionalProperties": False},
            ),
            ToolSpec(
                action="annotations.export_geojson",
                name="annotations_export_geojson",
                description="Export all current annotations to the run evidence GeoJSON artifact.",
                parameters={"type": "object", "properties": {}, "additionalProperties": False},
            ),
            ToolSpec(
                action="project.save",
                name="project_save",
                description="Save the current QuPath runtime project.",
                parameters={"type": "object", "properties": {}, "additionalProperties": False},
            ),
        ]

    def _open_image(self, arguments: dict[str, Any]) -> ToolExecutionResult:
        path = _require_path(arguments, "path")
        if path != self.allowed_image_path:
            raise ToolExecutionError(
                f"app.open_image may only open the assigned run slide: {self.allowed_image_path}"
            )
        payload = self.client.open_image(str(path))
        return ToolExecutionResult(action="app.open_image", tool_name="app_open_image", payload=payload)

    def _get_state(self, arguments: dict[str, Any]) -> ToolExecutionResult:
        _reject_unknown_arguments(arguments)
        payload = self.client.get_viewer_state()
        return ToolExecutionResult(action="viewer.get_state", tool_name="viewer_get_state", payload=payload)

    def _navigate(self, arguments: dict[str, Any]) -> ToolExecutionResult:
        payload = self.client.navigate(
            center_x=_require_float(arguments, "center_x"),
            center_y=_require_float(arguments, "center_y"),
            downsample=_require_float(arguments, "downsample"),
        )
        return ToolExecutionResult(action="viewer.navigate", tool_name="viewer_navigate", payload=payload)

    def _snapshot(self, arguments: dict[str, Any]) -> ToolExecutionResult:
        width = _optional_int(arguments, "width", 1024)
        height = _optional_int(arguments, "height", 768)
        include_overlays = _optional_bool(arguments, "include_overlays", True)
        output_path = self.artifacts.next_snapshot_path("snapshot")
        payload = self.client.snapshot(
            path=str(output_path),
            width=width,
            height=height,
            include_overlays=include_overlays,
        )
        return ToolExecutionResult(
            action="viewer.snapshot",
            tool_name="viewer_snapshot",
            payload=payload,
            image_path=output_path,
            image_mime_type="image/jpeg",
        )

    def _get_thumbnail(self, arguments: dict[str, Any]) -> ToolExecutionResult:
        max_size = _optional_int(arguments, "max_size", 768)
        output_path = self.artifacts.next_snapshot_path("thumbnail")
        payload = self.client.get_thumbnail(path=str(output_path), max_size=max_size)
        return ToolExecutionResult(
            action="viewer.get_thumbnail",
            tool_name="viewer_get_thumbnail",
            payload=payload,
            image_path=output_path,
            image_mime_type="image/jpeg",
        )

    def _create_point(self, arguments: dict[str, Any]) -> ToolExecutionResult:
        payload = self.client.create_point(
            x=_require_float(arguments, "x"),
            y=_require_float(arguments, "y"),
            classification=_optional_string(arguments, "classification"),
            name=_optional_string(arguments, "name"),
        )
        return ToolExecutionResult(action="annotations.create_point", tool_name="annotations_create_point", payload=payload)

    def _create_rectangle(self, arguments: dict[str, Any]) -> ToolExecutionResult:
        payload = self.client.create_rectangle(
            x=_require_float(arguments, "x"),
            y=_require_float(arguments, "y"),
            width=_require_float(arguments, "width"),
            height=_require_float(arguments, "height"),
            classification=_optional_string(arguments, "classification"),
            name=_optional_string(arguments, "name"),
        )
        return ToolExecutionResult(
            action="annotations.create_rectangle",
            tool_name="annotations_create_rectangle",
            payload=payload,
        )

    def _create_polygon(self, arguments: dict[str, Any]) -> ToolExecutionResult:
        points = arguments.get("points")
        if not isinstance(points, list) or len(points) < 3:
            raise ToolExecutionError("annotations.create_polygon requires a 'points' list with at least three entries.")
        normalized_points = []
        for point in points:
            if not isinstance(point, dict):
                raise ToolExecutionError("annotations.create_polygon points must be objects with numeric x and y fields.")
            normalized_points.append(
                {
                    "x": _require_float(point, "x"),
                    "y": _require_float(point, "y"),
                }
            )
        payload = self.client.create_polygon(
            points=normalized_points,
            classification=_optional_string(arguments, "classification"),
            name=_optional_string(arguments, "name"),
        )
        return ToolExecutionResult(
            action="annotations.create_polygon",
            tool_name="annotations_create_polygon",
            payload=payload,
        )

    def _list_annotations(self, arguments: dict[str, Any]) -> ToolExecutionResult:
        _reject_unknown_arguments(arguments)
        payload = self.client.list_annotations()
        return ToolExecutionResult(action="annotations.list", tool_name="annotations_list", payload=payload)

    def _export_geojson(self, arguments: dict[str, Any]) -> ToolExecutionResult:
        _reject_unknown_arguments(arguments)
        payload = self.client.export_geojson(path=str(self.artifacts.paths.evidence_path))
        return ToolExecutionResult(
            action="annotations.export_geojson",
            tool_name="annotations_export_geojson",
            payload=payload,
        )

    def _save_project(self, arguments: dict[str, Any]) -> ToolExecutionResult:
        _reject_unknown_arguments(arguments)
        payload = self.client.save_project()
        return ToolExecutionResult(action="project.save", tool_name="project_save", payload=payload)


def _reject_unknown_arguments(arguments: dict[str, Any]) -> None:
    if arguments:
        raise ToolExecutionError(f"This tool does not accept any arguments, got: {sorted(arguments)}")


def _require_path(arguments: dict[str, Any], key: str) -> Path:
    value = arguments.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ToolExecutionError(f"Field '{key}' must be a non-empty path string.")
    return Path(value).expanduser().resolve()


def _require_float(arguments: dict[str, Any], key: str) -> float:
    value = arguments.get(key)
    if not isinstance(value, (int, float)):
        raise ToolExecutionError(f"Field '{key}' must be numeric.")
    return float(value)


def _optional_int(arguments: dict[str, Any], key: str, default: int) -> int:
    value = arguments.get(key, default)
    if not isinstance(value, int):
        raise ToolExecutionError(f"Field '{key}' must be an integer.")
    return value


def _optional_bool(arguments: dict[str, Any], key: str, default: bool) -> bool:
    value = arguments.get(key, default)
    if not isinstance(value, bool):
        raise ToolExecutionError(f"Field '{key}' must be a boolean.")
    return value


def _optional_string(arguments: dict[str, Any], key: str) -> str | None:
    value = arguments.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ToolExecutionError(f"Field '{key}' must be a string when provided.")
    stripped = value.strip()
    return stripped or None
