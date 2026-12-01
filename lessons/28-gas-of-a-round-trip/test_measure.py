import unittest
from unittest.mock import patch

from measure import BLOCK, BLOCK_HASH, gas_savings, measure


class GasSavingsTest(unittest.TestCase):
    def test_packed_step_costs_more_than_abi(self):
        savings = gas_savings(previous=145_029, gas=145_195, baseline=152_974, base_fee=90_906_079)
        self.assertEqual(savings, {
            "saved_step": -166,
            "saved_total": 7_779,
            "step_value_wei": -15_090_409_114,
            "step_value_10x_wei": -150_904_091_140,
        })


class ReceiptTest(unittest.TestCase):
    def test_rejects_receipt_for_another_local_transaction(self):
        sent_hash = f"0x{1:064x}"
        receipt = {"transactionHash": f"0x{2:064x}", "status": "0x1",
                   "blockNumber": hex(BLOCK + 1), "effectiveGasPrice": "0x7",
                   "contractAddress": "0x" + "12" * 20}

        def rpc(method, params):
            if method == "eth_getBlockByNumber":
                return {"hash": BLOCK_HASH, "baseFeePerGas": "0x7", "timestamp": "0x1"}
            if method == "eth_blockNumber":
                return hex(BLOCK)
            if method == "eth_sendTransaction":
                return sent_hash
            if method == "eth_getTransactionReceipt":
                self.assertEqual(params, [sent_hash])
                return receipt

        artifacts = ['{"bytecode":{"object":"0x00"}}',
                     AssertionError("started another deployment after accepting the wrong receipt")]
        with patch("measure.Path.read_text", side_effect=artifacts):
            with self.assertRaisesRegex(ValueError, "hash"):
                measure(rpc)


if __name__ == "__main__":
    unittest.main()
