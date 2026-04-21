from __future__ import annotations

import http.client
import json
from typing import Any
from urllib.parse import urlparse

from pathoclaw.agent.errors import ModelClientError
from pathoclaw.agent.models import ModelConfig


class ModelClient:
    """Minimal OpenAI-compatible chat completions client with tool support."""

    def __init__(self, config: ModelConfig) -> None:
        self.config = config
        self._base_url = urlparse(config.base_url)
        if self._base_url.scheme not in {"http", "https"} or not self._base_url.netloc:
            raise ModelClientError(f"Invalid OPENAI_BASE_URL: {config.base_url!r}")

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
        payload = {
            "model": self.config.model,
            "stream": False,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
        }
        response = self._post_json(self._base_path("/chat/completions"), payload)
        choices = response.get("choices")
        if not isinstance(choices, list) or not choices:
            raise ModelClientError("Model response did not include any choices.")
        message = choices[0].get("message")
        if not isinstance(message, dict):
            raise ModelClientError("Model response did not include a valid assistant message.")
        normalized: dict[str, Any] = {
            "role": "assistant",
            "content": message.get("content"),
        }
        if isinstance(message.get("tool_calls"), list):
            normalized["tool_calls"] = message["tool_calls"]
        return normalized

    def _base_path(self, suffix: str) -> str:
        base_path = self._base_url.path.rstrip("/")
        return f"{base_path}{suffix}" if base_path else suffix

    def _post_json(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        body = json.dumps(payload).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        connection_cls = http.client.HTTPSConnection if self._base_url.scheme == "https" else http.client.HTTPConnection
        try:
            connection = connection_cls(self._base_url.netloc, timeout=self.config.timeout)
            try:
                connection.request("POST", path, body=body, headers=headers)
                response = connection.getresponse()
                raw_payload = response.read().decode("utf-8")
            finally:
                connection.close()
        except TimeoutError as exc:
            raise ModelClientError(
                f"Timed out calling {self.config.base_url}/chat/completions after {self.config.timeout:.1f}s."
            ) from exc
        except OSError as exc:
            raise ModelClientError(f"Failed to call model endpoint {self.config.base_url}: {exc}") from exc

        try:
            parsed = json.loads(raw_payload or "{}")
        except json.JSONDecodeError as exc:
            raise ModelClientError(f"Model endpoint returned invalid JSON: {raw_payload[:400]}") from exc

        if response.status >= 400:
            message = _extract_error_message(parsed) or f"Model endpoint failed with HTTP {response.status}"
            raise ModelClientError(message)

        return parsed


def _extract_error_message(payload: dict[str, Any]) -> str | None:
    error = payload.get("error")
    if isinstance(error, dict):
        message = error.get("message")
        if isinstance(message, str) and message.strip():
            return message.strip()
    if isinstance(error, str) and error.strip():
        return error.strip()
    return None
