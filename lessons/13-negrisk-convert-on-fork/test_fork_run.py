"""Small fork-read and Forge trace fixtures that never open a socket."""

import gzip
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import fork_run as fork


def sample():
    def word(value):
        return f"0x{value:064x}"

    questions = [
        {"questionId": word(256 + i), "conditionId": word(320 + i),
         "yesToken": str(100 + 2 * i), "noToken": str(101 + 2 * i)}
        for i in range(3)
    ]
    candidate = {"block": 123, "blockHash": word(555), "marketId": word(256),
                 "eventId": "101", "questionCount": len(questions), "questions": questions}

    def node(address, selector, arguments, result):
        data = selector + "".join(f"{x:064x}" for x in arguments)
        return {"parent": 0, "trace": {"success": True, "address": address, "data": data, "output": word(result)}}

    unit = fork.UNIT

    def token_balance(token, amount):
        return node(fork.CTF, "0x00fdd58e", [fork.ACTOR, int(token)], amount)

    def cash(amount):
        return node(fork.PUSD, "0x70a08231", [fork.ACTOR], amount)

    setup = [
        node(fork.LEGACY, "0xb7f75d2c", [256], 3),
        node(fork.LEGACY, "0x7ae2e67b", [256], 0),
        node(fork.LEGACY, "0x2582cb5e", [256], 0),
        cash(2 * unit),
    ]
    for i, q in enumerate(questions):
        setup.append(node(fork.LEGACY, "0x04329c03", [256 + i], 320 + i))
        setup.append(node(fork.CTF, "0xdd34de67", [320 + i], 0))
        for flag, side in ((1, "yesToken"), (0, "noToken")):
            setup.append(node(fork.LEGACY, "0x752b5ba5", [256 + i, flag], int(q[side])))
            setup.append(token_balance(q[side], 0))

    tests = {}
    for n, name in enumerate(["test_OneNo()", "test_TwoNos()"], 1):
        unspent = (2 - n) * unit
        returned = (n - 1) * unit
        execution = [cash(unspent), cash(unspent + returned)]
        for q in questions[:n]:
            execution.append(node(fork.ADAPTER, "0x72ce4275", [int(fork.PUSD, 16), 0,
                                  int(q["conditionId"], 16), 160, unit, 2, 1, 2], 0))
        execution.append(node(fork.ADAPTER, "0xc64748c4", [256, (1 << n) - 1, unit], 0))
        for i, q in enumerate(questions):
            if i < n:
                execution.extend([token_balance(q["yesToken"], unit), token_balance(q["noToken"], unit)])
            execution.extend([token_balance(q["yesToken"], unit), token_balance(q["noToken"], 0)])
        logs = ["Polygon block: 123", "questions: 3", "conversion fee (bps): 0",
                f"NO positions converted: {n}", f"each complementary YES (base units): {unit}",
                f"pUSD returned (base units): {returned}", "split gas: 100",
                "convert gas: 300", "split plus convert gas: 400"]
        tests[name] = {"status": "Success", "decoded_logs": logs,
                       "traces": [["Setup", {"arena": setup}], ["Execution", {"arena": execution}]]}
    return candidate, {"test/NegRisk.t.sol:NegRiskTest": {"test_results": tests}}


class ForkTest(unittest.TestCase):
    def test_proxy_accepts_only_pinned_reads(self):
        c, _ = sample()
        address = fork.CTF
        self.assertEqual(fork.pin("eth_getBalance", [address, {"blockHash": c["blockHash"]}], c),
                         ("eth_getBalance", [address, "0x7b"]))
        for method, params in (("eth_sendRawTransaction", ["0x"]), ("eth_getCode", [address, "0x7a"]),
                               ("eth_getBlockByHash", ["0x00", False])):
            with self.subTest(method=method), self.assertRaises(ValueError):
                fork.pin(method, params, c)

    def test_full_saved_fixture_replays_without_network(self):
        candidate, output = sample()
        cbytes = json.dumps(candidate).encode()
        stdout = json.dumps(output).encode()
        provider = fork.PROVIDERS[0]
        header = {"number": "0x7b", "hash": candidate["blockHash"]}
        batches = [
            ([("eth_chainId", [])], ["0x89"]),
            ([("eth_getBlockByNumber", ["0x7b", False])], [header]),
            ([(m, [fork.CTF, "0x7b"]) for m in fork.ACCOUNT], ["0x0", "0x12", "0x1"]),
            ([("eth_getStorageAt", [fork.CTF, "0x0", "0x7b"])], ["0x" + "00" * 32]),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            responses = []
            for calls, values in batches:
                replies = [{"jsonrpc": "2.0", "id": i, "result": v} for i, v in enumerate(values, 1)]
                responses.append(json.dumps(replies).encode())
            with patch("evidence.urllib.request.build_opener") as build:
                response = build.return_value.open.return_value
                response.status = 200
                response.headers = {}
                response.read.side_effect = responses
                reads = fork.ForkReads(directory, provider, candidate)
                for calls, _ in batches:
                    reads.read(*calls[0])
                # A second member of the same account batch needs no additional reply.
                self.assertEqual(reads.read("eth_getCode", [fork.CTF, "0x7b"]), "0x12")
                self.assertEqual(response.read.call_count, len(batches))
            manifest = {"provider": provider, "candidateSha256": fork.digest(cbytes),
                        "block": candidate["block"], "blockHash": candidate["blockHash"],
                        "forgeSha256": fork.digest(stdout), "batches": reads.batches}
            (directory / "manifest.json").write_text(json.dumps(manifest))
            (directory / "forge.json.gz").write_bytes(gzip.compress(stdout))
            with patch("evidence.urllib.request.build_opener", side_effect=AssertionError("network")):
                result = fork.replay(directory, cbytes)
                self.assertEqual(result["runs"][1]["finalYes"], [fork.UNIT] * 3)
                self.assertEqual(result["runs"][1]["returnedPusd"], fork.UNIT)
                with self.assertRaisesRegex(ValueError, "Candidate differs"):
                    fork.replay(directory, cbytes + b" ")
                body = next(directory.rglob("0001.body"))
                body.write_bytes(body.read_bytes() + b" ")
                with self.assertRaisesRegex(ValueError, "Changed HTTP body"):
                    fork.replay(directory, cbytes)

    def test_rejects_wrong_observed_balance(self):
        c, report = sample()
        tests = report["test/NegRisk.t.sol:NegRiskTest"]["test_results"]
        traces = tests["test_TwoNos()"]["traces"][1][1]["arena"]
        traces[-1]["trace"]["output"] = f"0x{1:064x}"
        with self.assertRaisesRegex(ValueError, "Wrong noToken balance"):
            fork.report(json.dumps(report), c)

    def test_requires_correct_rpc_ids_and_header(self):
        from unittest.mock import Mock
        evidence = Mock()
        c, _ = sample()
        for reply in ([{"id": True, "result": "0x89"}], [{"id": 2, "result": "0x89"}]):
            evidence.request.return_value = reply, "now"
            with self.assertRaisesRegex(ValueError, "RPC ID"):
                fork.read_results(evidence, fork.PROVIDERS[0], [("eth_chainId", [])], c)
        evidence.request.return_value = [{"id": 1, "result": {"number": "0x7b", "hash": "wrong"}}], "now"
        with self.assertRaisesRegex(ValueError, "Incorrect fork header"):
            fork.read_results(evidence, fork.PROVIDERS[0], [("eth_getBlockByNumber", ["0x7b", False])], c)


if __name__ == "__main__":
    unittest.main()
