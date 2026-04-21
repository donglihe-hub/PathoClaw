from __future__ import annotations

import os

from pathoclaw.agent.models import ModelConfig
from pathoclaw.qupath.errors import ConfigurationError


DEFAULT_OPENAI_BASE_URL = "https://apius.shubiaobiao.cn/v1"
DEFAULT_OPENAI_MODEL = "gpt-5.4-mini"
DEFAULT_OPENAI_TIMEOUT = 120.0


def load_model_config_from_env(*, timeout: float | None = None) -> ModelConfig:
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise ConfigurationError("OPENAI_API_KEY is not set. Add it to the repo-root .env file.")

    base_url = os.getenv("OPENAI_BASE_URL", DEFAULT_OPENAI_BASE_URL).strip().rstrip("/")
    if not base_url:
        raise ConfigurationError("OPENAI_BASE_URL resolved to an empty value.")

    model = os.getenv("OPENAI_MODEL", DEFAULT_OPENAI_MODEL).strip()
    if not model:
        raise ConfigurationError("OPENAI_MODEL resolved to an empty value.")

    effective_timeout = timeout if timeout is not None else _float_env("OPENAI_TIMEOUT", DEFAULT_OPENAI_TIMEOUT)
    return ModelConfig(api_key=api_key, base_url=base_url, model=model, timeout=effective_timeout)


def _float_env(key: str, default: float) -> float:
    raw = os.getenv(key)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ConfigurationError(f"Environment variable {key} must be a float, got: {raw!r}") from exc
