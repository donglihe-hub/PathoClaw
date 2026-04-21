# PathClaw

`PathClaw` is a local control plane for QuPath whole-slide imaging workflows. The v1 scope in this repo is deliberately narrow:

- start a local QuPath 0.7.x GUI instance
- load a local `SVS/WSI`
- read viewer state
- navigate to absolute pixel coordinates
- export snapshots and thumbnails
- create, list, select, delete, and export annotations
- write a JSONL trace for every action

## Layout

- `pathoclaw/`: Python API, CLI, session handling, bridge installer, and trace logging
- `qupath-bridge/`: Groovy bridge sources compiled into a QuPath extension jar
- `logs/`: runtime traces, exported snapshots, and demo artifacts

## Prerequisites

- macOS
- QuPath 0.7.x installed locally
- Python 3.13+

The current implementation builds the QuPath extension with QuPath's embedded Groovy runtime, so it does not require a separate local JDK.

## CLI

```bash
python -m pathoclaw.cli qupath install-extension
python -m pathoclaw.cli qupath start --image data/CMU-1.svs
python -m pathoclaw.cli qupath status
python -m pathoclaw.cli qupath call viewer.get_state
python -m pathoclaw.cli qupath demo --image data/CMU-1.svs
python -m pathoclaw.cli qupath stop
python -m pathoclaw.cli agent run --image data/CMU-1.svs --prompt "Locate the most suspicious tissue region and summarize what you found."
```

After installation you can also use the console script:

```bash
pathclaw qupath demo --image data/CMU-1.svs
```

The viewer-only agent runner writes a full run record under `logs/runs/<run-id>/`, including:

- the original prompt and system prompt
- model configuration metadata
- message history and tool call sequence
- copied QuPath trace
- exported snapshots
- `evidence.geojson`
- `final_answer.json`

## Notes

- The bridge listens only on `127.0.0.1`.
- Authentication uses a local token stored under `~/.pathoclaw/qupath/config.json`.
- The QuPath session handshake is written to `~/.pathoclaw/qupath/session.json`.
- Trace logs are written to [logs/qupath_trace.jsonl](/Users/donglihe/projects/PathoClaw/logs/qupath_trace.jsonl).
- The CLI auto-loads a repo-root `.env`; the current QuPath control path does not require model credentials, but future agent layers can reuse `OPENAI_API_KEY` and related OpenAI-compatible settings from there.
- The viewer-only agent defaults to `OPENAI_BASE_URL=https://api.shubiaobiao.cn/v1` and `OPENAI_MODEL=gpt-5.4-mini` when those values are not present in `.env`.
- `pathclaw qupath demo --image ...` clears existing annotations on the slide before creating its own smoke-test point and rectangle, so repeated runs stay deterministic.
- `pathclaw agent run ...` also clears existing annotations before the episode starts so evidence IDs only come from the current run.
- `data/PathMMU/` is not part of the runtime path in v1.
