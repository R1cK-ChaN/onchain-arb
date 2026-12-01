import unittest
from unittest.mock import patch

import revv
from snapshot import word


class RevvMetadataTests(unittest.TestCase):
    def test_decodes_symbol_and_scale_from_one_pinned_batch(self):
        raw = "0x" + word(32) + word(4) + b"COIN".hex().ljust(64, "0")
        with patch.object(revv, "Rpc") as rpc:
            rpc.return_value.eth_calls.return_value = [raw, "0x" + word(6)]
            self.assertEqual(revv.read_metadata(23, "https://rpc.example", True), ("COIN", 6))
            rpc.return_value.eth_calls.assert_called_once_with(
                [(revv.ADDRESS, "0x95d89b41"), (revv.ADDRESS, "0x313ce567")], 23
            )
            self.assertTrue(rpc.call_args.kwargs["offline"])

    def test_rejects_incomplete_symbol_and_oversized_decimals(self):
        raw = "0x" + word(32) + word(4) + b"COIN".hex().ljust(64, "0")
        with patch.object(revv, "Rpc") as rpc:
            for symbol, decimals in [(raw[:-2], 18), (raw, 256)]:
                with self.subTest(symbol=symbol, decimals=decimals):
                    rpc.return_value.eth_calls.return_value = [symbol, "0x" + word(decimals)]
                    with self.assertRaises(ValueError):
                        revv.read_metadata(23, offline=True)
