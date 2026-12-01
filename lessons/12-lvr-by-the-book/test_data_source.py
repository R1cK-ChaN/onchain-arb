"""Offline checks of the pinned pool, saved source pages and Binance candle intervals."""

import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import data_source
import lvr
from evidence import MissingEvidence


def pair_log(index, topic, words):
    return {"logIndex": index, "address": data_source.POOL, "topics": [topic],
            "data": "0x" + "".join(f"{word:064x}" for word in words)}


def block_hash(block):
    return f"0x{block:064x}"


def sqd_header(block, second):
    return {"number": block, "timestamp": second, "hash": block_hash(block)}


def rpc_header(block, second):
    return {"number": hex(block), "timestamp": hex(second), "hash": block_hash(block)}


def rpc_result(request_id, result):
    return json.dumps({"jsonrpc": "2.0", "id": request_id, "result": result}).encode()


def reserves_result(reserves, pair=data_source.POOL, token0=data_source.USDC, token1=data_source.WETH):
    # aggregate3 returns (success, bytes) for token0, token1, reserves and getPair.
    words = (
        32, 4, 128, 256, 384, 576,
        1, 64, 32, int(token0, 16),
        1, 64, 32, int(token1, 16),
        1, 64, 96, *reserves, 123,
        1, 64, 32, int(pair, 16),
    )
    return "0x" + "".join(f"{word:064x}" for word in words)


class PinnedReservesTest(unittest.TestCase):
    block = 26_499_413
    header = data_source.Block(block, 123, block_hash(block), [])
    reserves = [8_390_363_145_062, 4_926_546_758_075_863_699_231]

    def reply(self, **kwargs):
        return Mock(side_effect=[
            rpc_result(self.block, rpc_header(self.block, 123)),
            rpc_result(self.block, reserves_result(self.reserves, **kwargs)),
        ])

    def test_decode_reserves_and_look_up_pair_in_one_hash_pinned_call(self):
        read = self.reply()
        self.assertEqual(data_source.pinned_reserves(read, data_source.RPC, self.header), self.reserves)
        self.assertEqual(read.call_args_list[0].args[1]["params"], [hex(self.block), False])
        _, request = read.call_args.args
        query, tag = request["params"]
        self.assertEqual((request["method"], query["to"], tag),
                         ("eth_call", data_source.MULTICALL3,
                          {"blockHash": block_hash(self.block), "requireCanonical": True}))
        calldata = bytes.fromhex(query["data"][10:])  # skip the aggregate3 selector
        factory_call = int.from_bytes(calldata[160:192], "big") + 64
        self.assertEqual(calldata[factory_call + 12:factory_call + 32].hex(),
                         "5c69bee701ef814a2b6a3edd4b1652cb9cc5aa6f")
        self.assertEqual(int.from_bytes(calldata[factory_call + 96:factory_call + 128], "big"), 68)
        args = "e6a43905" + data_source.USDC[2:].zfill(64) + data_source.WETH[2:].zfill(64)
        self.assertEqual(calldata[factory_call + 128:factory_call + 196].hex(), args)

    def test_rejects_wrong_factory_pair_even_with_matching_token_order(self):
        with self.assertRaisesRegex(RuntimeError, "factory"):
            data_source.pinned_reserves(self.reply(pair="0x1234"), data_source.RPC, self.header)

    def test_rejects_reversed_token_order(self):
        read = self.reply(token0=data_source.WETH, token1=data_source.USDC)
        with self.assertRaisesRegex(RuntimeError, "token order"):
            data_source.pinned_reserves(read, data_source.RPC, self.header)

    def test_rejects_another_header_before_reading_reserves(self):
        header = rpc_header(self.block, 123)
        for field, value in (("hash", block_hash(8)), ("number", "0x1"), ("timestamp", "0xf")):
            with self.subTest(field=field), self.assertRaisesRegex(RuntimeError, "header"):
                read = Mock(return_value=rpc_result(self.block, {**header, field: value}))
                data_source.pinned_reserves(read, data_source.RPC, self.header)
            read.assert_called_once()


class ExampleWindow:
    """Two measured blocks with an intermediate update and one paired swap."""

    def __init__(self):
        price, weth = 2_000 * lvr.USDC_UNIT, lvr.WETH_UNIT
        self.initial = self.final = (price, weth)
        self.flows = [1004, 0, 1000, 0]
        self.times = {9: 88, 10: 100, 11: 112}
        self.sqd = [{"header": sqd_header(b, t)} for b, t in self.times.items()]
        self.sqd[1]["logs"] = [pair_log(4, data_source.SYNC, [2_200 * lvr.USDC_UNIT, weth])]
        self.sqd[2]["logs"] = [pair_log(4, data_source.SYNC, self.final),
                               pair_log(5, data_source.SWAP, self.flows)]
        self.logs = [
            {**event, "logIndex": hex(event["logIndex"]), "blockNumber": hex(b),
             "blockHash": block_hash(b)} for b, row in enumerate(self.sqd, 9)
            for event in row.get("logs", [])
        ]
        self.refuse_publicnode = False

    def open_request(self, request, timeout):
        url = request.full_url
        payload = json.loads(request.data) if request.data else None
        status = 200
        if url == data_source.SQD:
            assert (payload["fromBlock"], payload["toBlock"]) == (9, 11)
            assert payload["fields"]["block"]["hash"]
            body = b"\n".join(json.dumps(row).encode() for row in self.sqd)
        elif url == data_source.RPC:
            block = payload["id"]
            if payload["method"] == "eth_getBlockByNumber":
                assert payload["params"] == [hex(block), False]
                result = rpc_header(block, self.times[block])
            else:
                assert payload["method"] == "eth_call"
                assert payload["params"][1] == {"blockHash": block_hash(block), "requireCanonical": True}
                result = reserves_result(self.initial if block == 9 else self.final)
            body = rpc_result(block, result)
        elif url in (data_source.LOG_RPC, data_source.ARCHIVE_RPC):
            assert payload["params"] == [{"address": data_source.POOL, "fromBlock": "0xa",
                                          "toBlock": "0xb", "topics": [[data_source.SYNC, data_source.SWAP]]}]
            if url == data_source.LOG_RPC and self.refuse_publicnode:
                body, status = b"historical range refused", 403
            else:
                body = rpc_result(payload["id"], self.logs[::-1])
        else:
            assert url == (f"{data_source.BINANCE}?symbol=ETHUSDC&interval=1s&startTime=87000"
                           "&endTime=112999&limit=1000")
            body = json.dumps([[s * 1000, "2000", "2000", "2000", "2000", "1", s * 1000 + 999]
                               for s in range(87, 113)]).encode()
        response = io.BytesIO(body)
        response.status, response.headers = status, {}
        return response


class ReplayTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        self.enterContext(patch.object(data_source, "DATA", self.data))
        self.example = ExampleWindow()
        self.network = self.enterContext(patch("evidence.open_request", side_effect=self.example.open_request))

    def test_record_then_replay_from_raw_alone(self):
        # An old derived candle could have been saved before its second closed.
        (self.data / "ethusdc-1s-87-112.json").write_text("[0]")
        with self.assertRaises(MissingEvidence):
            data_source.load_window(10, 11, offline=True)
        self.example.refuse_publicnode = True
        online = data_source.load_window(10, 11)
        self.assertEqual(self.network.call_count, 8)  # SQD, 4 state, refusal, log page and candles.
        self.network.side_effect = AssertionError("offline HTTP request")
        self.assertEqual(data_source.load_window(10, 11, offline=True), online)
        opening, times, syncs, prices = online
        self.assertEqual(opening, self.example.initial)
        self.assertEqual(times, self.example.times)
        self.assertEqual(syncs[-1], (11, 4, *self.example.final, self.example.flows))
        self.assertEqual(prices, dict.fromkeys(range(87, 113), opening[0]))
        for stream, expected in ((syncs, (1, 1, 1)), (syncs[1:], (0, 1, 0))):
            reading = lvr.compare(opening, times, stream, prices)["block"]
            self.assertEqual((reading.full.other, reading.full.swaps, reading.arb_blocks), expected)

    def check_both_reject(self, expression):
        with self.assertRaisesRegex(RuntimeError, expression):
            data_source.load_window(10, 11)
        self.network.side_effect = AssertionError("offline HTTP request")
        with self.assertRaisesRegex(RuntimeError, expression):
            data_source.load_window(10, 11, offline=True)

    def test_missing_intermediate_sync_despite_matching_final_reserves(self):
        self.example.sqd[1]["logs"].clear()
        self.check_both_reject("disagree.*10")

    def test_each_swap_amount_checked_even_if_signed_net_matches(self):
        self.example.logs[-1]["data"] = pair_log(5, data_source.SWAP, [1005, 0, 1001, 0])["data"]
        self.check_both_reject("disagree.*11")

    def test_both_streams_match_but_final_reserves_do_not(self):
        self.example.final = (1, 2)
        self.check_both_reject(r"getReserves\(\).*11")

    def test_rejects_different_log_block_hash(self):
        self.example.logs[0]["blockHash"] = block_hash(99)
        self.check_both_reject("hash.*10")

    def test_offline_requires_raw_rpc_log_page(self):
        original = self.example.open_request

        def interrupted(request, timeout):
            if request.full_url == data_source.LOG_RPC:
                raise KeyboardInterrupt
            return original(request, timeout)

        self.network.side_effect = interrupted
        with self.assertRaises(KeyboardInterrupt):
            data_source.load_window(10, 11)
        self.network.side_effect = AssertionError("offline HTTP request")
        with self.assertRaises(MissingEvidence):
            data_source.load_window(10, 11, offline=True)
        self.network.reset_mock(side_effect=True)
        self.network.side_effect = original
        data_source.load_window(10, 11)
        self.assertEqual(self.network.call_count, 2)  # Only the missing log and candle pages.


class DataSourceTest(unittest.TestCase):
    def test_stream_cannot_skip_a_block_even_if_the_other_block_has_no_logs(self):
        page = b"\n".join(json.dumps({"header": sqd_header(b, t)}).encode()
                          for b, t in ((91, 120), (93, 144)))
        with self.assertRaisesRegex(RuntimeError, "92"):
            data_source.sqd_rows(Mock(return_value=page), 91, 93)

    def test_stream_attaches_gross_same_token_flows_to_the_preceding_sync(self):
        flows = [1004, 0, 1000, 0]
        standalone = pair_log(1, data_source.SYNC, [10000, 5000])
        sync_log = pair_log(7, data_source.SYNC, [10004, 5000])
        swap_log = pair_log(8, data_source.SWAP, flows)
        page = {"header": sqd_header(91, 120), "logs": [swap_log, sync_log, standalone]}
        read = Mock(return_value=json.dumps(page).encode())
        expected = [[1, 10000, 5000, None], [7, 10004, 5000, flows]]
        self.assertEqual(data_source.sqd_rows(read, 91, 91)[0].events, expected)
        self.assertEqual(set(read.call_args.args[1]["logs"][0]["topic0"]), {data_source.SYNC, data_source.SWAP})
        page["logs"] = [standalone, swap_log]
        with self.assertRaisesRegex(RuntimeError, "preceding Sync"):
            data_source.sqd_rows(Mock(return_value=json.dumps(page).encode()), 91, 91)

    def test_binance_rejects_a_short_page_and_a_duplicate_second(self):
        row = [1000, "2000.00", "2000.00", "2000.00", "2000.00", "0", 1999]
        for rows in ([row], [row, row]):
            with self.subTest(rows=rows), self.assertRaisesRegex(RuntimeError, "Binance"):
                data_source.price_page(Mock(return_value=json.dumps(rows).encode()), 1, 2)

    def test_binance_close_must_belong_to_the_requested_second(self):
        row = [1000, "1999.00", "2001.00", "1999.00", "2001.00", "1", 2999]
        with self.assertRaisesRegex(RuntimeError, "Binance"):
            data_source.price_page(Mock(return_value=json.dumps([row]).encode()), 1, 1)

    def test_last_candle_must_close_before_fetch(self):
        row = [100000, "210", "210", "210", "210", "1", 100999]
        read = Mock(return_value=json.dumps([row]).encode())
        with patch("data_source.time.time", return_value=100.500) as now:
            with self.assertRaisesRegex(ValueError, "candle"):
                data_source.price_page(read, 100, 100)
            read.assert_not_called()
            now.return_value = 101
            self.assertEqual(data_source.price_page(read, 100, 100), [210_000_000])

    def test_wrong_rpc_response_id_is_not_a_provider_refusal(self):
        read = Mock(return_value=rpc_result(500, []))
        rows = [data_source.Block(b, b, block_hash(b), []) for b in (9, 10)]
        with self.assertRaisesRegex(RuntimeError, "response id"):
            data_source.check_rpc_logs(read, rows, None)
        read.assert_called_once()


if __name__ == "__main__":
    unittest.main()
