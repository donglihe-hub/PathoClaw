from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import re
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from openai import OpenAI
from openai import APIConnectionError, APIError, APIStatusError, APITimeoutError
from pathoclaw.env import load_dotenv


DATASET_SUBSETS = ("PubMed", "SocialPath", "EduContent", "PathCLS", "Atlas")
DATASET_SPLITS = ("val", "test_tiny", "test")
DEFAULT_DATASET_PATH = Path("data/PathMMU/data.json")
DEFAULT_IMAGES_DIR = Path("data/PathMMU/images")
DEFAULT_OPENAI_BASE_URL = "https://apius.shubiaobiao.cn/v1"
DEFAULT_OPENAI_MODEL = "gpt-5.4"
DEFAULT_OPENAI_TIMEOUT = 120.0

@dataclass(frozen=True)
class ModelConfig:
    api_key: str
    base_url: str
    model: str
    timeout: float = DEFAULT_OPENAI_TIMEOUT


class ModelClient:
    def __init__(self, config: ModelConfig) -> None:
        self.config = config
        self._client = OpenAI(
            api_key=config.api_key,
            base_url=config.base_url,
            timeout=config.timeout,
        )

    def chat(self, messages: list[dict[str, Any]]) -> str:
        payload: dict[str, Any] = {
            "model": self.config.model,
            "stream": False,
            "messages": messages,
        }
        try:
            completion = self._client.chat.completions.create(**payload)
        except APITimeoutError as exc:
            raise RuntimeError(
                f"Timed out calling {self.config.base_url}/chat/completions after {self.config.timeout:.1f}s."
            ) from exc
        except (APIConnectionError, APIStatusError, APIError) as exc:
            raise RuntimeError(str(exc)) from exc

        if not completion.choices:
            raise RuntimeError("Model response did not include any choices.")
        message = completion.choices[0].message
        if not isinstance(message.content, str) or not message.content.strip():
            raise RuntimeError("Model response did not include a text answer.")
        return message.content


@dataclass(frozen=True)
class PathMMUSample:
    subset: str
    split: str
    sample_index: int
    image_name: str
    image_path: Path
    question: str
    options: list[str]
    answer: str

    @property
    def gold_label(self) -> str:
        return extract_option_label(self.answer)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m pathoclaw.pathmmu_eval",
        description="Evaluate an OpenAI-compatible multimodal model on PathMMU.",
    )
    parser.add_argument("--dataset", default=str(DEFAULT_DATASET_PATH), help="Path to PathMMU data.json")
    parser.add_argument("--images-dir", default=str(DEFAULT_IMAGES_DIR), help="Directory containing PathMMU images")
    parser.add_argument(
        "--subset",
        action="append",
        choices=DATASET_SUBSETS,
        help="Subset to evaluate. Repeat to evaluate multiple subsets. Defaults to all subsets.",
    )
    parser.add_argument(
        "--split",
        default="test_tiny",
        choices=DATASET_SPLITS,
        help="Dataset split to evaluate. Defaults to test_tiny.",
    )
    parser.add_argument("--limit", type=int, default=None, help="Optional cap on evaluated records after filtering.")
    parser.add_argument("--model", default="gpt-5.4", help="Model name. Defaults to gpt-5.4.")
    parser.add_argument("--timeout", type=float, default=120.0, help="Model request timeout in seconds.")
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Optional output directory. Defaults to logs/pathmmu/<timestamp>-<model>-<split>/",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    repo_root = _repo_root()
    load_dotenv(repo_root / ".env")
    parser = build_parser()
    args = parser.parse_args(argv)

    dataset_path = resolve_path(repo_root, args.dataset)
    images_dir = resolve_path(repo_root, args.images_dir)
    output_dir = resolve_output_dir(repo_root, args.output_dir, args.model, args.split)

    try:
        config = load_model_config_from_env(timeout=args.timeout)
        if args.model != config.model:
            config = ModelConfig(
                api_key=config.api_key,
                base_url=config.base_url,
                model=args.model,
                timeout=config.timeout,
            )
        samples, missing_images = collect_samples(
            dataset_path=dataset_path,
            images_dir=images_dir,
            split=args.split,
            subsets=args.subset or list(DATASET_SUBSETS),
            limit=args.limit,
        )
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2

    output_dir.mkdir(parents=True, exist_ok=True)
    client = ModelClient(config)
    predictions_path = output_dir / "predictions.jsonl"

    results: list[dict[str, Any]] = []

    with predictions_path.open("w", encoding="utf-8") as handle:
        total = len(samples)
        correct = 0
        model_errors = 0
        render_progress(completed=0, total=total, correct=0, model_errors=0)
        for index, sample in enumerate(samples, start=1):
            result = evaluate_sample(client, sample)
            results.append(result)
            if result["status"] == "model_error":
                model_errors += 1
            elif result["correct"]:
                correct += 1
            write_jsonl(handle, result)
            handle.flush()
            render_progress(completed=index, total=total, correct=correct, model_errors=model_errors)
        finish_progress()

    summary = summarize_results(
        results=results,
        model=config.model,
        split=args.split,
        subsets=args.subset or list(DATASET_SUBSETS),
        missing_image_count=missing_images,
    )
    (output_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def collect_samples(
    *,
    dataset_path: Path,
    images_dir: Path,
    split: str,
    subsets: list[str],
    limit: int | None,
) -> tuple[list[PathMMUSample], int]:
    if split not in DATASET_SPLITS:
        raise ValueError(f"Unsupported split: {split}")
    if not dataset_path.exists():
        raise FileNotFoundError(f"PathMMU data file does not exist: {dataset_path}")
    if not images_dir.exists():
        raise FileNotFoundError(f"PathMMU images directory does not exist: {images_dir}")

    data = json.loads(dataset_path.read_text(encoding="utf-8"))
    samples: list[PathMMUSample] = []
    missing_images = 0

    for subset in subsets:
        subset_payload = data.get(subset)
        if not isinstance(subset_payload, dict):
            raise ValueError(f"Subset {subset!r} was not found in {dataset_path}")
        split_items = subset_payload.get(split)
        if not isinstance(split_items, list):
            raise ValueError(f"Split {split!r} was not found for subset {subset!r}")

        for sample_index, raw_item in enumerate(split_items):
            image_name = raw_item["img"]
            image_path = images_dir / image_name
            if not image_path.exists():
                missing_images += 1
                continue

            sample = PathMMUSample(
                subset=subset,
                split=split,
                sample_index=sample_index,
                image_name=image_name,
                image_path=image_path,
                question=raw_item["question"],
                options=list(raw_item["options"]),
                answer=raw_item["answer"],
            )
            samples.append(sample)
            if limit is not None and len(samples) >= limit:
                return samples, missing_images
    return samples, missing_images


def evaluate_sample(client: ModelClient, sample: PathMMUSample) -> dict[str, Any]:
    prompt = build_question_prompt(sample)
    messages = [
        {
            "role": "system",
            "content": (
                "You are a pathology vision-language evaluator. "
                "Answer the multiple-choice question using the image only when relevant and return JSON only."
            ),
        },
        {
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": image_to_data_url(sample.image_path)}},
            ],
        },
    ]

    try:
        response_text = client.chat(messages)
        predicted_label = extract_prediction_label(response_text, sample.options)
        return sample_to_result(
            sample,
            status="ok",
            prediction_text=response_text,
            predicted_label=predicted_label,
            correct=predicted_label == sample.gold_label,
        )
    except Exception as exc:
        return sample_to_result(
            sample,
            status="model_error",
            prediction_text=None,
            predicted_label=None,
            correct=False,
            error=str(exc),
        )


def build_question_prompt(sample: PathMMUSample) -> str:
    option_block = "\n".join(sample.options)
    return (
        f"Subset: {sample.subset}\n"
        f"Question: {sample.question}\n"
        "Options:\n"
        f"{option_block}\n\n"
        "Return only a JSON object with this schema:\n"
        '{"choice": "<single option letter>"}\n'
        "Do not include markdown, explanation, or any extra text."
    )


def summarize_results(
    *,
    results: list[dict[str, Any]],
    model: str,
    split: str,
    subsets: list[str],
    missing_image_count: int,
) -> dict[str, Any]:
    evaluated = [item for item in results if item.get("status") == "ok"]
    correct = sum(1 for item in evaluated if item.get("correct") is True)
    model_errors = sum(1 for item in results if item.get("status") == "model_error")

    by_subset: dict[str, dict[str, Any]] = {}
    for subset in subsets:
        subset_items = [item for item in evaluated if item.get("subset") == subset]
        subset_correct = sum(1 for item in subset_items if item.get("correct") is True)
        by_subset[subset] = {
            "evaluated": len(subset_items),
            "correct": subset_correct,
            "accuracy": subset_correct / len(subset_items) if subset_items else None,
        }

    return {
        "ok": True,
        "model": model,
        "split": split,
        "subsets": subsets,
        "evaluated": len(evaluated),
        "correct": correct,
        "accuracy": correct / len(evaluated) if evaluated else None,
        "model_errors": model_errors,
        "missing_images": missing_image_count,
        "by_subset": by_subset,
    }


def resolve_output_dir(repo_root: Path, raw_output_dir: str | None, model: str, split: str) -> Path:
    if raw_output_dir:
        path = Path(raw_output_dir).expanduser()
        return path.resolve() if path.is_absolute() else (repo_root / path).resolve()
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    safe_model = re.sub(r"[^A-Za-z0-9._-]+", "-", model)
    return (repo_root / "logs" / "pathmmu" / f"{run_id}-{safe_model}-{split}").resolve()


def resolve_path(repo_root: Path, raw_path: str) -> Path:
    path = Path(raw_path).expanduser()
    return path.resolve() if path.is_absolute() else (repo_root / path).resolve()


def write_jsonl(handle: Any, row: dict[str, Any]) -> None:
    handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def render_progress(*, completed: int, total: int, correct: int, model_errors: int) -> None:
    sys.stderr.write(
        "\r"
        + render_progress_line(
            completed=completed,
            total=total,
            correct=correct,
            model_errors=model_errors,
        )
    )
    sys.stderr.flush()


def finish_progress() -> None:
    sys.stderr.write("\n")
    sys.stderr.flush()


def render_progress_line(
    *,
    completed: int,
    total: int,
    correct: int,
    model_errors: int,
    width: int = 24,
) -> str:
    if total <= 0:
        ratio = 1.0
        completed = 0
        total = 0
    else:
        ratio = min(max(completed / total, 0.0), 1.0)
    filled = int(round(width * ratio))
    bar = "#" * filled + "-" * max(width - filled, 0)
    accuracy = correct / completed if completed else 0.0
    return (
        f"Progress [{bar}] {completed}/{total} "
        f"({ratio * 100:5.1f}%) correct={correct} acc={accuracy:.3f} errors={model_errors}"
    )


def image_to_data_url(image_path: Path) -> str:
    mime_type, _ = mimetypes.guess_type(str(image_path))
    if mime_type is None:
        mime_type = "application/octet-stream"
    encoded = base64.b64encode(image_path.read_bytes()).decode("ascii")
    return f"data:{mime_type};base64,{encoded}"


def extract_option_label(option_text: str) -> str:
    match = re.match(r"^\s*([A-Z])\)", option_text)
    if not match:
        raise ValueError(f"Could not extract option label from: {option_text!r}")
    return match.group(1)


def extract_prediction_label(response_text: str, options: list[str]) -> str | None:
    if not response_text:
        return None

    try:
        payload = json.loads(response_text)
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    choice = payload.get("choice")
    if not isinstance(choice, str):
        return None
    normalized = choice.strip().upper().replace(")", "").replace(".", "")
    if len(normalized) != 1 or not normalized.isalpha():
        return None
    valid_labels = {extract_option_label(option) for option in options}
    return normalized if normalized in valid_labels else None


def load_model_config_from_env(*, timeout: float | None = None) -> ModelConfig:
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set. Add it to the repo-root .env file.")

    base_url = os.getenv("OPENAI_BASE_URL", DEFAULT_OPENAI_BASE_URL).strip().rstrip("/")
    if not base_url:
        raise RuntimeError("OPENAI_BASE_URL resolved to an empty value.")

    model = os.getenv("OPENAI_MODEL", DEFAULT_OPENAI_MODEL).strip()
    if not model:
        raise RuntimeError("OPENAI_MODEL resolved to an empty value.")

    return ModelConfig(
        api_key=api_key,
        base_url=base_url,
        model=model,
        timeout=timeout if timeout is not None else float_env("OPENAI_TIMEOUT", DEFAULT_OPENAI_TIMEOUT),
    )


def float_env(key: str, default: float) -> float:
    raw = os.getenv(key)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise RuntimeError(f"Environment variable {key} must be a float, got: {raw!r}") from exc


def sample_to_result(sample: PathMMUSample, **extra: Any) -> dict[str, Any]:
    return {
        "subset": sample.subset,
        "split": sample.split,
        "sample_index": sample.sample_index,
        "image_name": sample.image_name,
        "image_path": str(sample.image_path),
        "question": sample.question,
        "options": list(sample.options),
        "answer": sample.answer,
        "gold_label": sample.gold_label,
        **extra,
    }


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


if __name__ == "__main__":
    raise SystemExit(main())
