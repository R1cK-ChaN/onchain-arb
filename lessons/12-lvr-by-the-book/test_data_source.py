"""Offline checks of the pinned pool, its events and Binance candle intervals."""

import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

import data_source
import lvr


def pair_log(index, topic, words):
    return {"logIndex": index, "topics": [topic],
            "data": "0x" + "".join(f"{word:064x}" for word in words)}


def opening_reply(pair=data_source.POOL, token0=data_source.USDC, token1=data_source.WETH):
    # aggregate3 returns (success, bytes) for token0, token1, reserves and getPair.
    words = (
        32, 4, 128, 256, 384, 576,
        1, 64, 32, int(token0, 16),
        1, 64, 32, int(token1, 16),
        1, 64, 96, 8_390_363_145_062, 4_926_546_758_075_863_699_231, 123,
        1, 64, 32, int(pair, 16),
    )
    return json.dumps({"result": "0x" + "".join(f"{word:064x}" for word in words)}).encode()


class OpeningReservesTest(unittest.TestCase):
    def test_decode_reserves_and_look_up_pair_in_one_pinned_call(self):
        block = 26_499_413
        with patch.object(data_source, "read_url", return_value=opening_reply()) as rpc:
            self.assertEqual(data_source.opening_reserves(block),
                             [8_390_363_145_062, 4_926_546_758_075_863_699_231])
        rpc.assert_called_once()
        _, request = rpc.call_args.args
        query, tag = request["params"]
        self.assertEqual((request["method"], query["to"], tag),
                         ("eth_call", data_source.MULTICALL3, hex(block)))
        calldata = bytes.fromhex(query["data"][10:])  # skip the aggregate3 selector
        factory_call = int.from_bytes(calldata[160:192], "big") + 64
        self.assertEqual(calldata[factory_call + 12:factory_call + 32].hex(),
                         "5c69bee701ef814a2b6a3edd4b1652cb9cc5aa6f")
        self.assertEqual(int.from_bytes(calldata[factory_call + 96:factory_call + 128], "big"), 68)
        args = "e6a43905" + data_source.USDC[2:].zfill(64) + data_source.WETH[2:].zfill(64)
        self.assertEqual(calldata[factory_call + 128:factory_call + 196].hex(), args)

    def test_rejects_wrong_factory_pair_even_with_matching_token_order(self):
        with patch.object(data_source, "read_url", return_value=opening_reply(pair="0x1234")):
            with self.assertRaisesRegex(RuntimeError, "factory"):
                data_source.opening_reserves(26_499_413)

    def test_rejects_reversed_token_order(self):
        reply = opening_reply(token0=data_source.WETH, token1=data_source.USDC)
        with patch.object(data_source, "read_url", return_value=reply):
            with self.assertRaisesRegex(RuntimeError, "token order"):
                data_source.opening_reserves(26_499_413)


class DataSourceTest(unittest.TestCase):
    def test_missing_intermediate_sync_despite_matching_final_reserves(self):
        price, weth = 2_000 * lvr.USDC_UNIT, lvr.WETH_UNIT
        writes = [pair_log(4, data_source.SYNC, [reserve * lvr.USDC_UNIT, weth])
                  for reserve in (2_200, 2_000)]
        rpc_logs = [{**event, "blockNumber": hex(block), "logIndex": "0x4",
                     "address": data_source.POOL} for block, event in enumerate(writes, 10)]
        headers = [{"header": {"number": block, "timestamp": second}, "logs": []}
                   for block, second in ((9, 88), (10, 100), (11, 112))]
        headers[2]["logs"] = [writes[1]]

        def read(url, request):
            if url == data_source.SQD:
                return b"\n".join(json.dumps(row).encode() for row in headers)
            self.assertEqual(url, data_source.LOG_RPC)
            self.assertEqual(request["method"], "eth_getLogs")
            self.assertEqual(request["params"], [{
                "fromBlock": "0xa", "toBlock": "0xb", "address": data_source.POOL,
                "topics": [[data_source.SYNC, data_source.SWAP]],
            }])
            return json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": rpc_logs[::-1]}).encode()

        with (
            tempfile.TemporaryDirectory() as directory, patch.object(data_source, "DATA", Path(directory)),
            patch.object(data_source, "read_url", side_effect=read),
            patch.object(data_source, "opening_reserves", return_value=[price, weth]),
            patch.object(data_source, "price_page", side_effect=lambda low, high: [price] * (high - low + 1)),
        ):
            with self.assertRaisesRegex(RuntimeError, "disagree.*10"):
                data_source.load_window(10, 11)
            headers[1]["logs"] = [writes[0]]
            opening, times, syncs, prices = data_source.load_window(10, 11)
            for stream, expected in ((syncs, (2, 1)), (syncs[1:], (1, 0))):
                reading = lvr.compare(opening, times, stream, prices)["block"]
                self.assertEqual((reading.full.other, reading.arb_blocks), expected)

    def test_offline_requires_matching_rpc_log_page(self):
        flows = [1004, 0, 1000, 0]
        sync = pair_log(7, data_source.SYNC, [10004, 5000])
        swap = pair_log(8, data_source.SWAP, flows)
        events = [[7, 10004, 5000, flows]]
        with (
            tempfile.TemporaryDirectory() as directory, patch.object(data_source, "DATA", Path(directory)),
            patch.object(data_source, "read_url", side_effect=AssertionError("unexpected network read")),
        ):
            cache = Path(directory)
            (cache / "factory-reserves-9.json").write_text("[10000,5000]")
            sqd_cache = cache / "sync-swaps-9-10.json"
            rows = [[9, 88, []], [10, 100, events]]
            sqd_cache.write_text(json.dumps(rows))
            (cache / "ethusdc-1s-closed-87-100.json").write_text(json.dumps([1] * 14))
            with self.assertRaisesRegex(RuntimeError, "missing cached.*0xa"):
                data_source.load_window(10, 10, offline=True)
            rpc_logs = [{**log, "logIndex": hex(log["logIndex"]), "blockNumber": "0xa",
                         "address": data_source.POOL} for log in (swap, sync)]
            page = {"jsonrpc": "2.0", "id": 23, "result": rpc_logs}
            (cache / "usdc-weth-sync-swap-0xa-0xa.json").write_text(json.dumps(page))
            self.assertEqual(data_source.load_window(10, 10, offline=True)[2],
                             [(10, 7, 10004, 5000, flows)])
            events[0][3] = [1005, 0, 1001, 0]
            sqd_cache.write_text(json.dumps(rows))
            with self.assertRaisesRegex(RuntimeError, "disagree.*10"):
                data_source.load_window(10, 10, offline=True)

    def test_stream_cannot_skip_a_block_even_if_the_other_block_has_no_logs(self):
        page = b'{"header":{"number":91,"timestamp":120}}\n{"header":{"number":93,"timestamp":144}}'
        with patch.object(data_source, "read_url", return_value=page):
            with self.assertRaisesRegex(RuntimeError, "92"):
                data_source.sqd_rows(91, 93)

    def test_stream_attaches_gross_same_token_flows_to_the_preceding_sync(self):
        swap = "0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822"

        flows = [1004, 0, 1000, 0]
        standalone = pair_log(1, data_source.SYNC, [10000, 5000])
        sync_log = pair_log(7, data_source.SYNC, [10004, 5000])
        swap_log = pair_log(8, swap, flows)
        page = {"header": {"number": 91, "timestamp": 120}, "logs": [swap_log, sync_log, standalone]}
        with patch.object(data_source, "read_url", return_value=json.dumps(page).encode()) as read:
            expected = [[1, 10000, 5000, None], [7, 10004, 5000, flows]]
            self.assertEqual(data_source.sqd_rows(91, 91), [[91, 120, expected]])
            self.assertEqual(set(read.call_args.args[1]["logs"][0]["topic0"]), {data_source.SYNC, swap})
        # An earlier Sync in the same block cannot account for this Swap.
        page["logs"] = [standalone, swap_log]
        with patch.object(data_source, "read_url", return_value=json.dumps(page).encode()):
            with self.assertRaisesRegex(RuntimeError, "preceding Sync"):
                data_source.sqd_rows(91, 91)

    def test_binance_rejects_a_short_page_and_a_duplicate_second(self):
        row = [1000, "2000.00", "2000.00", "2000.00", "2000.00", "0", 1999]
        for rows in ([row], [row, row]):
            with self.subTest(rows=rows), patch.object(
                data_source, "read_url", return_value=json.dumps(rows).encode()
            ):
                with self.assertRaisesRegex(RuntimeError, "Binance"):
                    data_source.price_page(1, 2)

    def test_binance_close_must_belong_to_the_requested_second(self):
        row = [1000, "1999.00", "2001.00", "1999.00", "2001.00", "1", 2999]
        with patch.object(data_source, "read_url", return_value=json.dumps([row]).encode()):
            with self.assertRaisesRegex(RuntimeError, "Binance"):
                data_source.price_page(1, 1)

    def test_last_candle_must_close_before_fetch(self):
        row = [100000, "200", "200", "200", "200", "1", 100999]
        with (
            patch("data_source.time.time", return_value=100.500) as now,
            patch.object(data_source, "read_url", return_value=json.dumps([row]).encode()) as read,
        ):
            with self.assertRaisesRegex(ValueError, "candle"):
                data_source.price_page(100, 100)
            read.assert_not_called()

            now.return_value = 101
            row[2] = row[4] = "210"
            read.return_value = json.dumps([row]).encode()
            self.assertEqual(data_source.price_page(100, 100), [210_000_000])

    def test_window_replaces_legacy_candle_page_before_offline_replay(self):
        rows = [[s * 1000, "210", "210", "210", "210", "1", s * 1000 + 999]
                for s in (98, 99, 100)]
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(data_source, "DATA", Path(directory)),
            patch.object(data_source, "opening_reserves", return_value=[1, 1]),
            patch.object(data_source, "chain_rows", return_value=[[1, 99, []], [2, 100, []]]),
            patch("data_source.time.time", return_value=101.100),
            patch.object(data_source, "read_url", return_value=json.dumps(rows).encode()) as read,
        ):
            # The old format could save 200 as the close while second 100 was in progress.
            (Path(directory) / "ethusdc-1s-98-100.json").write_text("[210000000,210000000,200000000]")
            for offline in (False, True):
                with self.subTest(offline=offline):
                    prices = data_source.load_window(2, 2, offline=offline)[3]
                    self.assertEqual(prices[100], 210_000_000)
            read.assert_called_once()

    def test_rate_limit_honors_retry_after_before_reading_again(self):
        url = "https://example.invalid/"
        retry_date = "Thu, 01 Jan 1970 00:02:00 GMT"
        for header, now, delay in (
            ("120", 0, 120),
            (retry_date, 0, 120),
            (retry_date, 90.5, 29.5),
            (retry_date, 121, 2),
            ("invalid", 0, 2),
        ):
            limited = urllib.error.HTTPError(url, 429, "Rate limit", {"Retry-After": header}, None)
            with (
                self.subTest(header=header, now=now),
                patch("data_source.urllib.request.urlopen", side_effect=[limited, io.BytesIO(b"ok")]) as open_url,
                patch("data_source.time.time", return_value=now),
                patch("data_source.time.sleep") as sleep,
            ):
                self.assertEqual(data_source.read_url(url), b"ok")
                sleep.assert_called_once_with(delay)
                self.assertEqual(open_url.call_count, 2)


if __name__ == "__main__":
    unittest.main()
