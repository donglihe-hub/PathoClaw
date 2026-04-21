from __future__ import annotations

import os
from pathlib import Path

from pathoclaw.qupath.errors import ConfigurationError
from pathoclaw.qupath.models import QuPathPaths


class QuPathLocator:
    """Resolve local QuPath, extension, and runtime paths."""

    def __init__(self, repo_root: Path) -> None:
        self.repo_root = repo_root.resolve()

    def runtime_paths(self) -> QuPathPaths:
        bridge_root = self.repo_root / "qupath-bridge"
        runtime_dir = Path.home() / ".pathoclaw" / "qupath"
        return QuPathPaths(
            repo_root=self.repo_root,
            logs_dir=self.repo_root / "logs",
            bridge_root=bridge_root,
            bridge_source_dir=bridge_root / "src" / "main" / "groovy",
            bridge_dist_dir=bridge_root / "dist",
            runtime_dir=runtime_dir,
            session_file=runtime_dir / "session.json",
            config_file=runtime_dir / "config.json",
        )

    def qupath_app_candidates(self) -> list[Path]:
        candidates: list[Path] = []
        env_app = os.getenv("PATHOCLAW_QUPATH_APP")
        if env_app:
            candidates.append(Path(env_app).expanduser())

        candidates.extend(
            [
                Path("/Applications/QuPath-0.7.0-arm64.app"),
                Path("/Applications/QuPath.app"),
            ]
        )

        applications_dir = Path("/Applications")
        if applications_dir.exists():
            candidates.extend(sorted(applications_dir.glob("QuPath*.app")))

        unique: list[Path] = []
        seen: set[str] = set()
        for candidate in candidates:
            key = str(candidate)
            if key not in seen:
                unique.append(candidate)
                seen.add(key)
        return unique

    def find_app(self) -> Path:
        for candidate in self.qupath_app_candidates():
            if candidate.exists():
                return candidate.resolve()
        raise ConfigurationError(
            "QuPath was not found. Set PATHOCLAW_QUPATH_APP or install QuPath under /Applications."
        )

    def find_launcher(self) -> Path:
        env_launcher = os.getenv("PATHOCLAW_QUPATH_LAUNCHER")
        if env_launcher:
            launcher = Path(env_launcher).expanduser()
            if launcher.exists():
                return launcher.resolve()

        app = self.find_app()
        macos_dir = app / "Contents" / "MacOS"
        if not macos_dir.exists():
            raise ConfigurationError(f"QuPath launcher directory does not exist: {macos_dir}")

        expected = macos_dir / app.stem
        if expected.exists():
            return expected.resolve()

        launchers = sorted(path for path in macos_dir.iterdir() if path.is_file())
        if not launchers:
            raise ConfigurationError(f"No launcher binary was found under {macos_dir}")
        return launchers[0].resolve()

    def extensions_dir(self) -> Path:
        env_dir = os.getenv("PATHOCLAW_QUPATH_EXTENSIONS_DIR")
        if env_dir:
            return Path(env_dir).expanduser().resolve()
        return (Path.home() / "QuPath" / "v0.7" / "extensions").resolve()
