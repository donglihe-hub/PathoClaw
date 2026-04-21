from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from pathoclaw import __version__
from pathoclaw.agent.config import load_model_config_from_env
from pathoclaw.agent.model_client import ModelClient
from pathoclaw.agent.models import AgentConfig
from pathoclaw.agent.runner import AgentRunner
from pathoclaw.env import load_dotenv
from pathoclaw.qupath.bridge_builder import QuPathBridgeBuilder
from pathoclaw.qupath.client import QuPathClient
from pathoclaw.qupath.errors import PathClawError
from pathoclaw.qupath.locator import QuPathLocator
from pathoclaw.qupath.process import QuPathProcessManager
from pathoclaw.qupath.session import QuPathSession
from pathoclaw.qupath.trace import TraceLogger


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pathclaw")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    subparsers = parser.add_subparsers(dest="command", required=True)

    qupath_parser = subparsers.add_parser("qupath", help="Control a local QuPath instance")
    qupath_subparsers = qupath_parser.add_subparsers(dest="qupath_command", required=True)

    agent_parser = subparsers.add_parser("agent", help="Run a viewer-only whole-slide agent")
    agent_subparsers = agent_parser.add_subparsers(dest="agent_command", required=True)

    install_parser = qupath_subparsers.add_parser(
        "install-extension", help="Build and install the PathClaw QuPath bridge"
    )
    install_parser.add_argument("--force", action="store_true", help="Rebuild even if the jar already exists")

    start_parser = qupath_subparsers.add_parser("start", help="Start QuPath and optionally open an image")
    start_parser.add_argument("--image", help="Absolute or relative path to a local slide")
    start_parser.add_argument("--timeout", type=float, default=90.0, help="Seconds to wait for bridge startup")
    start_parser.add_argument(
        "--skip-install",
        action="store_true",
        help="Do not build/install the bridge before starting QuPath",
    )

    status_parser = qupath_subparsers.add_parser("status", help="Inspect the current QuPath bridge session")
    status_parser.add_argument("--ping-timeout", type=float, default=5.0, help="Seconds to wait for ping")

    call_parser = qupath_subparsers.add_parser("call", help="Call a raw PathClaw bridge action")
    call_parser.add_argument("action", help="Action name such as viewer.get_state")
    call_parser.add_argument(
        "--json",
        default="{}",
        help="JSON payload passed to the action. Defaults to an empty object.",
    )
    call_parser.add_argument("--timeout", type=float, default=30.0, help="Seconds to wait for the action")

    demo_parser = qupath_subparsers.add_parser("demo", help="Run the end-to-end CMU-1.svs smoke workflow")
    demo_parser.add_argument("--image", required=True, help="Path to a local .svs whole-slide image")
    demo_parser.add_argument("--timeout", type=float, default=90.0, help="Seconds to wait for bridge startup")

    stop_parser = qupath_subparsers.add_parser("stop", help="Stop the current QuPath session")
    stop_parser.add_argument("--timeout", type=float, default=10.0, help="Seconds to wait for shutdown")

    agent_run_parser = agent_subparsers.add_parser("run", help="Run a single viewer-only agent episode")
    agent_run_parser.add_argument("--image", required=True, help="Path to a local .svs whole-slide image")
    agent_run_parser.add_argument("--prompt", required=True, help="Task prompt for the agent")
    agent_run_parser.add_argument(
        "--task-type",
        default="viewer-only",
        choices=["viewer-only"],
        help="Agent task type. The current implementation only supports viewer-only.",
    )
    agent_run_parser.add_argument("--max-steps", type=int, default=12, help="Maximum model turns before failing")
    agent_run_parser.add_argument(
        "--max-tool-calls",
        type=int,
        default=16,
        help="Maximum tool calls before failing",
    )
    agent_run_parser.add_argument(
        "--qupath-timeout",
        type=float,
        default=90.0,
        help="Seconds to wait for QuPath bridge startup",
    )
    agent_run_parser.add_argument(
        "--model-timeout",
        type=float,
        default=120.0,
        help="Seconds to wait for the OpenAI-compatible model response",
    )

    return parser


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _json_dumps(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)


def _runtime() -> tuple[QuPathLocator, QuPathBridgeBuilder, QuPathProcessManager, QuPathSession, TraceLogger]:
    repo_root = _repo_root()
    locator = QuPathLocator(repo_root)
    builder = QuPathBridgeBuilder(locator)
    process_manager = QuPathProcessManager(locator)
    session_reader = QuPathSession(locator.runtime_paths().session_file)
    trace_logger = TraceLogger(locator.runtime_paths().logs_dir / "qupath_trace.jsonl")
    return locator, builder, process_manager, session_reader, trace_logger


def _client_from_session(
    session_reader: QuPathSession, trace_logger: TraceLogger, timeout: float
) -> QuPathClient:
    session = session_reader.read()
    return QuPathClient(session, trace_logger=trace_logger, timeout=timeout)


def _resolve_output_path(path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    return str(path.resolve())


def _resolve_slide_path(raw_path: str) -> Path:
    candidate = Path(raw_path).expanduser()
    if candidate.is_absolute():
        resolved = candidate.resolve()
        if resolved.exists():
            return resolved
        raise PathClawError(f"Slide does not exist: {resolved}")

    repo_root = _repo_root()
    search_paths = [
        repo_root / candidate,
        repo_root / "data" / candidate,
    ]
    for path in search_paths:
        resolved = path.resolve()
        if resolved.exists():
            return resolved

    raise PathClawError(
        "Slide does not exist. Checked: "
        + ", ".join(str(path.resolve()) for path in search_paths)
    )


def command_install_extension(args: argparse.Namespace) -> int:
    _, builder, _, _, _ = _runtime()
    jar_path = builder.install(force=args.force)
    print(_json_dumps({"installed": True, "jar_path": str(jar_path)}))
    return 0


def command_start(args: argparse.Namespace) -> int:
    locator, builder, process_manager, session_reader, trace_logger = _runtime()
    if not args.skip_install:
        builder.install(force=False)
    session = process_manager.ensure_started(timeout=args.timeout)
    result: dict[str, Any] = {"session": session.to_dict()}
    if args.image:
        client = QuPathClient(session, trace_logger=trace_logger, timeout=30.0)
        result["open_image"] = client.open_image(str(_resolve_slide_path(args.image)))
    result["runtime_dir"] = str(locator.runtime_paths().runtime_dir)
    print(_json_dumps(result))
    return 0


def command_status(args: argparse.Namespace) -> int:
    _, _, _, session_reader, trace_logger = _runtime()
    session = session_reader.read_optional()
    if session is None:
        print(_json_dumps({"running": False, "session": None}))
        return 0
    result: dict[str, Any] = {"running": session.is_process_alive(), "session": session.to_dict()}
    if result["running"]:
        try:
            client = QuPathClient(session, trace_logger=trace_logger, timeout=args.ping_timeout)
            result["ping"] = client.call("app.ping", {})
        except Exception as exc:  # pragma: no cover - status should not fail hard on stale bridges
            result["ping_error"] = str(exc)
    print(_json_dumps(result))
    return 0


def command_call(args: argparse.Namespace) -> int:
    _, _, _, session_reader, trace_logger = _runtime()
    payload = json.loads(args.json)
    client = _client_from_session(session_reader, trace_logger, timeout=args.timeout)
    response = client.call(args.action, payload)
    print(_json_dumps(response))
    return 0


def command_demo(args: argparse.Namespace) -> int:
    locator, builder, process_manager, _, trace_logger = _runtime()
    builder.install(force=False)
    session = process_manager.ensure_started(timeout=args.timeout)
    client = QuPathClient(session, trace_logger=trace_logger, timeout=30.0)

    image_path = _resolve_slide_path(args.image)
    runtime_paths = locator.runtime_paths()

    slide = client.open_image(str(image_path))
    cleared = client.clear_annotations()
    state = client.get_viewer_state()

    center_x = float(slide["width"]) / 2.0
    center_y = float(slide["height"]) / 2.0
    navigate = client.navigate(center_x=center_x, center_y=center_y, downsample=max(1.0, state["downsample"]))

    snapshot_path = runtime_paths.logs_dir / "demo-view.png"
    thumbnail_path = runtime_paths.logs_dir / "demo-thumbnail.png"
    geojson_path = runtime_paths.logs_dir / "demo-annotations.geojson"

    snapshot = client.snapshot(
        path=_resolve_output_path(snapshot_path),
        width=1024,
        height=768,
        include_overlays=True,
    )
    thumbnail = client.get_thumbnail(path=_resolve_output_path(thumbnail_path), max_size=768)

    point = client.create_point(
        x=center_x,
        y=center_y,
        classification="Center",
        name="Demo point",
    )
    rect = client.create_rectangle(
        x=max(center_x - 512.0, 0.0),
        y=max(center_y - 256.0, 0.0),
        width=1024.0,
        height=512.0,
        classification="DemoRegion",
        name="Demo rectangle",
    )
    annotations = client.list_annotations()
    geojson = client.export_geojson(path=_resolve_output_path(geojson_path))
    saved = client.save_project()
    shutdown = client.shutdown()

    print(
        _json_dumps(
            {
                "session": session.to_dict(),
                "open_image": slide,
                "cleared_annotations": cleared,
                "viewer_state": navigate,
                "snapshot": snapshot,
                "thumbnail": thumbnail,
                "point": point,
                "rectangle": rect,
                "annotations": annotations,
                "geojson": geojson,
                "project_save": saved,
                "shutdown": shutdown,
            }
        )
    )
    return 0


def command_stop(args: argparse.Namespace) -> int:
    _, _, process_manager, session_reader, trace_logger = _runtime()
    session = session_reader.read_optional()
    if session is None:
        print(_json_dumps({"stopped": False, "reason": "No session file was found"}))
        return 0

    try:
        client = QuPathClient(session, trace_logger=trace_logger, timeout=args.timeout)
        response = client.call("app.shutdown", {})
        print(_json_dumps({"stopped": True, "response": response}))
        return 0
    except Exception as exc:
        process_manager.terminate(session)
        print(_json_dumps({"stopped": True, "response": None, "fallback": "SIGTERM", "error": str(exc)}))
        return 0


def command_agent_run(args: argparse.Namespace) -> int:
    locator, builder, process_manager, _, trace_logger = _runtime()
    model_config = load_model_config_from_env(timeout=args.model_timeout)
    model_client = ModelClient(model_config)
    runner = AgentRunner(
        locator=locator,
        bridge_builder=builder,
        process_manager=process_manager,
        trace_logger=trace_logger,
        model_client=model_client,
    )
    result = runner.run(
        image_path=_resolve_slide_path(args.image),
        prompt=args.prompt,
        config=AgentConfig(
            task_type=args.task_type,
            max_steps=args.max_steps,
            max_tool_calls=args.max_tool_calls,
            qupath_timeout=args.qupath_timeout,
        ),
    )
    print(_json_dumps(result))
    return 0


def main(argv: list[str] | None = None) -> int:
    load_dotenv(_repo_root() / ".env")
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "qupath":
            if args.qupath_command == "install-extension":
                return command_install_extension(args)
            if args.qupath_command == "start":
                return command_start(args)
            if args.qupath_command == "status":
                return command_status(args)
            if args.qupath_command == "call":
                return command_call(args)
            if args.qupath_command == "demo":
                return command_demo(args)
            if args.qupath_command == "stop":
                return command_stop(args)
        if args.command == "agent":
            if args.agent_command == "run":
                return command_agent_run(args)
    except PathClawError as exc:
        print(_json_dumps({"ok": False, "error": str(exc)}))
        return 2

    parser.error("Unsupported command")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
