from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pathoclaw.agent.run_artifacts import RunArtifactWriter
from pathoclaw.agent.tool_registry import ViewerOnlyToolRegistry


class _FakeQuPathClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    def get_viewer_state(self) -> dict:
        self.calls.append(("viewer.get_state", {}))
        return {"center_x": 10.0, "center_y": 20.0, "downsample": 4.0, "image_name": "CMU-1.svs"}

    def navigate(self, *, center_x: float, center_y: float, downsample: float) -> dict:
        self.calls.append(
            (
                "viewer.navigate",
                {"center_x": center_x, "center_y": center_y, "downsample": downsample},
            )
        )
        return {"center_x": center_x, "center_y": center_y, "downsample": downsample, "image_name": "CMU-1.svs"}

    def snapshot(self, *, path: str, width: int, height: int, include_overlays: bool) -> dict:
        Path(path).write_bytes(b"fake-jpeg")
        self.calls.append(
            (
                "viewer.snapshot",
                {"path": path, "width": width, "height": height, "include_overlays": include_overlays},
            )
        )
        return {"path": path, "width": width, "height": height, "state": {"center_x": 1, "center_y": 2}}

    def get_thumbnail(self, *, path: str, max_size: int) -> dict:
        Path(path).write_bytes(b"fake-jpeg")
        self.calls.append(("viewer.get_thumbnail", {"path": path, "max_size": max_size}))
        return {"path": path, "width": max_size, "height": max_size}

    def export_geojson(self, *, path: str) -> dict:
        Path(path).write_text('{"type":"FeatureCollection","features":[]}', encoding="utf-8")
        self.calls.append(("annotations.export_geojson", {"path": path}))
        return {"path": path, "count": 0}


class ViewerOnlyToolRegistryTest(unittest.TestCase):
    def test_tool_schemas_use_safe_function_names(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            allowed_image = repo_root / "slide.svs"
            allowed_image.write_bytes(b"slide")

            writer = RunArtifactWriter(repo_root / "logs", "viewer-only")
            registry = ViewerOnlyToolRegistry(_FakeQuPathClient(), writer, allowed_image_path=allowed_image)

            names = {tool["function"]["name"] for tool in registry.tool_schemas()}
            self.assertIn("viewer_get_state", names)
            self.assertIn("annotations_create_rectangle", names)
            self.assertNotIn("viewer.get_state", names)
            self.assertEqual(registry.action_for_tool("viewer_get_state"), "viewer.get_state")

    def test_snapshot_tool_writes_artifact_under_run_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            allowed_image = repo_root / "slide.svs"
            allowed_image.write_bytes(b"slide")

            client = _FakeQuPathClient()
            writer = RunArtifactWriter(repo_root / "logs", "viewer-only")
            registry = ViewerOnlyToolRegistry(client, writer, allowed_image_path=allowed_image)

            result = registry.execute("viewer_snapshot", {})

            self.assertEqual(result.action, "viewer.snapshot")
            self.assertIsNotNone(result.image_path)
            self.assertTrue(result.image_path.exists())
            self.assertTrue(str(result.image_path).startswith(str(writer.paths.snapshots_dir)))


if __name__ == "__main__":
    unittest.main()
