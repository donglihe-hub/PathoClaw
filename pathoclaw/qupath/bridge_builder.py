from __future__ import annotations

import shutil
import os
import subprocess
import zipfile
from pathlib import Path

from pathoclaw import __version__
from pathoclaw.qupath.errors import BridgeBuildError
from pathoclaw.qupath.locator import QuPathLocator


BRIDGE_ENTRYPOINT = "pathoclaw.qupath.bridge.BridgeExtension"
BRIDGE_JAR_NAME = f"pathclaw-qupath-bridge-{__version__}.jar"


class QuPathBridgeBuilder:
    """Compile the Groovy bridge sources with QuPath's embedded Groovy runtime."""

    def __init__(self, locator: QuPathLocator) -> None:
        self.locator = locator

    def install(self, force: bool = False) -> Path:
        jar_path = self.build(force=force)
        extensions_dir = self.locator.extensions_dir()
        extensions_dir.mkdir(parents=True, exist_ok=True)
        destination = extensions_dir / BRIDGE_JAR_NAME
        shutil.copy2(jar_path, destination)
        return destination

    def build(self, force: bool = False) -> Path:
        runtime_paths = self.locator.runtime_paths()
        source_dir = runtime_paths.bridge_source_dir
        dist_dir = runtime_paths.bridge_dist_dir
        build_dir = runtime_paths.bridge_root / "build"
        classes_dir = build_dir / "classes"
        jar_path = dist_dir / BRIDGE_JAR_NAME

        sources = sorted(source_dir.rglob("*.groovy"))
        if not sources:
            raise BridgeBuildError(f"No Groovy bridge sources were found under {source_dir}")

        if not force and jar_path.exists() and jar_path.stat().st_mtime >= max(path.stat().st_mtime for path in sources):
            return jar_path

        if build_dir.exists():
            shutil.rmtree(build_dir)
        classes_dir.mkdir(parents=True, exist_ok=True)
        dist_dir.mkdir(parents=True, exist_ok=True)

        self._compile_groovy_sources(classes_dir, sources)
        self._package_jar(classes_dir, jar_path)
        return jar_path

    def _compile_groovy_sources(self, classes_dir: Path, sources: list[Path]) -> None:
        launcher = self.locator.find_launcher()
        compiler_script = self._compiler_script(classes_dir, sources, self._compile_classpath())
        completed = subprocess.run(
            [str(launcher), "script", "-c", compiler_script],
            cwd=str(self.locator.repo_root),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        if completed.returncode != 0:
            raise BridgeBuildError(
                "Failed to compile the QuPath bridge.\n"
                f"stdout:\n{completed.stdout}\n"
                f"stderr:\n{completed.stderr}"
            )

    def _compile_classpath(self) -> str:
        app = self.locator.find_app()
        app_jar_dir = app / "Contents" / "app"
        jars = sorted(str(path.resolve()) for path in app_jar_dir.glob("*.jar"))
        if not jars:
            raise BridgeBuildError(f"No QuPath jars were found under {app_jar_dir}")
        return os.pathsep.join(jars)

    def _compiler_script(self, classes_dir: Path, sources: list[Path], classpath: str) -> str:
        def quoted(path: Path) -> str:
            return '"' + str(path.resolve()).replace("\\", "\\\\").replace('"', '\\"') + '"'

        classpath_literal = '"' + classpath.replace("\\", "\\\\").replace('"', '\\"') + '"'
        compiler_args = ["'-classpath'", classpath_literal, "'-d'", quoted(classes_dir)]
        compiler_args.extend(quoted(source) for source in sources)
        return "\n".join(
            [
                "import org.codehaus.groovy.tools.FileSystemCompiler",
                f"def compilerArgs = [{', '.join(compiler_args)}]",
                "FileSystemCompiler.commandLineCompile(compilerArgs as String[])",
                "println 'PathClaw bridge compilation finished.'",
            ]
        )

    def _package_jar(self, classes_dir: Path, jar_path: Path) -> None:
        manifest = "\n".join(
            [
                "Manifest-Version: 1.0",
                "Created-By: PathClaw",
                f"Implementation-Version: {__version__}",
                "",
            ]
        )
        with zipfile.ZipFile(jar_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("META-INF/MANIFEST.MF", manifest)
            archive.writestr(
                "META-INF/services/qupath.lib.gui.extensions.QuPathExtension",
                BRIDGE_ENTRYPOINT + "\n",
            )
            for class_file in sorted(classes_dir.rglob("*")):
                if class_file.is_file():
                    archive.write(class_file, class_file.relative_to(classes_dir).as_posix())
