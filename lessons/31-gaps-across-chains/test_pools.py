"""Offline Multicall3 and QuoterV2 fixtures for the block-selected sample."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from gaps import Chain, Header
from pools import MAX_QUOTE_PRICE, MIN_QUOTE_PRICE, POOLS


ROOT_PRICE = 2**96  # Tick 0
BELOW_GAP = 71688964425171947676218820835  # Tick -2000


def batch_calls(calldata):
    """Read the targets and calldata from an aggregate3 request."""
    raw = bytes.fromhex(calldata[10:])

    def uint(offset):
        return int.from_bytes(raw[offset:offset + 32], "big")

    array = uint(0)
    heads = array + 32
    for i in range(uint(array)):
        item = heads + uint(heads + 32 * i)
        data = item + uint(item + 64)
        body = raw[data + 32:data + 32 + uint(data)]
        args = tuple(int.from_bytes(body[p:p + 32], "big") for p in range(4, len(body), 32))
        yield uint(item), body[:4].hex(), args


def batch_reply(replies):
    """ABI (bool, bytes)[] with one successful result per subcall."""
    def word(n):
        return n.to_bytes(32, "big")

    offset = 32 * len(replies)
    heads, items = [], []
    for reply in replies:
        payload = b"".join(word(n) for n in reply)
        item = word(1) + word(64) + word(len(payload)) + payload
        heads.append(word(offset))
        items.append(item)
        offset += len(item)
    return "0x" + (word(32) + word(len(replies)) + b"".join(heads + items)).hex()


def pool_replies(network, *, liquidity=10**24, buy=None, sell=None,
                 buy_probe=None, sell_probe=None):
    config = POOLS[network]
    pool, weth, usdc, factory, quoter = (
        int(addr, 16) for addr in (config.pool, config.weth, config.usdc,
                                   config.factory, config.quoter)
    )
    token0, token1 = sorted((weth, usdc))
    # In the default fixture only the token0 input crosses the gap to tick -2000.
    buy_root, sell_root = ((ROOT_PRICE, BELOW_GAP) if weth == token0
                          else (BELOW_GAP, ROOT_PRICE))
    # Each reply depends on the target, selector and ABI arguments on the wire.
    replies = {
        (factory, "1698ee82", (weth, usdc, 500)): (pool,),
        (pool, "0dfe1681", ()): (token0,),
        (pool, "d21220a7", ()): (token1,),
        (pool, "ddca3f43", ()): (500,),
        (weth, "313ce567", ()): (18,),
        (usdc, "313ce567", ()): (6,),
        (pool, "3850c7bd", ()): (ROOT_PRICE, 0, 0, 1, 1, 0, 1),
        (pool, "1a686502", ()): (liquidity,),
        (weth, "70a08231", (pool,)): (10**25,),
        (usdc, "70a08231", (pool,)): (10**24,),
        (quoter, "bd21704a", (usdc, weth, 10**17, 500, 0)): buy or (101, buy_root, 0, 50000),
        (quoter, "c6a5026a", (weth, usdc, 10**17, 500, 0)): sell or (99, sell_root, 0, 50000),
        (quoter, "c6a5026a", (usdc, weth, 1, 500, 0)): buy_probe or (0, buy_root, 0, 10000),
        (quoter, "c6a5026a", (weth, usdc, 1, 500, 0)): sell_probe or (0, sell_root, 0, 10000),
    }
    if network == "arbitrum":
        replies[0x6C, "41b247a8", ()] = (100, 1, 1000000, 5, 0, 37)
    return replies


class PoolSampleTest(unittest.TestCase):
    def sample(self, network, **quotes):
        replies = pool_replies(network, **quotes)
        blocks = [Header(i, i * 1000, f"0x{i:064x}", f"0x{i-1:064x}", 37)
                  for i in (1, 2, 3)]
        selected = blocks[1]

        def rpc(method, params):
            self.assertEqual(method, "eth_call")
            request, ref = params
            self.assertEqual(ref, {"blockHash": selected.hash, "requireCanonical": True})
            self.assertEqual(request["to"].lower(), "0xca11bde05977b3631167028862be2a173976ca11")
            self.assertEqual(request["data"][:10], "0x82ad56cb")
            calls = list(batch_calls(request["data"]))
            self.assertCountEqual(calls, replies.keys())
            return batch_reply([replies[call] for call in calls])

        chain = Chain(network, offline=True)
        samples = [{"target": 2, "chains": {}}]
        with tempfile.TemporaryDirectory() as directory:
            chain.directory = Path(directory)
            with (patch.object(chain, "bounds", return_value=(blocks[0], blocks[2])),
                  patch.object(chain, "header", return_value=selected),
                  patch.object(chain, "rpc", side_effect=rpc) as transport):
                chain.collect(samples)
                transport.assert_called_once()
        return samples[0]["chains"][network]

    def test_collect_quotes_both_directions_at_selected_hash_in_either_token_order(self):
        for network, weth_first, buy_root, sell_root in (
            ("ethereum", False, BELOW_GAP, ROOT_PRICE),
            ("arbitrum", True, ROOT_PRICE, BELOW_GAP),
        ):
            with self.subTest(network=network):
                sample = self.sample(network)
                self.assertEqual((sample["block"], sample["block_hash"]), (2, f"0x{2:064x}"))
                self.assertEqual(sample["weth_is_token0"], weth_first)
                self.assertEqual((sample["buy_usdc"], sample["sell_usdc"]), (101, 99))
                self.assertEqual(sample["buy_sqrt_price_x96"], buy_root)
                self.assertEqual(sample["sell_sqrt_price_x96"], sell_root)

    def test_collect_with_zero_active_liquidity_and_four_valid_quotes(self):
        # Tick 0 is empty. Ranges [-20, -10) and [10, 20) each hold 10**24 liquidity.
        buy_root = 79267784519130042428790663799  # Tick 10
        sell_root = 79188560314459151373725315960  # Tick -10
        buy_cost, sell_proceeds = 100150130092059637, 99850094975489663
        sample = self.sample(
            "arbitrum", liquidity=0,
            buy=(buy_cost, 79267792449873469795827571526, 1, 50000),
            sell=(sell_proceeds, 79188552403519599590901278218, 1, 50000),
            buy_probe=(0, buy_root, 1, 10000), sell_probe=(0, sell_root, 1, 10000),
        )
        self.assertEqual(sample["liquidity"], 0)
        self.assertEqual((sample["buy_usdc"], sample["sell_usdc"]), (buy_cost, sell_proceeds))
        self.assertEqual(sample["buy_sqrt_price_x96"], buy_root)
        self.assertEqual(sample["sell_sqrt_price_x96"], sell_root)

    def test_sell_quote_at_its_price_limit_is_rejected_in_either_token_order(self):
        for network, limit in (("ethereum", MAX_QUOTE_PRICE), ("arbitrum", MIN_QUOTE_PRICE)):
            with self.subTest(network=network), self.assertRaisesRegex(ValueError, "price limit"):
                self.sample(network, sell=(99, limit, 1, 50000))

    def test_each_quoter_reply_needs_four_words(self):
        for leg in ("buy", "sell", "buy_probe", "sell_probe"):
            with self.subTest(leg=leg), self.assertRaisesRegex(ValueError, "expected 4 ABI words"):
                self.sample("ethereum", **{leg: (0, ROOT_PRICE, 0)})

    def test_one_atom_probes_need_zero_output_and_a_price_inside_the_limits(self):
        for leg in ("buy_probe", "sell_probe"):
            for output, price in ((1, ROOT_PRICE), (0, MIN_QUOTE_PRICE), (0, MAX_QUOTE_PRICE),
                                  (0, MIN_QUOTE_PRICE - 1), (0, MAX_QUOTE_PRICE + 1)):
                with self.subTest(leg=leg, output=output, price=price):
                    with self.assertRaisesRegex(ValueError, "invalid one-atom quote"):
                        self.sample("ethereum", **{leg: (output, price, 0, 10000)})


if __name__ == "__main__":
    unittest.main()
