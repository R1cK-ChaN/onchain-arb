"""Offline checks for the hash-pinned pool snapshot and opening depth screen."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, call, patch

import chain


def address_word(address):
    return int(address, 16).to_bytes(32, "big")


def reserve_words(amounts):
    return b"".join(n.to_bytes(32, "big") for n in (*amounts, 0))


class PinnedPoolTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        directory = patch("chain.DATA", Path(temporary.name))
        directory.start()
        self.addCleanup(directory.stop)
        self.rpc = Mock()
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

    def headers(self):
        first, last = chain.FIRST, chain.LAST
        return [
            {"number": hex(n), "hash": chain.END_HASH if n == last else hex(n),
             "parentHash": hex(n - 1), "timestamp": hex(1678551791 + (n - last) * 12)}
            for n in (first - 1, first, last, last + 2)
        ]

    def test_pool_labels_match_token_slots(self):
        for pool in self.expected.values():
            pool["symbol"] = {"USDC": "USDT", "USDT": "USDC", "DAI": "DAI"}[pool["symbol"]]
        with self.assertRaisesRegex(ValueError, "token"):
            chain.check_pools(self.expected)

    @patch("chain.multicall")
    def test_swapped_token_getters(self, multicall):
        self.starts[0], self.starts[1] = self.starts[1], self.starts[0]
        self.starts[2] = reserve_words((200 * 10**18, 300 * 10**18))
        multicall.side_effect = [self.pairs, self.starts, self.finals]
        with self.assertRaisesRegex(ValueError, "token"):
            chain.get_pools(self.parent, self.last, self.rpc)

    @patch("chain.get_logs", return_value=[])
    @patch("chain.get_pools")
    @patch("chain.Evidence.rpc")
    def test_matching_hash_cannot_hide_changed_timestamp(self, rpc, get_pools, _logs):
        opening = self.headers()
        closing = [dict(block) for block in opening]
        closing[2]["timestamp"] = "0x1"
        rpc.side_effect = [["0x1", *opening], ["0x1", *closing]]
        get_pools.return_value = self.expected
        with self.assertRaisesRegex(ValueError, "boundary header"):
            chain.load_window()
        self.assertEqual([c.kwargs["group"] for c in rpc.call_args_list],
                         ["opening-headers", "closing-headers"])

    @patch("chain.get_pools")
    @patch("chain.Evidence.rpc")
    def test_logs_must_match_last_headers_parent(self, rpc, get_pools):
        rpc.return_value = ["0x1", *self.headers()]
        get_pools.return_value = self.expected
        events = [{"blockNumber": hex(chain.LAST - 1), "blockHash": "0x" + "ee" * 32,
                   "logIndex": hex(index)} for index in (4, 5)]
        with patch("chain.get_logs", return_value=events), self.assertRaisesRegex(ValueError, "hash"):
            chain.load_window()

    @patch("chain.get_pools")
    @patch("chain.Evidence.rpc")
    def test_range_log_hex_case(self, rpc, get_pools):
        blocks = self.headers()
        pool = chain.USDC_POOLS["Uniswap V2"]
        event = {"address": pool, "topics": [chain.SYNC_TOPIC], "data": "0xcafe",
                 "blockHash": blocks[2]["parentHash"], "blockNumber": hex(chain.LAST - 1),
                 "transactionHash": "0xabcd", "transactionIndex": "0x2", "logIndex": "0x3"}
        other = {**event, "address": "0x" + pool[2:].upper(), "data": "0xCAFE",
                 "blockHash": "0x" + event["blockHash"][2:].upper()}
        rpc.return_value = ["0x1", *blocks]
        get_pools.return_value = self.expected
        with patch("chain.get_logs", side_effect=[[event], [other]]):
            self.assertEqual(chain.load_window()["logs"], [event])

    @patch("chain.multicall")
    def test_parent_discovery_and_reserves_then_final_reserves(self, multicall):
        multicall.side_effect = [self.pairs, self.starts, self.finals]
        self.assertEqual(chain.get_pools(self.parent, self.last, self.rpc), self.expected)
        self.assertEqual(multicall.call_args_list, [call(self.lookups, self.parent, self.rpc),
                                                    call(self.getters, self.parent, self.rpc),
                                                    call(self.ends, self.last, self.rpc)])

    def test_multicall_pins_canonical_hash_in_eth_call(self):
        reserves = reserve_words((123, 456))
        # One successful aggregate3 result containing the getReserves reply.
        result = "0x" + "".join(chain.word(n) for n in (32, 1, 32, 1, 64, len(reserves)))
        self.rpc.return_value = [result + reserves.hex()]

        self.assertEqual(chain.multicall([self.ends[0]], self.last, self.rpc), [reserves])
        calls, url = self.rpc.call_args.args
        (method, params), = calls
        self.assertEqual(method, "eth_call")
        self.assertEqual(url, chain.RPC_URL)
        transaction, block = params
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
                    chain.get_pools(self.parent, self.last, self.rpc)


if __name__ == "__main__":
    unittest.main()
