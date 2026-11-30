"""Offline checks for cohort selection, integer valuation and RPC evidence."""

import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from chain import CacheMiss, FACTORY, WETH, Rpc, decode_batch, pool_ranking, word
from scan import distribution, mark, marked_result, shared_accounts


def address(n):
    return f"0x{n:040x}"


class SampleTest(unittest.TestCase):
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
        ok = io.BytesIO(json.dumps({"result": ["evidence"]}).encode())
        with tempfile.TemporaryDirectory() as tmp, patch("chain.time.sleep") as sleep:
            rpc = Rpc(directory=Path(tmp))
            with patch("chain.urllib.request.urlopen", side_effect=[busy, ok]) as send:
                self.assertEqual(rpc.call("eth_getLogs", [{}]), ["evidence"])
                sleep.assert_any_call(3)
                self.assertEqual(send.call_count, 2)
            offline = Rpc(offline=True, directory=Path(tmp))
            self.assertEqual(offline.call("eth_getLogs", [{}]), ["evidence"])
            with self.assertRaises(CacheMiss):
                offline.call("eth_getLogs", [{"fromBlock": "0xa"}])
            self.assertEqual(offline.requests, 0)


if __name__ == "__main__":
    unittest.main()
