from __future__ import annotations

import unittest
from unittest.mock import Mock, patch

from pathoclaw.qupath.client import QuPathClient
from pathoclaw.qupath.models import HandshakeSession


class QuPathClientTest(unittest.TestCase):
    @patch("http.client.HTTPConnection")
    def test_call_posts_json_to_expected_path(self, connection_cls: Mock) -> None:
        fake_response = Mock()
        fake_response.status = 200
        fake_response.read.return_value = (
            b'{"ok": true, "error_code": null, "message": "ok", '
            b'"data": {"path": "/api/v1/viewer/get_state", "payload": {"x": 1}}}'
        )

        fake_connection = Mock()
        fake_connection.getresponse.return_value = fake_response
        connection_cls.return_value = fake_connection

        session = HandshakeSession(port=8765, token="secret-token")
        client = QuPathClient(session, timeout=5.0)
        response = client.call("viewer.get_state", {"x": 1})

        request_args = fake_connection.request.call_args
        self.assertEqual(request_args.args[0], "POST")
        self.assertEqual(request_args.args[1], "/api/v1/viewer/get_state")
        self.assertEqual(response["data"]["payload"]["x"], 1)

    @patch("http.client.HTTPConnection")
    def test_annotation_calls_fetch_viewer_state_for_trace_context(self, connection_cls: Mock) -> None:
        annotation_response = Mock()
        annotation_response.status = 200
        annotation_response.read.return_value = (
            b'{"ok": true, "error_code": null, "message": "ok", '
            b'"data": {"annotation": {"id": "abc"}}}'
        )

        state_response = Mock()
        state_response.status = 200
        state_response.read.return_value = (
            b'{"ok": true, "error_code": null, "message": "ok", '
            b'"data": {"image_name": "CMU-1.svs", "center_x": 1, "center_y": 2, "downsample": 4}}'
        )

        fake_connection = Mock()
        fake_connection.getresponse.side_effect = [annotation_response, state_response]
        connection_cls.return_value = fake_connection

        trace_logger = Mock()
        session = HandshakeSession(port=8765, token="secret-token")
        client = QuPathClient(session, trace_logger=trace_logger, timeout=5.0)

        response = client.call("annotations.list", {})

        self.assertEqual(response["data"]["annotation"]["id"], "abc")
        self.assertEqual(fake_connection.request.call_count, 2)
        self.assertEqual(fake_connection.request.call_args_list[1].args[1], "/api/v1/viewer/get_state")
        trace_logger.log.assert_called_once()
        log_kwargs = trace_logger.log.call_args.kwargs
        self.assertEqual(log_kwargs["image"], "CMU-1.svs")
        self.assertEqual(log_kwargs["viewer_state"]["center_x"], 1)


if __name__ == "__main__":
    unittest.main()
