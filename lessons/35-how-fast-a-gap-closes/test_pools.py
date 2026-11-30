"""Offline checks for the hash-pinned pool snapshot and opening depth screen."""

import io
import json
import unittest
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
