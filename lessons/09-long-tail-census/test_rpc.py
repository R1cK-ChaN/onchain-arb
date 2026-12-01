"""Offline checks for the census RPC reader."""

import io
import json
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from census import Rpc


def response(request_id=1, **fields):
    reply = io.BytesIO(json.dumps({"jsonrpc": "2.0", "id": request_id, **fields}).encode())
    reply.status = 200
    reply.headers = {}
    return reply


class RpcTest(unittest.TestCase):
    url = "https://example.invalid"

    def client(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        return Rpc(self.url, directory.name)

    def test_http_429_honors_retry_after(self):
        for header in ("120", "Thu, 01 Jan 1970 00:02:00 GMT"):
            with self.subTest(header=header):
                limited = HTTPError(self.url, 429, "Too Many Requests", {"Retry-After": header}, None)
                with (
                    patch("rpc_evidence.open_request", side_effect=[limited, response(result="0x1")]),
                    patch("rpc_evidence.time.time", return_value=0),
                    patch("rpc_evidence.time.sleep") as sleep,
                ):
                    self.assertEqual(self.client().call("eth_chainId", []), "0x1")
                sleep.assert_called_once_with(120)

    def test_rejects_reply_for_another_request(self):
        with patch("rpc_evidence.open_request", return_value=response(999, result="0x1")) as send:
            with self.assertRaises(RuntimeError):
                self.client().call("eth_chainId", [])
        self.assertEqual(json.loads(send.call_args.args[0].data)["id"], 1)

    def test_rejects_previous_requests_id(self):
        rpc = self.client()
        with patch("rpc_evidence.open_request", side_effect=[
            response(1, result="0x1"), response(1, result="0x1"),
        ]):
            self.assertEqual(rpc.call("eth_chainId", []), "0x1")
            with self.assertRaisesRegex(RuntimeError, "id"):
                rpc.call("eth_blockNumber", [])

    def test_retries_json_rpc_error_429(self):
        limited = response(error={"code": 429, "message": "busy"})
        with (
            patch("rpc_evidence.open_request", side_effect=[limited, response(result="0x1")]),
            patch("rpc_evidence.time.sleep") as sleep,
        ):
            self.assertEqual(self.client().call("eth_chainId", []), "0x1")
        sleep.assert_called_once()
        self.assertGreater(sleep.call_args.args[0], 0)

    def test_permanent_json_rpc_error_is_reported_immediately(self):
        error = response(error={"code": -32602, "message": "Invalid params"})
        with patch("rpc_evidence.open_request", return_value=error), patch("rpc_evidence.time.sleep") as sleep:
            with self.assertRaisesRegex(RuntimeError, "Invalid params"):
                self.client().call("eth_chainId", [])
        sleep.assert_not_called()
