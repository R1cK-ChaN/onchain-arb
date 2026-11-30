"""Offline checks for pinned reads, reference quotes and the gas conversion."""

import json
import tempfile
import unittest
from fractions import Fraction
from io import BytesIO
from pathlib import Path
from unittest.mock import call, patch
from urllib.error import HTTPError

from compare import check_quotes, gas_cost, marginal_prices
from curve_math import CurvePool
from snapshot import (
    BLOCK, BLOCK_HASHES, CURVE, DAI, FACTORY, MULTICALL, RPC, USDC, USDT, V2, WETH,
    quote_inputs, read_snapshot, rpc, snapshot,
)


def words(*values):
    return b"".join(value.to_bytes(32, "big") for value in values)


def batch_reply(calls):
    """Encode the successful return words in a fixture as a Multicall3 reply."""
    offsets, items = [], []
    offset = 32 * len(calls)
    for _, _, _, result in calls:
        item = words(1, 64, len(result) * 32, *result)
        offsets.append(offset)
        items.append(item)
        offset += len(item)
    return "0x" + (words(32, len(calls), *offsets) + b"".join(items)).hex()


class SnapshotTest(unittest.TestCase):
    def assert_batch_request(self, request, expected, block):
        url, method, (tx, tag) = request.args
        self.assertEqual((url, method, tx["to"], tag), (RPC, "eth_call", MULTICALL, hex(block)))
        self.assertEqual(tx["data"][:10], "0x82ad56cb")
        args = bytes.fromhex(tx["data"][10:])
        self.assertEqual(args[:64], words(32, len(expected)))
        array = args[64:]  # Tuple offsets are relative to the first offset word.
        offset = 32 * len(expected)
        for i, (target, selector, inputs, _) in enumerate(expected):
            self.assertEqual(array[i * 32 : (i + 1) * 32], words(offset))
            payload = bytes.fromhex(selector) + words(*inputs)
            item = words(int(target, 16), 0, 96, len(payload)) + payload + bytes(-len(payload) % 32)
            self.assertEqual(array[offset : offset + len(item)], item, f"call {i}: {selector}")
            offset += len(item)
        self.assertEqual(offset, len(array))

    def test_read_snapshot_batches_factory_state_and_quotes_at_one_block(self):
        coins = (DAI, USDC, USDT)
        weth_pair = "0x" + "ab" * 20  # Must come from the factory reply.
        lookups = [
            (FACTORY, "e6a43905", (int(USDC, 16), int(token, 16)), (int(pair, 16),))
            for token, pair in ((DAI, V2), (WETH, weth_pair))
        ]
        state_calls = [(CURVE, "c6610657", (i,), (int(coin, 16),)) for i, coin in enumerate(coins)]
        state_calls += [(coin, "313ce567", (), (d,)) for coin, d in zip(coins, (18, 6, 6))]
        state_calls += [(CURVE, "4903b0d1", (i,), (100 + i,)) for i in range(3)]
        state_calls += [(CURVE, "f446c1d0", (), (50,)), (CURVE, "ddca3f43", (), (1_000_000,))]
        for pair, first, second, reserves in (
            (V2, DAI, USDC, (11, 17, 23)),
            (weth_pair, USDC, WETH, (29, 31, 37)),
        ):
            state_calls += [
                (pair, "0dfe1681", (), (int(first, 16),)),
                (pair, "d21220a7", (), (int(second, 16),)),
                (pair, "0902f1ac", (), reserves),
            ]
        quotes = []
        for i, unit in enumerate((10**18, 10**6, 10**6)):
            for j in range(3):
                if i != j:
                    for dx in (unit, 1_000 * unit + 37, 1_000_000 * unit):
                        dy = len(quotes) + 1
                        state_calls.append((CURVE, "5e0d443f", (i, j, dx), (dy,)))
                        quotes.append([i, j, dx, dy])

        for block, block_hash in BLOCK_HASHES.items():
            header = dict(number=hex(block), hash=block_hash, timestamp="0x1", baseFeePerGas="0x2")
            replies = [header, batch_reply(lookups), batch_reply(state_calls)]
            with self.subTest(block=block), patch("snapshot.rpc", side_effect=replies) as read:
                state = read_snapshot(RPC, block)
                header_call, factory_call, state_call = read.call_args_list
                self.assertEqual(header_call, call(RPC, "eth_getBlockByNumber", [hex(block), False]))
                self.assert_batch_request(factory_call, lookups, block)
                self.assert_batch_request(state_call, state_calls, block)
                self.assertEqual((state["block"], state["block_hash"]), (block, block_hash))
                self.assertEqual(state["balances"], [100, 101, 102])
                self.assertEqual((state["amplification"], state["fee"]), (50, 1_000_000))
                self.assertEqual(state["quotes"], quotes)
                self.assertEqual((state["dai_usdc"], state["usdc_weth"]), ([11, 17], [29, 31]))

    def test_http_429_honours_retry_after(self):
        date = "Thu, 01 Jan 1970 00:02:00 GMT"
        for header, now, delay in (("120", 0, 120), (date, 0, 120), (date, 30, 90),
                                   (date, 125, 2), ("invalid", 0, 2)):
            limited = HTTPError(RPC, 429, "rate limited", {"Retry-After": header}, None)
            reply = BytesIO(b'{"jsonrpc":"2.0","id":1,"result":"ok"}')
            with (
                self.subTest(header=header, now=now),
                patch("snapshot.urllib.request.urlopen", side_effect=[limited, reply]),
                patch("snapshot.time.time", return_value=now),
                patch("snapshot.time.sleep") as wait,
            ):
                self.assertEqual(rpc(RPC, "eth_getBlockByNumber", [hex(BLOCK), False]), "ok")
                wait.assert_called_once_with(delay)

    def test_rpc_rejects_wrong_response_id(self):
        reply = BytesIO(b'{"jsonrpc":"2.0","id":999,"result":"0x1"}')
        with patch("snapshot.urllib.request.urlopen", return_value=reply) as open_url:
            with self.assertRaisesRegex(RuntimeError, "response ID"):
                rpc(RPC, "eth_chainId", [])
        self.assertEqual(json.loads(open_url.call_args.args[0].data)["id"], 1)

    def test_cache_replay_and_wrong_block(self):
        with tempfile.TemporaryDirectory() as directory, patch("snapshot.read_snapshot") as read:
            data = Path(directory)
            for block, block_hash in BLOCK_HASHES.items():
                with self.subTest(block=block):
                    state = {"block": block, "block_hash": block_hash}
                    read.return_value = state
                    with self.assertRaises(FileNotFoundError):
                        snapshot(data=data, offline=True, block=block)
                    self.assertEqual(snapshot(data=data, block=block), state)
                    self.assertEqual(snapshot(data=data, offline=True, block=block), state)
                    (data / f"{block}.json").write_text(json.dumps(dict(state, block_hash="wrong")))
                    with self.assertRaisesRegex(ValueError, "wrong block"):
                        snapshot(data=data, offline=True, block=block)
            self.assertEqual(read.call_args_list, [call(RPC, block) for block in BLOCK_HASHES])

    def test_quote_validation_rejects_one_raw_unit_and_a_missing_direction(self):
        pool = CurvePool((10**26, 10**14, 10**14), 100, 1_000_000)
        rows = [[i, j, dx, pool.get_dy(i, j, dx)] for i, j, dx in quote_inputs()]
        check_quotes(pool, rows)
        rows[-1][-1] += 1
        with self.assertRaisesRegex(ValueError, "Python gave"):
            check_quotes(pool, rows)
        with self.assertRaisesRegex(ValueError, "missing"):
            check_quotes(pool, rows[:-1])

    def test_marginal_prices_in_dai_per_usdc(self):
        # In whole tokens, D = 18 and D**4 / (27 * 1 * 2 * 18) = 108.
        # PF-120 gives (30 + 108/2) / (30 + 108/1) = 14/23 DAI per USDC.
        pool = CurvePool((10**18, 2 * 10**6, 18 * 10**6), 10, 1_000_000)
        self.assertEqual(marginal_prices(pool, 2 * 10**18, 10**6), (Fraction(14, 23), 2))

    def test_gas_units(self):
        # At 2,000 USDC per ETH, one billion wei costs exactly two micro-USDC.
        reserves = (2_000 * 10**6, 10**18)
        self.assertEqual(gas_cost(100, 10_000_000, reserves), 2)
        self.assertEqual(gas_cost(100, 10_000_001, reserves), 3)


if __name__ == "__main__":
    unittest.main()
