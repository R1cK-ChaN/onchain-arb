"""Offline checks for pinned reads, reference quotes and the gas conversion."""

import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from compare import check_quotes, gas_cost, marginal_prices
from curve_math import CurvePool
from snapshot import BLOCK, BLOCK_HASH, RPC, batch, quote_inputs, rpc, snapshot, word


class SnapshotTest(unittest.TestCase):
    def test_batch_reads_a_single_block_and_decodes_all_reserve_words(self):
        # ABI encoding of [(true, abi.encode(11, 17, 23))].
        result = "0x" + b"".join(word(x) for x in (32, 1, 32, 1, 64, 96, 11, 17, 23)).hex()
        with patch("snapshot.rpc", return_value=result) as read:
            values = batch(RPC, BLOCK, [("0x" + "a0" * 20, bytes.fromhex("0902f1ac"))])
        self.assertEqual(values, [[11, 17, 23]])
        _, method, params = read.call_args.args
        self.assertEqual((method, params[1]), ("eth_call", hex(BLOCK)))
        self.assertTrue(params[0]["data"].startswith("0x82ad56cb"))

    def test_http_429_honours_retry_after(self):
        limited = HTTPError(RPC, 429, "rate limited", {"Retry-After": "9"}, None)
        reply = BytesIO(b'{"jsonrpc":"2.0","id":1,"result":"ok"}')
        with patch("snapshot.urllib.request.urlopen", side_effect=[limited, reply]), patch("snapshot.time.sleep") as wait:
            self.assertEqual(rpc(RPC, "eth_getBlockByNumber", [hex(BLOCK), False]), "ok")
        wait.assert_called_once_with(9)

    def test_cache_replay_and_wrong_block(self):
        state = {"block": BLOCK, "block_hash": BLOCK_HASH}
        with tempfile.TemporaryDirectory() as directory, patch("snapshot.read_snapshot", return_value=state) as read:
            data = Path(directory)
            with self.assertRaises(FileNotFoundError):
                snapshot(data=data, offline=True)
            self.assertEqual(snapshot(data=data), state)
            self.assertEqual(snapshot(data=data, offline=True), state)
            read.assert_called_once_with(RPC)
            (data / f"{BLOCK}.json").write_text(json.dumps(dict(state, block_hash="wrong")))
            with self.assertRaisesRegex(ValueError, "wrong block"):
                snapshot(data=data, offline=True)

    def test_quote_validation_rejects_one_raw_unit_and_a_missing_direction(self):
        pool = CurvePool((10**26, 10**14, 10**14), 100, 1_000_000)
        rows = [[i, j, dx, pool.get_dy(i, j, dx)] for i, j, dx in quote_inputs()]
        check_quotes(pool, rows)
        rows[-1][-1] += 1
        with self.assertRaisesRegex(ValueError, "Python gave"):
            check_quotes(pool, rows)
        with self.assertRaisesRegex(ValueError, "missing"):
            check_quotes(pool, rows[:-1])

    def test_marginal_prices_and_gas_units(self):
        pool = CurvePool((10**26, 10**14, 10**14), 100, 1_000_000)
        self.assertEqual(marginal_prices(pool, 2 * 10**18, 10**6), (1, 2))
        # At 2,000 USDC per ETH, one billion wei costs exactly two micro-USDC.
        reserves = (2_000 * 10**6, 10**18)
        self.assertEqual(gas_cost(100, 10_000_000, reserves), 2)
        self.assertEqual(gas_cost(100, 10_000_001, reserves), 3)


if __name__ == "__main__":
    unittest.main()
