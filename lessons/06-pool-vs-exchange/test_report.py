"""Exercise the report with pinned logs and a price for every requested second."""

import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import markout
from test_events import SWAP, SYNC, USDC, WETH, json_response, log
from test_pricing import candle


def run_report(logs):
    def reply(method, params):
        if method != "eth_getLogs":
            raise AssertionError(method)
        topics = params[0]["topics"][0]
        return [row for row in logs if row["topics"][0] in topics]

    def prices(first, last, *, offline=False):
        return {second: 2_000 * USDC for second in range(first, last + 1)}

    output = io.StringIO()
    with (
        patch.dict(markout.os.environ, RPC_URL="https://primary.invalid", CHECK_RPC_URL="https://check.invalid"),
        patch.object(markout.Rpc, "call", side_effect=reply),
        patch.object(markout, "fetch_prices", side_effect=prices),
        patch.object(sys, "argv", ["markout.py", "--blocks", "3", "--to-block", "12"]),
        redirect_stdout(output),
    ):
        markout.main()
    return output.getvalue()


class ReportTest(unittest.TestCase):
    def test_offline_report_from_two_raw_log_pages_a_header_and_candles(self):
        cache = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(markout, "DATA_DIR", cache))
        self.enterContext(patch.dict(markout.os.environ,
                                     RPC_URL="https://primary.invalid", CHECK_RPC_URL="https://check.invalid"))
        trades = [
            log(SYNC, 10, 100, 0, (2_001 * USDC, WETH)),
            log(SWAP, 10, 100, 1, (2_001 * USDC, 0, 0, WETH)),
        ]
        for row in trades:
            del row["blockTimestamp"]
        block_hash = trades[0]["blockHash"]
        raw_bodies = []

        def serve(request, timeout=60):
            if request.data is not None:
                rpc = json.loads(request.data)
                if rpc["method"] == "eth_getBlockByHash":
                    self.assertEqual(rpc["params"], [block_hash, False])
                    result = {"hash": block_hash, "number": "0xa", "timestamp": "0x64"}
                else:
                    self.assertEqual(rpc["method"], "eth_getLogs")
                    self.assertEqual(rpc["params"], markout.log_params(10, 10))
                    result = trades if request.host == "primary.invalid" else list(reversed(trades))
                payload = {"jsonrpc": "2.0", "id": rpc["id"], "result": result}
            else:
                query = parse_qs(urlsplit(request.full_url).query)
                self.assertEqual((query["startTime"], query["endTime"]), (["27000"], ["399999"]))
                payload = [candle(second, 2_000) for second in range(27, 400)]
            response = json_response(request.full_url, payload)
            raw_bodies.append(response.fp.getvalue())
            return response

        argv = ["markout.py", "--blocks", "1", "--to-block", "10"]
        with (patch("evidence.open_request", side_effect=serve), patch.object(sys, "argv", argv),
              redirect_stdout(io.StringIO()) as online):
            markout.main()
        self.assertRegex(online.getvalue(), r"result with fees\s+1\.000000 USDC")
        self.assertEqual(len(set(raw_bodies)), 4)
        saved = [path.read_bytes() for path in cache.rglob("*") if path.is_file()]
        for body in raw_bodies:
            self.assertIn(body, saved)

        with (patch("evidence.open_request", side_effect=AssertionError("unexpected network request")),
              patch.object(sys, "argv", [*argv, "--offline"])):
            with redirect_stdout(io.StringIO()) as offline:
                markout.main()
            self.assertEqual(online.getvalue(), offline.getvalue())
            for record in sorted(cache.rglob("request.json")):
                with self.subTest(missing=record.parent):
                    saved_record = record.rename(record.with_suffix(".saved"))
                    with self.assertRaisesRegex(RuntimeError, "no complete recorded reply"):
                        markout.main()
                    saved_record.rename(record)

    def test_distance_percentiles_reject_either_zero_reserve(self):
        trades = [
            log(SYNC, 11, 112, 0, (2_000 * USDC, WETH)),
            log(SYNC, 12, 124, 0, (2_003 * USDC, 999 * 10**15)),
            log(SWAP, 12, 124, 1, (3 * USDC, 0, 0, 10**15)),
        ]
        self.assertRegex(run_report(trades), r"90% 25\.0 bps\s+99% 25\.0 bps")
        for reserves in ((0, WETH), (2_100 * USDC, 0)):
            with self.subTest(reserves=reserves), self.assertRaisesRegex(ValueError, "zero reserve"):
                run_report([log(SYNC, 10, 100, 0, reserves), *trades])

    def test_fees_value_both_inputs_then_round_each_swap(self):
        # At 2,000 USDC/WETH each input is worth 250 micro-USDC.
        # Each fee is 1.5 micro-USDC, so the two swaps contribute 1 + 1.
        weth_in = WETH // 8_000_000
        amounts = (250, weth_in, 497, 0)
        logs = [
            log(SYNC, 10, 100, 0, (2_000 * USDC - 247, WETH + weth_in)),
            log(SWAP, 10, 100, 1, amounts),
            log(SYNC, 11, 112, 0, (2_000 * USDC - 494, WETH + 2 * weth_in)),
            log(SWAP, 11, 112, 1, amounts),
        ]
        self.assertRegex(run_report(logs), r"fees on swap inputs\s+0\.000002 USDC")

    def test_small_loss_is_visible_as_a_share_of_pool_value(self):
        logs = [
            log(SYNC, 10, 100, 0, (2_000_000 * USDC, 1_000 * WETH)),
            log(SWAP, 10, 100, 1, (1_999_560_000, 0, 0, WETH)),
        ]
        self.assertIn("-0.0011 bps", run_report(logs))

    def test_price_window_includes_liquidity_before_swap(self):
        logs = [
            log(SYNC, 10, 100, 0, (2_000_000 * USDC, 1_000 * WETH)),
            log(SYNC, 11, 112, 0, (2_100_000 * USDC, 1_050 * WETH)),
            log(SYNC, 12, 400, 0, (2_102_000 * USDC, 1_049 * WETH)),
            log(SWAP, 12, 400, 1, (2_000 * USDC, 0, 0, WETH)),
        ]
        self.assertIn("median 0.0 bps", run_report(logs))

    def test_break_even_swap_has_its_own_volume(self):
        logs = [
            log(SYNC, 10, 100, 0, (2_000_000 * USDC, 1_000 * WETH)),
            log(SYNC, 11, 112, 0, (2_002_000 * USDC, 999 * WETH)),
            log(SWAP, 11, 112, 1, (2_000 * USDC, 0, 0, WETH)),
        ]
        report = run_report(logs)
        self.assertRegex(report, r"break-even swaps\s+1\s+\(100\.0% of swaps, 100\.0% of volume\)")
        self.assertRegex(report, r"swaps the pool gained on\s+0\s+\(0\.0% of swaps, 0\.0% of volume\)")


if __name__ == "__main__":
    unittest.main()
