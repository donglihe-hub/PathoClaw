from __future__ import annotations

import http.client
import json
import time
from typing import Any

from pathoclaw.qupath.errors import BridgeResponseError
from pathoclaw.qupath.models import HandshakeSession
from pathoclaw.qupath.trace import TraceLogger


class QuPathClient:
    """Typed client for the local PathClaw QuPath bridge."""

    def __init__(
        self,
        session: HandshakeSession,
        *,
        trace_logger: TraceLogger | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.session = session
        self.trace_logger = trace_logger
        self.timeout = timeout

    def call(self, action: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        namespace, _, method = action.partition(".")
        if not namespace or not method:
            raise ValueError(f"Action must look like 'namespace.method', got: {action!r}")

        request_payload = payload or {}
        response, status_code, latency_ms = self._post(f"/api/v1/{namespace}/{method}", request_payload)
        viewer_state, image_name = self._trace_context(action, response)

        if self.trace_logger is not None:
            self.trace_logger.log(
                action,
                request_payload,
                response,
                session=self.session,
                viewer_state=viewer_state,
                image=image_name,
                latency_ms=latency_ms,
            )

        if status_code >= 400 or not isinstance(response, dict) or response.get("ok") is not True:
            raise BridgeResponseError(
                action,
                response if isinstance(response, dict) else {"message": str(response)},
                status_code,
            )
        return response

    def _post(self, path: str, payload: dict[str, Any]) -> tuple[dict[str, Any], int, float]:
        body = json.dumps(payload).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-PathClaw-Token": self.session.token,
        }

        connection = http.client.HTTPConnection("127.0.0.1", self.session.port, timeout=self.timeout)
        started_at = time.perf_counter()
        try:
            connection.request("POST", path, body=body, headers=headers)
            response = connection.getresponse()
            raw_payload = response.read().decode("utf-8")
        finally:
            connection.close()
        latency_ms = round((time.perf_counter() - started_at) * 1000.0, 3)
        parsed = json.loads(raw_payload or "{}")
        return parsed, response.status, latency_ms

    def _trace_context(self, action: str, response: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
        viewer_state = self._extract_viewer_state(response)
        image_name = self._extract_image_name(response)

        if viewer_state is not None:
            if image_name is None:
                image_name = viewer_state.get("image_name")
            return viewer_state, image_name

        if action in {"app.shutdown", "app.close_image"}:
            return None, image_name

        current_state = self._safe_fetch_viewer_state()
        if current_state is None:
            return None, image_name
        if image_name is None:
            image_name = current_state.get("image_name")
        return current_state, image_name

    def _safe_fetch_viewer_state(self) -> dict[str, Any] | None:
        response, status_code, _ = self._post("/api/v1/viewer/get_state", {})
        if status_code >= 400 or not isinstance(response, dict) or response.get("ok") is not True:
            return None
        data = response.get("data")
        return data if isinstance(data, dict) else None

    @staticmethod
    def _extract_image_name(response: dict[str, Any]) -> str | None:
        data = response.get("data")
        if isinstance(data, dict):
            image_name = data.get("image_name")
            if isinstance(image_name, str):
                return image_name
            state = data.get("state")
            if isinstance(state, dict) and isinstance(state.get("image_name"), str):
                return state["image_name"]
        return None

    @staticmethod
    def _extract_viewer_state(response: dict[str, Any]) -> dict[str, Any] | None:
        data = response.get("data")
        if isinstance(data, dict):
            if "center_x" in data and "center_y" in data:
                return data
            state = data.get("state")
            if isinstance(state, dict) and "center_x" in state and "center_y" in state:
                return state
        return None

    def invoke(self, action: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        response = self.call(action, payload)
        data = response.get("data")
        if not isinstance(data, dict):
            raise BridgeResponseError(action, {"message": "Bridge response did not include a data object"})
        return data

    def ping(self) -> dict[str, Any]:
        return self.invoke("app.ping", {})

    def open_image(self, path: str) -> dict[str, Any]:
        return self.invoke("app.open_image", {"path": path})

    def close_image(self) -> dict[str, Any]:
        return self.invoke("app.close_image", {})

    def shutdown(self) -> dict[str, Any]:
        return self.invoke("app.shutdown", {})

    def get_viewer_state(self) -> dict[str, Any]:
        return self.invoke("viewer.get_state", {})

    def navigate(self, *, center_x: float, center_y: float, downsample: float) -> dict[str, Any]:
        return self.invoke(
            "viewer.navigate",
            {"center_x": center_x, "center_y": center_y, "downsample": downsample},
        )

    def snapshot(self, *, path: str, width: int, height: int, include_overlays: bool) -> dict[str, Any]:
        return self.invoke(
            "viewer.snapshot",
            {
                "path": path,
                "width": width,
                "height": height,
                "include_overlays": include_overlays,
            },
        )

    def get_thumbnail(self, *, path: str, max_size: int) -> dict[str, Any]:
        return self.invoke("viewer.get_thumbnail", {"path": path, "max_size": max_size})

    def list_annotations(self) -> dict[str, Any]:
        return self.invoke("annotations.list", {})

    def create_point(
        self,
        *,
        x: float,
        y: float,
        classification: str | None = None,
        name: str | None = None,
    ) -> dict[str, Any]:
        return self.invoke(
            "annotations.create_point",
            {"x": x, "y": y, "classification": classification, "name": name},
        )

    def create_rectangle(
        self,
        *,
        x: float,
        y: float,
        width: float,
        height: float,
        classification: str | None = None,
        name: str | None = None,
    ) -> dict[str, Any]:
        return self.invoke(
            "annotations.create_rectangle",
            {
                "x": x,
                "y": y,
                "width": width,
                "height": height,
                "classification": classification,
                "name": name,
            },
        )

    def create_polygon(
        self,
        *,
        points: list[dict[str, float]],
        classification: str | None = None,
        name: str | None = None,
    ) -> dict[str, Any]:
        return self.invoke(
            "annotations.create_polygon",
            {"points": points, "classification": classification, "name": name},
        )

    def select_annotation(self, annotation_id: str) -> dict[str, Any]:
        return self.invoke("annotations.select", {"id": annotation_id})

    def delete_annotation(self, annotation_id: str) -> dict[str, Any]:
        return self.invoke("annotations.delete", {"id": annotation_id})

    def clear_annotations(self) -> dict[str, Any]:
        return self.invoke("annotations.clear", {})

    def export_geojson(self, *, path: str) -> dict[str, Any]:
        return self.invoke("annotations.export_geojson", {"path": path})

    def save_project(self) -> dict[str, Any]:
        return self.invoke("project.save", {})
