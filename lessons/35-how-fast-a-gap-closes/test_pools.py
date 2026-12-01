"""Offline checks for the hash-pinned pool snapshot and opening depth screen."""

import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import call, patch

import chain


def address_word(address):
    return int(address, 16).to_bytes(32, "big")


def reserve_words(amounts):
    return b"".join(n.to_bytes(32, "big") for n in (*amounts, 0))


class PinnedPoolTests(unittest.TestCase):
    def setUp(self):
        self.parent, self.last = "0x" + "aa" * 32, "0x" + "bb" * 32
        self.lookups, self.getters, self.ends = [], [], []
        self.pairs, self.starts, self.finals = [], [], []
        self.expected = {}
        for symbol in ("USDC", "USDT", "DAI"):
            token = chain.TOKENS[symbol]
            for venue in ("Uniswap V2", "SushiSwap"):
                factory = chain.FACTORIES[venue]
                i = len(self.pairs)
                pool = chain.USDC_POOLS[venue] if symbol == "USDC" else f"0x{i:040x}"
                self.lookups.append((factory, chain.GET_PAIR + address_word(chain.WETH).hex()
                                     + address_word(token).hex()))
                self.getters.extend((pool, s) for s in (chain.TOKEN0, chain.TOKEN1, chain.RESERVES))
                self.ends.append((pool, chain.RESERVES))
                token0, token1 = sorted((chain.WETH, token))
                # Every opening WETH balance is exactly on the inclusive threshold.
                initial = [100 * 10**18 if t == chain.WETH else 1000 + i for t in (token0, token1)]
                final = [101 + i, 201 + i]
                self.pairs.append(address_word(pool))
                self.starts.extend((address_word(token0), address_word(token1), reserve_words(initial)))
                self.finals.append(reserve_words(final))
                self.expected[pool] = {"symbol": symbol, "venue": venue, "token0": token0,
                                       "token1": token1, "initial": initial, "final": final}

    def snapshot(self, logs=()):
        first, last = chain.FIRST, chain.LAST
        headers = {
            key: {"number": height, "hash": chain.END_HASH if height == last else hex(height),
                  "parentHash": hex(height - 1), "timestamp": 1678551791 + (height - last) * 12}
            for key, height in (("parent", first - 1), ("first", first), ("last", last),
                                ("finalized", last + 2))
        }
        return {"first": first, "last": last, "pools": self.expected, "headers": headers,
                "logs": list(logs), "drpc_logs_sha256": chain.digest(logs)}

    def test_cached_pool_labels_match_token_slots(self):
        cached = self.snapshot()
        for pool in cached["pools"].values():
            pool["symbol"] = {"USDC": "USDT", "USDT": "USDC", "DAI": "DAI"}[pool["symbol"]]
        with patch("chain.read", return_value=cached), self.assertRaisesRegex(ValueError, "token"):
            chain.load_window(offline=True)

    @patch("chain.multicall")
    def test_swapped_token_getters(self, multicall):
        self.starts[0], self.starts[1] = self.starts[1], self.starts[0]
        self.starts[2] = reserve_words((200 * 10**18, 300 * 10**18))
        multicall.side_effect = [self.pairs, self.starts, self.finals]
        with self.assertRaisesRegex(ValueError, "token"):
            chain.get_pools(self.parent, self.last)

    @patch("chain.rpc")
    def test_matching_hash_cannot_hide_cached_timestamp(self, rpc):
        cached = self.snapshot()
        blocks = [{**header, "timestamp": hex(header["timestamp"]), "number": hex(header["number"])}
                  for header in cached["headers"].values()]
        rpc.return_value = ["0x1", *blocks]
        cached["headers"]["last"]["timestamp"] = 0
        with TemporaryDirectory() as temporary, patch("chain.DATA", Path(temporary)):
            chain.save(chain.DATA / f"window-{chain.FIRST}-{chain.LAST}.json.gz", cached)
            with self.assertRaisesRegex(ValueError, "header"):
                chain.load_window()
        rpc.assert_called_once()

    def test_logs_must_match_last_headers_parent(self):
        events = [{"blockNumber": hex(chain.LAST - 1), "blockHash": "0x" + "ee" * 32,
                   "logIndex": hex(index)} for index in (4, 5)]
        with patch("chain.read", return_value=self.snapshot(events)), self.assertRaisesRegex(ValueError, "hash"):
            chain.load_window(offline=True)

    @patch("chain.get_pools")
    @patch("chain.rpc")
    def test_range_log_hex_case(self, rpc, get_pools):
        cached = self.snapshot()
        pool = chain.USDC_POOLS["Uniswap V2"]
        event = {"address": pool, "topics": [chain.SYNC_TOPIC], "data": "0xcafe",
                 "blockHash": cached["headers"]["last"]["parentHash"], "blockNumber": hex(chain.LAST - 1),
                 "transactionHash": "0xabcd", "transactionIndex": "0x2", "logIndex": "0x3"}
        other = {**event, "address": "0x" + pool[2:].upper(), "data": "0xCAFE",
                 "blockHash": "0x" + event["blockHash"][2:].upper()}
        blocks = [{**header, "timestamp": hex(header["timestamp"]), "number": hex(header["number"])}
                  for header in cached["headers"].values()]
        rpc.return_value = ["0x1", *blocks]
        get_pools.return_value = self.expected
        with TemporaryDirectory() as temporary, patch("chain.DATA", Path(temporary)):
            with patch("chain.get_logs", side_effect=[[event], [other]]):
                chain.load_window()
            self.assertEqual(chain.load_window(offline=True)["logs"], [event])
            with patch("chain.read", return_value=self.snapshot([other])):
                self.assertEqual(chain.load_window(offline=True)["logs"], [other])

    @patch("chain.multicall")
    def test_parent_discovery_and_reserves_then_final_reserves(self, multicall):
        multicall.side_effect = [self.pairs, self.starts, self.finals]
        self.assertEqual(chain.get_pools(self.parent, self.last), self.expected)
        self.assertEqual(multicall.call_args_list, [call(self.lookups, self.parent),
                                                    call(self.getters, self.parent),
                                                    call(self.ends, self.last)])

    @patch("chain.time.sleep")
    @patch("chain.urllib.request.urlopen")
    def test_multicall_pins_canonical_hash_in_eth_call(self, urlopen, _sleep):
        reserves = reserve_words((123, 456))
        # One successful aggregate3 result containing the getReserves reply.
        result = "0x" + "".join(chain.word(n) for n in (32, 1, 32, 1, 64, len(reserves)))
        reply = {"jsonrpc": "2.0", "id": 1, "result": result + reserves.hex()}
        urlopen.return_value = io.BytesIO(json.dumps(reply).encode())

        self.assertEqual(chain.multicall([self.ends[0]], self.last), [reserves])
        request = json.loads(urlopen.call_args.args[0].data)
        self.assertEqual(request["method"], "eth_call")
        transaction, block = request["params"]
        self.assertEqual(transaction["to"], chain.MULTICALL3)
        self.assertEqual(block, {"blockHash": self.last, "requireCanonical": True})

    @patch("chain.multicall")
    def test_one_wei_below_opening_depth_in_either_weth_slot(self, multicall):
        for i, pool in enumerate(self.expected.values()):
            weth_slot = 0 if pool["token0"] == chain.WETH else 1
            with self.subTest(symbol=pool["symbol"], venue=pool["venue"], weth_slot=weth_slot):
                amounts = [200 * 10**18, 200 * 10**18]
                amounts[weth_slot] = 100 * 10**18 - 1
                starts = self.starts.copy()
                starts[3 * i + 2] = reserve_words(amounts)
                multicall.side_effect = [self.pairs, starts, self.finals]
                with self.assertRaisesRegex(ValueError, "100 WETH opening depth"):
                    chain.get_pools(self.parent, self.last)


if __name__ == "__main__":
    unittest.main()
