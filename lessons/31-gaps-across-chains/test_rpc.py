import io
import json
import unittest
from contextlib import redirect_stderr
from unittest.mock import patch
from urllib.error import HTTPError

from gaps import Chain


class RpcTests(unittest.TestCase):
    def test_rejects_wrong_response_id(self):
        chain = Chain("ethereum", offline=False)
        for reply_id in (999, True, None):
            reply = io.StringIO(json.dumps({"jsonrpc": "2.0", "id": reply_id, "result": "0x1"}))
            with (
                self.subTest(reply_id=reply_id),
                patch("gaps.urllib.request.urlopen", return_value=reply) as send,
                patch("gaps.time.sleep"),
            ):
                with self.assertRaisesRegex(ValueError, "response ID"):
                    chain.rpc("eth_chainId", [])
                self.assertEqual(json.loads(send.call_args.args[0].data)["id"], 1)

    def test_429_honors_retry_after_seconds_and_http_date(self):
        chain = Chain("ethereum", offline=False)
        for header, expected in (
            ("120", 120),
            ("Thu, 01 Jan 1970 00:02:00 GMT", 120),
            ("Thu, 01 Jan 1970 00:00:01 GMT", 2),
            ("invalid date", 2),
        ):
            refused = HTTPError(chain.url, 429, "rate limit", {"Retry-After": header}, None)
            reply = io.StringIO('{"jsonrpc":"2.0","id":1,"result":"0x1"}')
            with (
                self.subTest(header=header),
                patch("gaps.urllib.request.urlopen", side_effect=[refused, reply]),
                patch("gaps.time.time", return_value=0),
                patch("gaps.time.sleep") as sleep,
                redirect_stderr(io.StringIO()),
            ):
                self.assertEqual(chain.rpc("eth_chainId", []), "0x1")
                sleep.assert_any_call(expected)


if __name__ == "__main__":
    unittest.main()
