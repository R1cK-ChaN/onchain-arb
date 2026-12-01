import gzip
import hashlib
import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch

import fork_results as fork
from rpc_evidence import RpcEvidence


def sample_dust(name):
    account = "0x" + "12" * 20
    v3 = "0x88e6a0c2ddd26feeb64f039a2c41296fcb3f5640"
    v2 = "0xb4e16d0168e52d35cacd2c6185b44281ec28c9dc"
    forward = name == "test_OneMicroV3ThenV2RevertsAndRestoresUsdc"

    def word(n):
        return f"{n:064x}"

    def frame(depth, address, data, output, success=True, caller=account):
        return {"trace": dict(depth=depth, address=address, caller=caller, data=data, output=output, success=success)}

    balance = "0x70a08231" + word(int(account, 16))
    msg = b"UniswapV2: INSUFFICIENT_OUTPUT_AMOUNT"
    revert = "0x08c379a0" + word(32) + word(len(msg)) + (msg + bytes(-len(msg) % 32)).hex()
    weth = 0 if forward else 9
    nodes = [frame(0, account, "0x", "0x"),
             frame(1, fork.USDC, balance, "0x" + word(100)),
             frame(1, account, "0xcce9be5f", revert if forward else "0x" + word(0), not forward),
             frame(2, v3, "0x128acb08", "0x" + word(int(forward)) + word(weth)),
             frame(2, v2, "0x022c0d9f" + word(0) + word(weth), revert if forward else "0x", not forward),
             frame(1, fork.USDC, balance, "0x" + word(100 if forward else 99))]
    if not forward:
        nodes.append(frame(3, fork.WETH, "0xa9059cbb" + word(int(account, 16)) + word(weth),
                           "0x" + word(1), caller=v2))
    return {"status": "Success", "traces": [["Execution", {"arena": nodes}]]}


class ForkReplayTests(unittest.TestCase):
    def make_suites(self):
        gas = {}
        for name, label in fork.GAS_TESTS.items():
            gas[f"{name}()"] = {
                "status": "Success",
                "decoded_logs": ["gas before refund: 110", "gas refund: 10", "gas after refund: 100", f"{label}: 7"],
            }
        dust = {f"{name}()": sample_dust(name) for name in fork.DUST_TESTS}
        return {"test/Gas.t.sol:GasTest": {"test_results": gas},
                "test/Gas.t.sol:OneMicroUsdcTest": {"test_results": dust}}

    def test_recorded_read_and_forge_result_replay_without_network_or_process(self):
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            run = data / "20260101T120000.000000Z"
            run.mkdir()
            archive = RpcEvidence(data / "rpc", "https://archive.example")
            addr = "0x" + "ab" * 20
            header = {"number": hex(fork.BLOCK), "hash": fork.BLOCK_HASH}
            reads = [("eth_getBlockByNumber", ["latest", False], header),
                     ("eth_getBalance", [addr, hex(fork.BLOCK)], "0x7"),
                     ("eth_getCode", [addr, {"blockHash": fork.BLOCK_HASH}], "0x"),
                     ("eth_getTransactionCount", [addr, hex(fork.BLOCK)], "0x1"),
                     ("eth_getStorageAt", [addr, "0x0", hex(fork.BLOCK)], "0x00")]
            journal = []
            for i, (method, params, result) in enumerate(reads):
                response = BytesIO(json.dumps({"id": 1, "jsonrpc": "2.0", "result": result}).encode())
                response.status, response.headers = 200, {}
                archive.opener.open = Mock(return_value=response)
                request = json.dumps({"id": i, "jsonrpc": "2.0", "method": method, "params": params})
                reply = fork.reply_to(request, archive)
                self.assertEqual(json.loads(reply)["id"], i)
                journal.append(dict(request=request, reply=reply, provider="127.0.0.1", status=200,
                                    retry_after=None, attempt=1, utc=fork.utc_now()))
            with gzip.open(run / "relay.jsonl.gz", "wt") as output:
                for row in journal:
                    output.write(json.dumps(row) + "\n")
            (run / "run.json").write_text(json.dumps(
                dict(block=fork.BLOCK, block_hash=fork.BLOCK_HASH, exit_code=0, provider=archive.provider,
                     test_sha256=hashlib.sha256((fork.ROOT / "test/Gas.t.sol").read_bytes()).hexdigest())))
            (run / "forge.json.gz").write_bytes(gzip.compress(json.dumps(self.make_suites()).encode()))
            (data / "selected").write_text(run.name + "\n")
            with patch("rpc_evidence.build_opener", side_effect=AssertionError), \
                    patch("subprocess.run", side_effect=AssertionError):
                result = fork.load_fork_results(data)
                self.assertEqual((result["test_V2ThenV3"]["amount_out"], result["test_V3Hop"]["gas"]), (7, 100))
                journal[0]["reply"] = "{}"
                with gzip.open(run / "relay.jsonl.gz", "wt") as output:
                    output.writelines(json.dumps(row) + "\n" for row in journal)
                with self.assertRaisesRegex(ValueError, "differs"):
                    fork.load_fork_results(data)

    def test_no_write_or_unpinned_state_reaches_archive(self):
        archive = Mock()
        for method, params in [("eth_sendTransaction", [{}]), ("eth_getBlockByNumber", ["pending", False]),
                               ("eth_getStorageAt", ["0x" + "00" * 20, "0x0", "0x1"])]:
            with self.subTest(method=method), self.assertRaises(ValueError):
                fork.answer({"id": 1, "method": method, "params": params}, archive)
        archive.call.assert_not_called()

    def test_v3_first_must_actually_produce_zero_weth(self):
        name = "test_OneMicroV3ThenV2RevertsAndRestoresUsdc"
        dust = sample_dust(name)
        dust["traces"][0][1]["arena"][3]["trace"]["output"] = "0x" + f"{1:064x}" + "f" * 64
        with self.assertRaisesRegex(ValueError, "swap deltas"):
            fork.dust_result(name, dust)

    def test_forge_failure_and_inconsistent_refund(self):
        suites = self.make_suites()
        case = suites["test/Gas.t.sol:GasTest"]["test_results"]["test_V3Hop()"]
        case["status"] = "Failure"
        with self.assertRaisesRegex(ValueError, "Failure"):
            fork.checked_results(suites)
        case["status"] = "Success"
        case["decoded_logs"][2] = "gas after refund: 99"
        with self.assertRaisesRegex(ValueError, "refund"):
            fork.checked_results(suites)


if __name__ == "__main__":
    unittest.main()
