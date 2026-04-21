from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from pathoclaw.agent.config import (
    DEFAULT_OPENAI_BASE_URL,
    DEFAULT_OPENAI_MODEL,
    load_model_config_from_env,
)


class AgentConfigTest(unittest.TestCase):
    @patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}, clear=True)
    def test_load_model_config_uses_defaults(self) -> None:
        config = load_model_config_from_env()
        self.assertEqual(config.api_key, "test-key")
        self.assertEqual(config.base_url, DEFAULT_OPENAI_BASE_URL)
        self.assertEqual(config.model, DEFAULT_OPENAI_MODEL)

    @patch.dict(
        os.environ,
        {
            "OPENAI_API_KEY": "test-key",
            "OPENAI_BASE_URL": "https://example.invalid/v1",
            "OPENAI_MODEL": "custom-model",
            "OPENAI_TIMEOUT": "45.5",
        },
        clear=True,
    )
    def test_load_model_config_honors_env_overrides(self) -> None:
        config = load_model_config_from_env()
        self.assertEqual(config.base_url, "https://example.invalid/v1")
        self.assertEqual(config.model, "custom-model")
        self.assertEqual(config.timeout, 45.5)


if __name__ == "__main__":
    unittest.main()
