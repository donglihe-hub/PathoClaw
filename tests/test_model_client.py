from __future__ import annotations

import unittest
from unittest.mock import Mock, patch

from pathoclaw.agent.errors import ModelClientError
from pathoclaw.agent.model_client import ModelClient
from pathoclaw.agent.models import ModelConfig


class ModelClientTest(unittest.TestCase):
    @patch("http.client.HTTPSConnection")
    def test_chat_posts_tools_payload(self, connection_cls: Mock) -> None:
        fake_response = Mock()
        fake_response.status = 200
        fake_response.read.return_value = (
            b'{"choices":[{"message":{"content":null,"tool_calls":[{"id":"call-1","type":"function",'
            b'"function":{"name":"viewer_get_state","arguments":"{}"}}]}}]}'
        )

        fake_connection = Mock()
        fake_connection.getresponse.return_value = fake_response
        connection_cls.return_value = fake_connection

        client = ModelClient(
            ModelConfig(
                api_key="test-key",
                base_url="https://example.invalid/v1",
                model="mock-model",
                timeout=10.0,
            )
        )
        message = client.chat(
            [{"role": "user", "content": "Call a tool."}],
            [
                {
                    "type": "function",
                    "function": {
                        "name": "viewer_get_state",
                        "description": "Read the viewer state.",
                        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
                    },
                }
            ],
        )

        self.assertEqual(message["tool_calls"][0]["function"]["name"], "viewer_get_state")
        request_args = fake_connection.request.call_args
        self.assertEqual(request_args.args[0], "POST")
        self.assertEqual(request_args.args[1], "/v1/chat/completions")

    @patch("http.client.HTTPSConnection")
    def test_chat_wraps_timeout_as_model_client_error(self, connection_cls: Mock) -> None:
        fake_connection = Mock()
        fake_connection.request.side_effect = TimeoutError("timed out")
        connection_cls.return_value = fake_connection

        client = ModelClient(
            ModelConfig(
                api_key="test-key",
                base_url="https://example.invalid/v1",
                model="mock-model",
                timeout=1.0,
            )
        )

        with self.assertRaises(ModelClientError):
            client.chat([{"role": "user", "content": "Hello"}], [])


if __name__ == "__main__":
    unittest.main()
