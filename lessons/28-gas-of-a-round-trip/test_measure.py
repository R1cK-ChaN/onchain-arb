import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from evidence import record, replay
from measure import BLOCK, BLOCK_HASH, NAMES, gas_savings, measure, run, send_local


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
    def test_recording_and_offline_measurement_reject_another_transactions_receipt(self):
        sent_hash = f"0x{1:064x}"
        receipt = {"transactionHash": f"0x{2:064x}", "status": "0x1",
                   "blockNumber": hex(BLOCK + 1), "effectiveGasPrice": "0x7",
                   "contractAddress": "0x" + "12" * 20}
        replies = {
            "eth_getBlockByNumber": {"number": hex(BLOCK), "hash": BLOCK_HASH, "baseFeePerGas": "0x7", "timestamp": "0x1"},
            "eth_blockNumber": hex(BLOCK), "eth_chainId": hex(31337),
            "eth_accounts": ["0x" + "ab" * 20, "0x" + "bc" * 20],
            "evm_setNextBlockTimestamp": None, "anvil_setNextBlockBaseFeePerGas": None,
            "eth_sendTransaction": sent_hash, "eth_getTransactionReceipt": receipt,
        }
        bytecodes = {name: "0x00" for name in NAMES}

        def local_rpc(method, params):
            if method == "eth_getTransactionReceipt":
                self.assertEqual(params, [sent_hash])
            return replies[method]

        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "data").mkdir()
            path = root / "data" / f"local-{BLOCK}.jsonl.gz"
            with record(path, bytecodes, local_rpc) as rpc:
                with self.assertRaisesRegex(ValueError, "receipt hash"):
                    measure(rpc, bytecodes)
            with (
                patch("measure.ROOT", root), patch("socket.socket", side_effect=AssertionError("opened a socket")),
                patch("subprocess.Popen", side_effect=AssertionError("started a process")),
                self.assertRaisesRegex(ValueError, "receipt hash"),
            ):
                run(offline=True)

    def test_replay_rejects_wrong_order_missing_and_extra_calls(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "local.jsonl.gz"
            with record(path, {}, lambda method, params: "0x1") as rpc:
                rpc("eth_blockNumber", [])
            with self.assertRaisesRegex(ValueError, "differs"), replay(path) as (rpc, _):
                rpc("eth_chainId", [])
            with self.assertRaisesRegex(ValueError, "missing evidence"), replay(path) as (rpc, _):
                rpc("eth_blockNumber", [])
                rpc("eth_chainId", [])
            with self.assertRaisesRegex(ValueError, "additional RPC"), replay(path):
                pass

    def test_failed_measurement_keeps_returned_hash_and_prior_recording(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "local.jsonl.gz"
            path.write_bytes(b"previous run")
            with self.assertRaisesRegex(ValueError, "bad receipt"), record(path, {}, lambda *_: "0x1") as rpc:
                rpc("eth_sendTransaction", [{}])
                raise ValueError("bad receipt")
            self.assertEqual(path.read_bytes(), b"previous run")
            partial, = path.parent.glob("*.partial.gz")
            with replay(partial) as (rpc, _):
                self.assertEqual(rpc("eth_sendTransaction", [{}]), "0x1")


class LocalSendTest(unittest.TestCase):
    def test_rejects_non_loopback_before_connecting(self):
        with patch("measure.HTTPConnection") as connect, self.assertRaisesRegex(ValueError, "loopback"):
            send_local("http://192.0.2.1:8545", "local-id", [])
        connect.assert_not_called()

    def test_wrong_loopback_process_receives_only_the_identity_check(self):
        with patch("measure.HTTPConnection") as connect:
            conn = connect.return_value
            conn.getresponse.return_value = io.BytesIO(b'{"id":1,"result":{"instanceId":"other-id"}}')
            with self.assertRaisesRegex(ValueError, "Anvil child"):
                send_local("http://127.0.0.1:8545", "local-id", [])
            self.assertEqual([json.loads(call.args[2])["method"] for call in conn.request.call_args_list],
                             ["anvil_metadata"])


if __name__ == "__main__":
    unittest.main()
