"""Offline checks for the single-call JSON-RPC reader."""

import io
import json
import unittest
from unittest.mock import call, patch
from urllib.error import HTTPError

from payments import Rpc


def response(request_id, **fields):
    return io.BytesIO(json.dumps({"jsonrpc": "2.0", "id": request_id, **fields}).encode())


@patch("payments.time.sleep")
@patch("payments.urllib.request.urlopen")
class RpcTest(unittest.TestCase):
    def setUp(self):
        self.rpc = Rpc("https://example.invalid")

    @patch("payments.time.time", return_value=0)
    def test_http_429_waits_for_retry_after(self, _clock, open_url, sleep):
        cases = [("120", 120), ("Thu, 01 Jan 1970 00:02:00 GMT", 120), ("1", 2), ("invalid", 2)]
        for request_id, (header, delay) in enumerate(cases, start=1):
            with self.subTest(header=header):
                sleep.reset_mock()
                limited = HTTPError(self.rpc.url, 429, "rate limited", {"Retry-After": header}, None)
                open_url.side_effect = [limited, response(request_id, result="0x1")]
                self.assertEqual(self.rpc.call("eth_chainId", []), "0x1")
                sleep.assert_called_once_with(delay)

    def test_rejects_wrong_response_id(self, open_url, sleep):
        open_url.return_value = response(999, result="0x1")
        with self.assertRaises(RuntimeError):
            self.rpc.call("eth_chainId", [])
        self.assertEqual(json.loads(open_url.call_args.args[0].data)["id"], 1)
        sleep.assert_not_called()

    def test_rpc_429_retries_same_request(self, open_url, sleep):
        open_url.side_effect = [
            response(1, error={"code": 429, "message": "busy"}),
            response(1, result="0x1"),
            response(2, result="0x2"),
        ]
        self.assertEqual(self.rpc.call("eth_chainId", []), "0x1")
        self.assertEqual(self.rpc.call("eth_blockNumber", []), "0x2")
        self.assertEqual([json.loads(args.args[0].data)["id"] for args in open_url.call_args_list],
                         [1, 1, 2])
        sleep.assert_called_once_with(2)

    def test_rpc_rate_limit_uses_existing_retry_budget(self, open_url, sleep):
        open_url.side_effect = [
            response(1, error={"code": -32000, "message": "Too many requests"}) for _ in range(4)
        ]
        with self.assertRaisesRegex(RuntimeError, "Too many requests"):
            self.rpc.call("eth_chainId", [])
        self.assertEqual(sleep.call_args_list, [call(2), call(4), call(8)])

    def test_other_rpc_error_fails_immediately(self, open_url, sleep):
        open_url.return_value = response(1, error={"code": -32602, "message": "Invalid params"})
        with self.assertRaisesRegex(RuntimeError, "Invalid params"):
            self.rpc.call("eth_chainId", [])
        sleep.assert_not_called()
