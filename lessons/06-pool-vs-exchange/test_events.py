"""Offline checks for reading Sync and Swap logs from a pinned window."""

import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import markout

USDC = 10**6
WETH = 10**18
SYNC = "0x1c411e9a96e071241c2f21f7726b17ae89e3cab4c78be50e062b03a9fffbbad1"
SWAP = "0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822"


def log(topic, block, timestamp, index, amounts):
    return {
        "blockNumber": hex(block),
        "blockHash": f"0x{block:064x}",
        "blockTimestamp": hex(timestamp),
        "transactionIndex": "0x4",
        "transactionHash": f"0x{block * 10 + 4:064x}",
        "logIndex": hex(index),
        "address": markout.POOL,
        "topics": [topic],
        "data": "0x" + "".join(f"{amount:064x}" for amount in amounts),
    }


def second_source(logs):
    rpc = Mock(url="https://check.invalid")
    rpc.call.return_value = logs
    return rpc


def read_window(logs, end, checked=None):
    rpc = Mock(url="https://primary.invalid")
    rpc.call.return_value = [row for row in reversed(logs) if int(row["blockNumber"], 16) <= end]
    check_rpc = second_source([row for row in (logs if checked is None else checked)
                               if int(row["blockNumber"], 16) <= end])
    result = markout.fetch_events(rpc, 10, end, 100, check_rpc=check_rpc)
    for source in (rpc, check_rpc):
        source.call.assert_called_once_with("eth_getLogs", [{
            "address": markout.POOL, "topics": [[SYNC, SWAP]], "fromBlock": "0xa", "toBlock": hex(end),
        }])
    return result


class EventTest(unittest.TestCase):
    def test_rejects_missing_intermediate_sync(self):
        writes = [log(SYNC, 10, 100, 0, (2_100 * USDC, WETH)),
                  log(SYNC, 11, 112, 0, (2_000 * USDC, WETH))]
        syncs, _ = read_window(writes, 11)
        self.assertEqual((len(syncs), max(markout.distance_bps(row, 2_000 * USDC) for row in syncs)),
                         (2, 500))
        for primary, checked in ((writes[1:], writes), (writes, writes[1:])):
            with self.subTest(primary=len(primary)), self.assertRaisesRegex(RuntimeError, "disagree"):
                read_window(primary, 11, checked)

    def test_checks_log_identity_and_payload_but_allows_provider_metadata(self):
        row = log(SYNC, 10, 100, 0, (2_100 * USDC, WETH))
        other = dict(row)
        del other["blockTimestamp"]
        self.assertEqual(len(read_window([row], 10, [other])[0]), 1)
        for changes in ({"transactionHash": "0x" + "1" * 64},
                        {"data": log(SYNC, 10, 100, 0, (2_000 * USDC, WETH))["data"]}):
            with self.subTest(changes=changes), self.assertRaisesRegex(RuntimeError, "disagree"):
                read_window([row], 10, [{**other, **changes}])

    def test_rejects_same_provider_for_independent_read(self):
        rpc = markout.Rpc("https://primary.invalid")
        with (patch.dict(markout.os.environ, {"CHECK_RPC_URL": rpc.url + "/"}),
              patch.object(markout.Rpc, "call", return_value=[]) as call):
            with self.assertRaisesRegex(ValueError, "different"):
                markout.fetch_events(rpc, 10, 11, 2)
            call.assert_not_called()

    def test_checker_covers_empty_and_partial_pages(self):
        opening = log(SYNC, 10, 100, 0, (2_100 * USDC, WETH))
        closing = log(SYNC, 211, 2600, 0, (2_000 * USDC, WETH))
        rpc = Mock(url="https://primary.invalid")
        rpc.call.return_value = [closing, opening]
        checker = second_source([])
        checker.call.side_effect = [[opening], [], [closing]]
        syncs, _ = markout.fetch_events(rpc, 10, 211, 3000, check_rpc=checker)
        self.assertEqual([event["block"] for event in syncs], [10, 211])
        rpc.call.assert_called_once()
        ranges = [(int(query["fromBlock"], 16), int(query["toBlock"], 16))
                  for call in checker.call.call_args_list for query in call.args[1]]
        self.assertEqual(ranges, [(10, 109), (110, 209), (210, 211)])

    def test_swap_requires_a_unique_index_and_its_preceding_sync(self):
        sync = log(SYNC, 123, 100, 0, (1000, 1000))
        swap = log(SWAP, 123, 100, 1, (100, 0, 0, 1))
        rpc = Mock(url="https://primary.invalid")
        for case, rows, reason in [
            ("repeated Swap", [sync, swap, swap], "duplicate"),
            ("repeated Sync", [sync, sync, swap], "duplicate"),
            ("missing Sync", [swap], "preceding Sync"),
            ("index gap", [sync, dict(swap, logIndex="0x2")], "preceding Sync"),
            ("other transaction", [sync, dict(swap, transactionIndex="0x5")], "preceding Sync"),
            ("other block", [sync, dict(swap, blockNumber="0x7c")], "preceding Sync"),
        ]:
            with self.subTest(case=case):
                rpc.call.return_value = rows
                with self.assertRaisesRegex(RuntimeError, reason):
                    markout.fetch_events(rpc, 123, 124, 2, check_rpc=second_source(rows))

    def fallback_log(self):
        row = log(SYNC, 10, 100, 2, (2_000 * USDC, WETH))
        del row["blockTimestamp"]
        row["blockHash"] = "0x" + "a" * 64
        return row

    def rpc_responses(self, results, cache):
        results = iter(results)

        def reply(request, timeout):
            request_id = json.loads(request.data)["id"]
            return io.BytesIO(json.dumps({"jsonrpc": "2.0", "id": request_id,
                                          "result": next(results)}).encode())

        self.enterContext(patch.object(markout, "DATA_DIR", cache))
        self.enterContext(patch.dict(markout.os.environ, CHECK_RPC_URL="https://check.invalid"))
        return self.enterContext(patch.object(markout.urllib.request, "urlopen", side_effect=reply))

    def test_disagreeing_pages_are_refetched_then_replayed_offline(self):
        writes = [log(SYNC, 10, 100, 0, (2_100 * USDC, WETH)),
                  log(SYNC, 11, 112, 0, (2_000 * USDC, WETH))]
        cache = Path(self.enterContext(TemporaryDirectory()))
        endpoint = self.rpc_responses([writes[1:], writes, writes, writes], cache)
        primary = markout.Rpc("https://primary.invalid")
        with self.assertRaisesRegex(RuntimeError, "disagree"):
            markout.fetch_events(primary, 10, 11, 2)
        expected = markout.fetch_events(primary, 10, 11, 2)
        self.assertEqual([row["block"] for row in expected[0]], [10, 11])
        self.assertEqual(markout.fetch_events(primary, 10, 11, 2), expected)
        path = cache / markout.log_cache_name(primary.url, markout.log_params(10, 11))
        reply = json.loads(path.read_text())
        reply["result"] = writes[1:]
        path.write_text(json.dumps(reply))
        with self.assertRaisesRegex(RuntimeError, "disagree"):
            markout.fetch_events(primary, 10, 11, 2)
        self.assertEqual(endpoint.call_count, 4)

    def test_timestamp_fallback_rejects_another_header_at_the_same_height(self):
        row = self.fallback_log()
        other_header = {"hash": "0x" + "b" * 64, "timestamp": hex(112), "number": "0xa"}
        cache = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(markout, "DATA_DIR", cache))
        rpc = Mock(url="https://primary.invalid")
        rpc.call.side_effect = [[row], other_header]
        with self.assertRaisesRegex(RuntimeError, "hash"):
            markout.fetch_events(rpc, 10, 10, 1, check_rpc=second_source([row]))
        self.assertEqual(rpc.call.call_args.args, ("eth_getBlockByHash", [row["blockHash"], False]))
        self.assertFalse((cache / "block-0xa.json").exists())

    def test_timestamp_fallback_reuses_an_inline_timestamp_for_the_same_hash(self):
        row = self.fallback_log()
        first = dict(row, blockTimestamp=hex(100), logIndex="0x0")
        for second in (row, dict(row, blockTimestamp=None)):
            with self.subTest(second=second):
                rpc = Mock(url="https://primary.invalid")
                rpc.call.side_effect = [[first, second]]
                syncs, _ = markout.fetch_events(rpc, 10, 10, 1, check_rpc=second_source([first, second]))
                self.assertEqual([s["timestamp"] for s in syncs], [100, 100])
                self.assertEqual(rpc.call.call_count, 1)

    def test_missing_header_is_requested_again_then_replayed_from_cache(self):
        row = self.fallback_log()
        header = {"hash": row["blockHash"], "timestamp": hex(100), "number": "0xa"}
        cache = Path(self.enterContext(TemporaryDirectory()))
        endpoint = self.rpc_responses([[row], [row], None, header], cache)
        with self.subTest(run=1), self.assertRaisesRegex(RuntimeError, "no result"):
            markout.fetch_events(markout.Rpc("https://rpc.invalid"), 10, 10, 1)
        self.assertFalse((cache / "block-0xa.json").exists())
        for run in (2, 3):
            with self.subTest(run=run):
                syncs, _ = markout.fetch_events(markout.Rpc("https://rpc.invalid"), 10, 10, 1)
                self.assertEqual(syncs[0]["timestamp"], 100)
        self.assertEqual(endpoint.call_count, 4)

    def test_replay_refetches_a_null_or_wrong_hash_in_an_old_header_cache(self):
        row = self.fallback_log()
        header = {"hash": row["blockHash"], "timestamp": hex(100), "number": "0xa"}
        for stale in (None, dict(header, hash="0x" + "b" * 64, timestamp=hex(112))):
            with self.subTest(stale=stale):
                cache = Path(self.enterContext(TemporaryDirectory()))
                (cache / "block-0xa.json").write_text(json.dumps({"result": stale}))
                endpoint = self.rpc_responses([[row], [row], header], cache)
                syncs, _ = markout.fetch_events(markout.Rpc("https://rpc.invalid"), 10, 10, 1)
                self.assertEqual(syncs[0]["timestamp"], 100)
                self.assertEqual(endpoint.call_count, 3)

    def test_first_swap_and_both_post_swap_reserves_survive_the_window_boundary(self):
        logs = [
            log(SYNC, 10, 100, 2, (2_002_010 * USDC, 999 * WETH)),
            log(SWAP, 10, 100, 3, (2_010 * USDC, 0, 0, WETH)),
            log(SYNC, 11, 112, 4, (2_000_020 * USDC, 1_000 * WETH)),
            log(SWAP, 11, 112, 5, (0, WETH, 1_990 * USDC, 0)),
        ]
        expected = [(100, 2_010 * USDC, -WETH), (112, -1_990 * USDC, WETH)]
        for count in (1, 2):
            with self.subTest(count=count):
                syncs, swaps = read_window(logs, end=9 + count)
                self.assertEqual([s["timestamp"] for s in syncs], [100, 112][:count])
                self.assertEqual((syncs[0]["usdc"], syncs[0]["weth"]), (2_002_010 * USDC, 999 * WETH))
                self.assertEqual(
                    [(s["timestamp"], s["usdc"], s["weth"]) for s in swaps], expected[:count]
                )

    def test_same_token_flash_repayment_and_plain_sync(self):
        reserve = 2_000_000 * USDC
        logs = [
            log(SYNC, 10, 100, 2, (reserve, 1_000 * WETH)),
            log(SYNC, 11, 112, 3, (reserve + 3, 1_000 * WETH)),
            log(SWAP, 11, 112, 4, (1_000, 0, 997, 0)),
        ]
        syncs, swaps = read_window(logs, end=11)
        self.assertEqual((len(syncs), len(swaps)), (2, 1))
        swap, = swaps
        self.assertEqual((swap["tx_index"], swap["usdc"], swap["weth"]), (4, 3, 0))
        self.assertEqual(markout.fee_paid(swap, 2_000 * USDC), 3)


if __name__ == "__main__":
    unittest.main()
