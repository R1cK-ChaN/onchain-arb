import json
import unittest
from unittest.mock import patch

from control_receipt import BLOCK, BLOCK_HASH, measure


class ControlReceiptTest(unittest.TestCase):
    def test_send_rejects_receipt_for_another_transaction(self):
        sent_hash = f"0x{1:064x}"
        fee = "0x7"
        replies = {
            "eth_getBlockByNumber": {"hash": BLOCK_HASH, "baseFeePerGas": fee, "timestamp": "0x1"},
            "eth_chainId": hex(31337),
            "eth_blockNumber": hex(BLOCK),
            "eth_sendTransaction": sent_hash,
            "eth_getTransactionReceipt": {
                "transactionHash": f"0x{2:064x}", "status": "0x1", "blockNumber": hex(BLOCK + 1),
                "effectiveGasPrice": fee, "contractAddress": "0x" + "11" * 20,
            },
        }

        def cast(command, *, text):
            if command[1] != "rpc":
                self.fail("The control continued past another transaction's deployment receipt")
            method, params = command[-2:]
            if method == "eth_getTransactionReceipt":
                self.assertEqual(json.loads(params), [sent_hash])
            return json.dumps(replies.get(method))

        with (
            patch("control_receipt.Path.read_text", return_value='{"bytecode":{"object":"0x00"}}'),
            patch("control_receipt.subprocess.check_output", side_effect=cast),
            self.assertRaisesRegex(ValueError, "hash"),
        ):
            measure("mock.ipc")


if __name__ == "__main__":
    unittest.main()
