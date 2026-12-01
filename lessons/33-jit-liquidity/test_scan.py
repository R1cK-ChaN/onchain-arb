"""Offline checks for cohort selection, integer valuation and RPC evidence."""

import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from chain import CHECK_URL, URL, FACTORY, MissingEvidence, WETH, Rpc, decode_batch, pool_ranking, word
from costs import Frame
from events import BURN, COLLECT, MINT, SWAP, decode_log, find_candidates
from scan import analyze_block, distribution, main, mark, marked_result, shared_accounts, summarize
from test_costs import BLOCK, TX, block, receipt
from test_events import POOL, raw


def address(n):
    return f"0x{n:040x}"


class SampleTest(unittest.TestCase):
    def test_offline_cli_defaults_to_published_window(self):
        with (tempfile.TemporaryDirectory() as tmp, patch("scan.DATA", Path(tmp)),
              patch("sys.stdout", new_callable=io.StringIO), patch("sys.stderr", new_callable=io.StringIO),
              patch("scan.Rpc") as rpc, patch("scan.scan", return_value={"summary": {}}) as run):
            directory = Path(tmp) / "rerun-20000000-20002047-top5"
            directory.mkdir()
            main(["--offline"])
            rpc.assert_called_once_with(True, directory=directory)
            run.assert_called_once_with(rpc.return_value, 20_000_000, 20_002_047, 5)
            self.assertTrue((directory / "report-offline.json").is_file())

    def test_cli_replays_both_providers_and_checks_the_final_receipt(self):
        # The same sender minted, swapped and burned. The receipts exclude this candidate.
        ticks = [1, -120, 60]
        mint = raw(MINT, 0, ticks, [2, 100, 20, 200])
        swap = raw(SWAP, 1, [2, 3], [-11, 41, 1 << 96, 1000, 0])
        burn = raw(BURN, 2, ticks, [100, 10, 230])
        logs = [dict(row, blockHash=BLOCK, transactionIndex="0x0", transactionHash=TX)
                for row in (mint, swap, burn)]
        header = dict(block(), number="0x2a", timestamp="0x1234", gasUsed="0x20", logsBloom="0x1")
        bulk = dict(receipt(), blockNumber="0x2a", transactionIndex="0x0", logsBloom="0x1", logs=logs)

        def respond(req, **options):
            query = json.loads(req.data)
            method, params = query["method"], query["params"]
            if method == "eth_getBlockByNumber":
                result = header
            elif method == "eth_getLogs":
                result = logs[1:2] if params[0]["topics"] == [SWAP] else logs[::2]
            elif method == "eth_call":
                self.assertEqual(params[1], {"blockHash": BLOCK, "requireCanonical": True})
                # Each of the three pool fields and the factory address occupies one ABI word.
                fields = (1, 2, 500) if "0dfe1681" in params[0]["data"] else (int(POOL, 16),)
                words = [32, len(fields)] + [32 * len(fields) + 128 * i for i in range(len(fields))]
                for value in fields:
                    words.extend([1, 64, 32, value])
                result = "0x" + b"".join(map(word, words)).hex()
            elif method == "eth_getBlockReceipts":
                self.assertEqual(params, [BLOCK])
                result = [bulk]
            elif method == "eth_getTransactionReceipt":
                self.assertEqual((req.full_url, params), (CHECK_URL, [TX]))
                result = dict(bulk, logs=logs[:-1]) if truncated else bulk
            elif method == "eth_getBalance":
                self.assertIn(params[1], [{"blockHash": h, "requireCanonical": True}
                                          for h in (header["parentHash"], BLOCK)])
                result = "0x0"
            else:
                self.fail(method)
            body = io.BytesIO(json.dumps({"jsonrpc": "2.0", "id": query["id"], "result": result}).encode())
            body.status, body.headers = 200, {}
            return body

        args = ["--first", "42", "--last", "42", "--top", "1"]
        for truncated in (False, True):
            with (self.subTest(truncated=truncated), tempfile.TemporaryDirectory() as tmp,
                  patch("scan.DATA", Path(tmp)), patch("chain.time.sleep"),
                  patch("sys.stdout", new_callable=io.StringIO), patch("sys.stderr", new_callable=io.StringIO)):
                directory = Path(tmp) / "rerun-42-42-top1"
                original = Path(tmp) / "report-42-42-top1.json"
                original.write_bytes(b"original recording")
                with patch("chain.urllib.request.urlopen", side_effect=respond) as network:
                    if truncated:
                        with self.assertRaisesRegex(ValueError, "final log list disagrees"):
                            main(args)
                    else:
                        main(args)
                    log_hosts = [call.args[0].full_url for call in network.call_args_list
                                 if json.loads(call.args[0].data)["method"] == "eth_getLogs"]
                    self.assertCountEqual(log_hosts, [URL, CHECK_URL] * 2)
                with patch("chain.urllib.request.urlopen") as network:
                    if truncated:
                        with self.assertRaisesRegex(ValueError, "final log list disagrees"):
                            main([*args, "--offline"])
                        self.assertFalse((directory / "report-offline.json").exists())
                    else:
                        result = (directory / "report.json").read_bytes()
                        self.assertEqual(json.loads(result)["candidate_pairs_before_sender_check"], 1)
                        (directory / "report.json").unlink()
                        main([*args, "--offline"])
                        self.assertEqual((directory / "report-offline.json").read_bytes(), result)
                    network.assert_not_called()
                self.assertEqual(original.read_bytes(), b"original recording")

    def test_separate_fee_update_charges_full_receipt_and_recipient_payment(self):
        ticks = [1, -120, 60]
        mint = raw(MINT, 10, ticks, [2, 100, 20, 200])
        swap = raw(SWAP, 20, [2, 3], [-11, 41, 1 << 96, 1000, 0])
        update = raw(BURN, 21, ticks, [0, 0, 0])
        burn = raw(BURN, 30, ticks, [100, 10, 230])
        collect = raw(COLLECT, 31, ticks, [4, 10, 236])
        # Another swap shares the update receipt.
        other_swap = dict(swap, logIndex=hex(22), transactionHash=update["transactionHash"])
        header = {"hash": "0x" + "aa" * 32, "number": "0x2a", "parentHash": "0x" + "bb" * 32, "miner": address(7)}
        logs = [dict(log, blockHash=header["hash"]) for log in (mint, swap, update, other_swap, burn, collect)]
        receipts = {}
        for log in logs:
            h = log["transactionHash"]
            receipt = receipts.setdefault(h, {
                "transactionHash": h, "blockHash": header["hash"], "status": 1, "effectiveGasPrice": 1,
                "transactionIndex": hex(len(receipts)),
                "gasUsed": 50_000 if h == update["transactionHash"] else 30_000,
                "from": address(8) if h == swap["transactionHash"] else address(9), "logs": [],
            })
            log["transactionIndex"] = receipt["transactionIndex"]
            receipt["logs"].append(dict(log))

        def trace(rpc, receipt):
            value = 17 if receipt["transactionHash"] == update["transactionHash"] else 0
            return [Frame("CALL", address(9), header["miner"], value, "0x")], "callTracer"

        pools = {POOL: {"token0": address(10), "token1": WETH}}
        comparisons = {i: {"comparisons": [], "mode_source": "unknown", "steps": []} for i in (20, 22)}
        with (patch("scan.fetch_cost_block", return_value=(header, receipts, 0)),
              patch("scan.position_states", return_value=[(0, 0, 0)]),
              patch("scan.compare_episode", return_value=comparisons), patch("costs.trace_frames", trace)):
            row, = analyze_block(None, 42, logs, find_candidates(map(decode_log, logs)), pools)
            receipts[swap["transactionHash"]]["logs"][0]["removed"] = True
            with self.assertRaisesRegex(ValueError, "pool log scan and receipts disagree"):
                analyze_block(None, 42, logs, find_candidates(map(decode_log, logs)), pools)
        self.assertEqual(row["marked"]["gross"], 26)
        self.assertEqual(row["marked"]["remainder_wei"], -139_991)
        self.assertEqual(len(row["costs"]["txs"]), 4)
        self.assertEqual(row["costs"]["direct_wei"], 17)
        self.assertEqual(row["lp_tx_same_pool_swap_logs"], [22])
        self.assertEqual(summarize([row])["remainders_with_same_pool_swap"], {"count": 1, "negative": 1})

    def test_factory_excludes_identical_abi_clone_and_breaks_ties_by_address(self):
        class Pools:
            def multicall(self, block, calls):
                self.last_block = block
                replies = []
                for target, data in calls:
                    if target == FACTORY:
                        # The first pair is a clone. Its factory row names a different pool.
                        t0 = int(data[10:74], 16)
                        value = 99 if t0 == 1 else t0
                    else:
                        value = {"0x0dfe1681": int(target, 16), "0xd21220a7": 100,
                                 "0xddca3f43": 500}[data]
                    replies.append("0x" + word(value).hex())
                return replies

        rpc = Pools()
        pools = pool_ranking(rpc, 7, {address(3): 5, address(1): 9, address(2): 5}, 1)
        self.assertEqual(list(pools), [address(2)])
        self.assertEqual(rpc.last_block, 7)

    def test_signed_mark_and_round_net_once(self):
        q96 = 1 << 96
        price = q96 // 2  # One raw token0 is worth 1/4 raw token1.
        self.assertEqual(mark([1, -1], price, 1), -1)
        self.assertEqual(mark([1, -1], price, 0), -3)
        account = {"fees": [2, 0], "principal_delta": [2, -2]}
        meta = {"token0": address(9), "token1": WETH}
        costs = {"cost_wei": 3}
        marked = marked_result(account, price, meta, costs)
        self.assertEqual(marked["fees"] + marked["inventory_change"], -2)
        self.assertEqual(marked["gross"], -1)
        self.assertEqual(marked["remainder_wei"], -4)
        meta["token1"] = address(10)
        self.assertIsNone(marked_result(account, price, meta, costs)["remainder_wei"])
        self.assertIsNone(marked_result(account, price, meta, {"cost_wei": None})["remainder_wei"])

    def test_quartiles_use_nearest_rank_and_keep_losses_and_zero(self):
        self.assertEqual(distribution([]), {"count": 0})
        self.assertEqual(distribution([5, -3, 0, 1]),
                         dict(count=4, negative=1, zero=1, positive=2,
                              minimum=-3, p25=-3, p50=0, p75=1, maximum=5))

    def test_partial_batch_is_rejected(self):
        words = (32, 1, 32, 1, 64, 32, 13)
        data = "0x" + b"".join(map(word, words)).hex()
        self.assertEqual(decode_batch(data, 1), ["0x" + word(13).hex()])
        with self.assertRaises(ValueError):
            decode_batch(data[:-2], 1)

    def test_group_deduplicates_receipts_across_three_linked_positions(self):
        def position(index, hashes, shared):
            txs = [dict(hash=h, gas_wei=3, direct_wei=2) for h in hashes]
            return dict(block=50, mint={"index": index}, marked={"token": WETH, "gross": 10},
                        costs={"txs": txs, "shared_hashes": shared})

        # The first and last positions share different transactions with the middle one.
        groups = shared_accounts([position(2, ["a", "b"], ["b"]), position(3, ["b", "c"], ["b", "c"]),
                                  position(9, ["c", "d"], ["c"])])
        self.assertEqual(groups, [dict(block=50, mint_logs=[2, 3, 9], transaction_count=4,
                                      gas_wei=12, direct_wei=8, remainder_wei=10)])

    def test_rate_limit_waits_then_replays_without_network(self):
        busy = urllib.error.HTTPError("https://example.invalid", 429, "", {"Retry-After": "3"}, io.BytesIO(b""))
        ok = io.BytesIO(json.dumps({"jsonrpc": "2.0", "id": 1, "result": ["evidence"]}).encode())
        ok.status, ok.headers = 200, {}
        with tempfile.TemporaryDirectory() as tmp, patch("chain.time.sleep") as sleep:
            rpc = Rpc(directory=Path(tmp))
            with patch("chain.urllib.request.urlopen", side_effect=[busy, ok]) as send:
                self.assertEqual(rpc.call("eth_getLogs", [{}]), ["evidence"])
                sleep.assert_any_call(3)
                self.assertEqual(send.call_count, 2)
            offline = Rpc(offline=True, directory=Path(tmp))
            self.assertEqual(offline.call("eth_getLogs", [{}]), ["evidence"])
            with self.assertRaises(MissingEvidence):
                offline.call("eth_getLogs", [{"fromBlock": "0xa"}])
            self.assertEqual(offline.requests, 0)


if __name__ == "__main__":
    unittest.main()
