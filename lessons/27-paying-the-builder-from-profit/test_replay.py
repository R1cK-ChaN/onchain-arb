"""Small, file-only checks for the transaction evidence."""

from contextlib import redirect_stdout
from io import StringIO
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fork_cache import BLOCK, BLOCK_HASH
from fork_results import MULTICALL, reserve_calldata
from measure import GWEI, INPUT, RECIPIENT, SHOCK, WETH, check_child, check_setup, main, prepare_market, save_json


ALICE, BOB, ARB, GAP = (f"0x{value:040x}" for value in range(1, 5))
FORK = {"number": hex(BLOCK), "hash": BLOCK_HASH, "timestamp": "0x100"}
APPROVE = f"0x095ea7b3{int(ARB, 16):064x}{INPUT:064x}"


def child_of(parent, block_id, transactions):
    number = hex(int(parent["number"], 16) + 1)
    block_hash = f"0x{block_id:064x}"
    block = {
        "parentHash": parent["hash"], "hash": block_hash, "number": number,
        "timestamp": hex(int(parent["timestamp"], 16) + 12), "miner": RECIPIENT,
        "baseFeePerGas": hex(GWEI), "withdrawals": [], "transactions": [],
    }
    hashes, receipts = [], []
    for index, (sender, to, data, value, status, gas, created) in enumerate(transactions):
        tx_hash = f"0x{100 * block_id + index:064x}"
        location = {"blockHash": block_hash, "blockNumber": number, "transactionIndex": hex(index)}
        block["transactions"].append({
            **location, "from": sender, "to": to, "input": data, "value": hex(value), "hash": tx_hash,
        })
        hashes.append(tx_hash)
        receipts.append({
            **location, "from": sender, "to": to, "status": status, "transactionHash": tx_hash,
            "effectiveGasPrice": hex(2 * GWEI), "gasUsed": hex(gas), "logs": [],
            "contractAddress": created,
        })
    return {"sentHashes": hashes, "block": block, "receipts": receipts}


def setup_records():
    operations = [
        (ALICE, None, "0x60", 0, ARB),
        (ALICE, WETH, "0xd0e30db0", SHOCK, None),
        (ALICE, WETH, APPROVE, 0, None),
        (BOB, WETH, "0xd0e30db0", SHOCK, None),
        (BOB, WETH, APPROVE, 0, None),
        (ALICE, None, "0x61", SHOCK, GAP),
    ]
    records = []
    parent = FORK
    for number, (sender, to, data, value, created) in enumerate(operations, 1):
        record = child_of(parent, number, [(sender, to, data, value, "0x1", 21_000, created)])
        records.append(record)
        parent = record["block"]
    return records


BIDS = ((BOB, 7500), (ALICE, 2500))


def bid_record(parent, bids=BIDS, floor=0, statuses=("0x1", "0x0"), gases=(21_001, 21_002), payment=3, block_id=7):
    transactions = [
        (sender, ARB, f"0xe3541a83{INPUT:064x}{share:064x}{floor:064x}", 0, status, gas, None)
        for (sender, share), status, gas in zip(bids, statuses, gases, strict=True)
    ]
    record = child_of(parent, block_id, transactions)
    record.update(balanceBefore=11, balanceAfter=11 + sum(gases) * GWEI + payment)
    return record


def synthetic_forge_output(gross, untouched, second):
    def win(paid):
        return f"gross WETH wei: {gross}\npaid ETH wei: {paid}\nkept WETH wei: {gross - paid}\n"

    low, high = gross // 4, 3 * gross // 4
    losing = f"losing quote WETH wei: {second}\n"
    logs = {
        "EitherOrderPaysOnlyTheFirstBid": win(low) + losing + win(high) + losing,
        "ExactBreakEvenRevertsAndOneWeiProfitSucceeds": "",
        "InvalidShareReverts": "",
        "LossPaysNothing": f"losing quote WETH wei: {untouched}\n",
        "OneWeiAboveNetRollsEverythingBack": win(high),
        "RecipientRejectsEthAndUndoesTheTrade": "",
        "ZeroAndFullShare": win(0) + win(gross),
    }
    tests = "".join(f"[PASS] test_{name}()\n{log}" for name, log in logs.items())
    return tests + "Suite result: ok. 7 passed; 0 failed; 0 skipped; finished in 1ms\n"


class ReplayTest(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.setup_records = setup_records()
        self.parent = self.setup_records[-1]["block"]
        self.bid = bid_record(self.parent)

    def check_bid(self, record):
        return check_child(record, self.parent, BIDS, 0, ["0x1", "0x0"], 3, ARB)

    def run_setup_fixture(self):
        for filename, contract, code in (("ProfitBid.sol", "ProfitBid", "0x60"), ("ProfitBid.t.sol", "OpenGap", "0x61")):
            artifact = self.directory / "out" / filename / f"{contract}.json"
            artifact.parent.mkdir(parents=True)
            artifact.write_text(json.dumps({"bytecode": {"object": code}}))
        pending = iter(self.setup_records)
        record = None

        def rpc(method, *params):
            nonlocal record
            if method == "eth_sendTransaction":
                record = next(pending)
                sent, = params
                tx, = record["block"]["transactions"]
                self.assertEqual((sent["from"], sent.get("to"), sent["data"], sent["value"]),
                                 (tx["from"], tx["to"], tx["input"], tx["value"]))
                return record["sentHashes"][0]
            if method == "eth_getTransactionReceipt":
                self.assertEqual(params, (record["sentHashes"][0],))
                return record["receipts"][0]
            if method == "eth_getBlockByNumber":
                self.assertEqual(params, (record["block"]["number"], True))
                return record["block"]
            self.assertIn(method, {"anvil_setBlockTimestampInterval", "anvil_setCoinbase", "anvil_setBalance", "evm_mine"})

        with patch("measure.DATA", self.directory), patch("measure.ROOT", self.directory):
            return prepare_market(rpc, (ALICE, BOB), FORK, self.directory)

    def test_capture_saves_all_six_raw_setup_receipts_headers_and_send_results(self):
        self.setup_records[0]["receipts"][0]["cumulativeGasUsed"] = "0x5208"
        self.setup_records[0]["block"]["extraData"] = "0x1234"
        captured = self.run_setup_fixture()
        saved = json.loads((self.directory / "setup-blocks.json").read_text())
        self.assertEqual(saved, self.setup_records)
        self.assertEqual(captured, saved)
        self.assertEqual(check_setup(saved, FORK), ARB)

    def test_capture_keeps_wrong_receipt_and_separate_send_result_for_diagnosis(self):
        self.setup_records[1]["receipts"][0]["transactionHash"] = self.setup_records[0]["sentHashes"][0]
        with self.assertRaisesRegex(ValueError, "hash"):
            self.run_setup_fixture()
        saved = json.loads((self.directory / "setup-blocks.json").read_text())
        self.assertEqual(saved, self.setup_records[:2])
        self.assertNotEqual(saved[1]["sentHashes"][0], saved[1]["receipts"][0]["transactionHash"])

    def test_saved_setup_and_bid_replay_without_a_node(self):
        setup_path = self.directory / "setup-blocks.json"
        bid_path = self.directory / "local-blocks.json"
        save_json(setup_path, self.setup_records)
        save_json(bid_path, [self.bid])
        with (
            patch("socket.socket", side_effect=AssertionError("replay opened a socket")),
            patch("subprocess.Popen", side_effect=AssertionError("replay launched a subprocess")),
        ):
            setup = json.loads(setup_path.read_text())
            bid, = json.loads(bid_path.read_text())
            self.assertEqual(setup, self.setup_records)
            self.assertEqual(bid, self.bid)
            self.assertEqual(check_setup(setup, FORK), ARB)
            self.assertEqual(self.check_bid(bid), ([21_001, 21_002], 42_003 * GWEI, 3))

    def test_offline_cli_rebuilds_a_complete_handmade_run(self):
        # These synthetic pools give a common quote at the two fixed break-even inputs.
        # Only the pinned header and this one Multicall3 reply are needed for the quotes.
        words = [32, 2, 64, 256, 1, 64, 96, 100, 100 * 10**18, 0, 1, 64, 96, 100, 114131002364396529085, 0]
        call = json.dumps(["eth_call", [{"to": MULTICALL, "data": reserve_calldata()}, hex(BLOCK)]])
        header = json.dumps(["eth_getBlockByNumber", [hex(BLOCK), False]])
        reserve_reply = "0x" + "".join(f"{word:064x}" for word in words)
        save_json(self.directory / f"mainnet-{BLOCK}.json", {header: FORK, call: reserve_reply})
        save_json(self.directory / "fork.json", {**FORK, "recipientCode": "0x"})
        setup_path = self.directory / "setup-blocks.json"
        save_json(setup_path, self.setup_records)
        gross, untouched, second = 351514556038858242, 4376990012590042677, 3321737317190801074
        (self.directory / "forge.txt").write_text(synthetic_forge_output(gross, untouched, second))
        low, high = gross // 4, 3 * gross // 4
        orders = [
            bid_record(self.parent, ((BOB, 0), (ALICE, 2500)), gases=(21_000, 21_002), payment=0, block_id=7),
            bid_record(self.parent, ((ALICE, 2500), (BOB, 7500)), payment=low, block_id=8),
            bid_record(self.parent, BIDS, payment=high, block_id=9),
        ]
        exact = gross - high
        floors = [
            bid_record(self.parent, ((BOB, 7500),), exact, ("0x1",), (21_003,), high, 10),
            bid_record(self.parent, ((BOB, 7500),), exact + 1, ("0x0",), (21_004,), 0, 11),
        ]
        save_json(self.directory / "local-blocks.json", orders)
        save_json(self.directory / "floor-blocks.json", floors)
        with (
            patch("measure.DATA", self.directory),
            patch("sys.argv", ["measure.py", "--offline"]),
            patch("socket.socket", side_effect=AssertionError("offline opened a socket")),
            patch("subprocess.Popen", side_effect=AssertionError("offline launched a subprocess")),
            redirect_stdout(StringIO()) as stdout,
        ):
            main()
            report = stdout.getvalue()
            self.assertIn(f"gross {gross} WETH wei", report)
            self.assertIn(f"untouched {untouched}, after winner {second}", report)
            self.assertEqual(report.count(" bps |"), 3)
            self.assertIn(f"floor {exact}: status 0x1, 21003 gas", report)
            self.assertIn(f"floor {exact + 1}: status 0x0, 21004 gas", report)
            self.assertIn("8 micro-USDC", report)

            self.setup_records[2]["receipts"][0]["transactionHash"] = self.setup_records[1]["sentHashes"][0]
            save_json(setup_path, self.setup_records)
            with self.assertRaisesRegex(ValueError, "hash"):
                main()

    def test_offline_cli_with_missing_evidence_stays_offline(self):
        with (
            patch("measure.DATA", self.directory),
            patch("sys.argv", ["measure.py", "--offline"]),
            patch("socket.socket", side_effect=AssertionError("offline opened a socket")),
            patch("subprocess.Popen", side_effect=AssertionError("offline launched a subprocess")),
            self.assertRaises(FileNotFoundError),
        ):
            main()
        self.assertEqual(list(self.directory.iterdir()), [])

    def test_setup_receipt_and_header_must_belong_to_the_sent_transaction(self):
        for target, field, wrong in [
            ("receipt", "transactionHash", self.setup_records[0]["sentHashes"][0]),
            ("receipt", "blockHash", self.parent["hash"]),
            ("block", "parentHash", FORK["hash"]),
        ]:
            with self.subTest(target=target, field=field):
                records = setup_records()
                second = records[1]
                (second["receipts"][0] if target == "receipt" else second["block"])[field] = wrong
                with self.assertRaises(ValueError):
                    check_setup(records, FORK)

    def test_replay_requires_all_six_setup_blocks(self):
        with self.assertRaises(ValueError):
            check_setup(self.setup_records[:-1], FORK)

    def test_child_checks_the_send_result_independently_of_block_and_receipt(self):
        self.bid["sentHashes"][0] = self.setup_records[0]["sentHashes"][0]
        with self.assertRaises(ValueError):
            self.check_bid(self.bid)

    def test_child_receipt_must_belong_to_its_block(self):
        self.bid["receipts"][1]["blockHash"] = self.parent["hash"]
        with self.assertRaises(ValueError):
            self.check_bid(self.bid)

    def test_child_rejects_different_bids_and_floors(self):
        tx = self.bid["block"]["transactions"][0]
        for share, floor in ((2500, 0), (7500, 1)):
            with self.subTest(share=share, floor=floor):
                tx["input"] = f"0xe3541a83{INPUT:064x}{share:064x}{floor:064x}"
                with self.assertRaises(ValueError):
                    self.check_bid(self.bid)


if __name__ == "__main__":
    unittest.main()
