"""Offline receipt classification, fee arithmetic and output tests."""

import csv
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

import probes
import swaps


def addr(number):
    return f"0x{number:040x}"


BOT, OTHER, EOA = map(addr, (1001, 1002, 1003))
A, B = map(addr, (501, 502))
PAIR, SECOND_PAIR = map(addr, (100, 200))
POOLS = {
    PAIR: swaps.Pool(swaps.UNISWAP_V2, A, B),
    SECOND_PAIR: swaps.Pool(swaps.AERODROME, A, B),
}


def swap(emitter, amounts):
    topic = swaps.SWAP_BY_FACTORY[POOLS[emitter].factory]
    return {"address": emitter, "topics": [topic, "0x" + "00" * 32, "0x" + "00" * 32],
            "data": "0x" + "".join(f"{n:064x}" for n in amounts)}


def receipt(target, gas, *, logs=(), status=1, tx_type=2):
    return {"to": target, "type": hex(tx_type), "gasUsed": hex(gas * 10_000),
            "effectiveGasPrice": "0x2", "l1Fee": "0x3", "status": hex(status), "logs": list(logs)}


def block(number, receipts):
    for index, item in enumerate(receipts):
        item.update(blockNumber=hex(number), transactionIndex=hex(index),
                    transactionHash=f"0x{number * 20 + index:064x}")
    return {
        "number": hex(number), "hash": f"0x{number:064x}", "timestamp": hex(2 * number),
        "gasUsed": hex(sum(int(r["gasUsed"], 16) for r in receipts)), "baseFeePerGas": "0x2",
    }, receipts


class FeeTests(unittest.TestCase):
    def test_operator_fee_before_and_after_jovian(self):
        item = {
            "type": "0x2", "gasUsed": hex(21_001), "effectiveGasPrice": hex(2**60),
            "l1Fee": "0xa", "operatorFeeScalar": hex(99), "operatorFeeConstant": "0x7",
        }
        execution = 21_001 * 2**60
        self.assertEqual(probes.fee_parts(item), (execution, 10, 9))
        self.assertEqual(probes.fee_parts(dict(item, daFootprintGasScalar="0x1")),
                         (execution, 10, 207_909_907))

    def test_missing_fees_and_deposit(self):
        self.assertEqual(probes.fee_parts({"type": "0x7e"}), (0, 0, 0))
        item = receipt(BOT, 10)
        for field in ("effectiveGasPrice", "l1Fee"):
            with self.subTest(field=field), self.assertRaises(KeyError):
                probes.fee_parts({k: v for k, v in item.items() if k != field})
        for field in ("operatorFeeConstant", "operatorFeeScalar"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                probes.fee_parts(dict(item, **{field: "0x1"}))


class WindowTests(unittest.TestCase):
    def setUp(self):
        buy = swap(PAIR, (7, 0, 0, 10))
        sell = swap(SECOND_PAIR, (0, 10, 8, 0))
        self.blocks = [
            block(15, [
                receipt(BOT, 25, tx_type=probes.DEPOSIT), receipt(BOT, 10),
                receipt(EOA, 5), receipt(OTHER, 8), receipt(BOT, 15, status=0), receipt(None, 7),
            ]),
            block(16, [
                receipt(BOT, 20), receipt(BOT, 25, logs=[buy]), receipt(BOT, 40, logs=[buy, sell]),
                receipt(EOA, 5), receipt(OTHER, 10, status=0), receipt(OTHER, 10),
                receipt(addr(4), 20, logs=[{"topics": []}]),
            ]),
        ]

    def classify(self, minimum):
        reader = Mock()
        reader.contracts.side_effect = lambda targets, header: {t: t != EOA for t in targets}
        with patch("probes.verified_pools", side_effect=lambda emitters, _: {
            emitter: POOLS[emitter] for emitter in emitters
        }):
            return probes.classify(reader, self.blocks, minimum)

    def report(self, rows, groups, pools):
        output = io.StringIO()
        with redirect_stdout(output):
            probes.print_report(self.blocks, rows, groups, pools)
        return output.getvalue().splitlines()

    def test_cycle_gas_reverts_and_rate_have_separate_denominators(self):
        rows, groups, pools = self.classify(2)
        self.assertEqual(set(groups), {BOT, OTHER})
        self.assertEqual(pools, POOLS)
        self.assertEqual([row.route for row in groups[BOT] if row.route], [(A, B, A)])
        report = self.report(rows, groups, pools)
        self.assertIn("13 receipts, 2000000 block gas used", report)
        self.assertIn("deposits | 1 | 250000 | 12.500% | 0", report)
        self.assertIn("all candidate silent calls | 4 | 480000 | 24.000% | 960012", report)
        self.assertIn("all reverted transactions | 2 | 250000 | 12.500% | 500006", report)
        self.assertIn("silent at cycle targets | 2 | 300000 | 15.000% | 600006", report)
        self.assertIn("reverts at cycle targets | 1 | 150000 | 7.500% | 300003", report)
        self.assertIn(f"{BOT} | 5 | 2 | 1 | 20.000% | 1 | 1 | 2 | 300000 | 600006", report)
        self.assertIn("Fill rate at cycle targets 1/5 = 20.000%", report)

    def test_no_contract_reaches_threshold(self):
        rows, groups, pools = self.classify(3)
        self.assertEqual(groups, {})
        self.assertEqual(pools, {})
        report = self.report(rows, groups, pools)
        self.assertIn("silent at cycle targets | 0 | 0 | 0.000% | 0", report)
        self.assertIn("Fill rate at cycle targets 0/0 = n/a", report)

    def test_verified_v2_swap_with_two_inputs_counts_without_a_simple_leg(self):
        # At reserves (100000, 100000), the fee-adjusted product after this
        # swap is 10000259031988918, above the required 10000000000000000.
        log = swap(PAIR, (102, 1, 0, 100))
        self.blocks = [block(15, [receipt(BOT, 10), receipt(BOT, 25, logs=[log])])]
        _, groups, _ = self.classify(1)
        tx = groups[BOT][1]
        self.assertTrue(tx.has_swap)
        self.assertIsNone(swaps.decode_swap(log, POOLS[PAIR]))
        self.assertEqual(tx.route, ())

    def test_later_contract_code_does_not_qualify_an_earlier_transfer(self):
        reader = Mock()
        def codes(targets, header):
            deployed = int(header["number"], 16) == 16
            return {t: t == OTHER or (t == BOT and deployed) for t in targets}
        reader.contracts.side_effect = codes
        rows, groups, _ = probes.classify(reader, self.blocks, 2)
        self.assertEqual(set(groups), {OTHER})
        self.assertFalse(rows[1].contract)
        self.assertTrue(rows[6].contract)

    def csv_entries(self, rows, groups):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "transactions.csv"
            probes.save_csv(path, rows, groups)
            with path.open(newline="") as handle:
                return list(csv.DictReader(handle))

    def test_cycle_target_attempts_exclude_a_predeployment_transfer(self):
        fill = receipt(BOT, 40, logs=[swap(PAIR, (7, 0, 0, 10)), swap(SECOND_PAIR, (0, 10, 8, 0))])
        self.blocks = [
            block(15, [receipt(BOT, 3)]),
            block(16, [receipt(BOT, 10) for _ in range(5)] + [fill]),
        ]
        reader = Mock()
        reader.contracts.side_effect = lambda targets, header: {
            target: header["number"] == hex(16) for target in targets
        }
        with patch("probes.verified_pools", return_value=POOLS):
            rows, groups, pools = probes.classify(reader, self.blocks, 5)
        self.assertIn("Fill rate at cycle targets 1/6 = 16.667%", self.report(rows, groups, pools))

        entries = self.csv_entries(rows, groups)
        for field in ("frequent_contract_call", "cycle_target_call"):
            self.assertEqual([row[field] for row in entries], ["0"] + ["1"] * 6)
        self.assertEqual([row["silent_contract_call"] for row in entries], ["0"] + ["1"] * 5 + ["0"])
        self.assertEqual([row["screened_swap"] for row in entries], [""] + ["0"] * 5 + ["1"])

    def test_csv_covers_every_position_and_keeps_the_receipt_fields(self):
        rows, groups, _ = self.classify(2)
        entries = self.csv_entries(rows, groups)
        expected = [(15, i) for i in range(6)] + [(16, i) for i in range(7)]
        self.assertEqual([(int(r["block"]), int(r["position"])) for r in entries], expected)
        self.assertEqual(entries[0]["cycle_target_call"], "0")  # deposit to BOT
        self.assertEqual(entries[1]["silent_contract_call"], "1")
        self.assertEqual(entries[2]["silent_contract_call"], "0")  # transfer to EOA
        self.assertEqual(entries[5]["target"], "")  # contract creation
        self.assertEqual(entries[7]["token_route"], "")  # one-way swap
        self.assertEqual(entries[8], {
            "block": "16", "position": "2", "tx_hash": f"0x{322:064x}", "target": BOT,
            "type": "0x2", "status": "1", "gas_used": "400000", "log_count": "2",
            "execution_wei": "800000", "l1_fee_wei": "3", "operator_fee_wei": "0",
            "fee_paid_wei": "800003", "silent_contract_call": "0", "frequent_contract_call": "1",
            "cycle_target_call": "1", "screened_swap": "1", "token_route": f"{A} {B} {A}",
        })


class ReplayTests(unittest.TestCase):
    @patch("evidence.time.sleep")
    def test_numeric_and_finalized_runs_replay_from_raw_replies(self, _):
        from test_chain import URL, block_fixture, rpc_reply

        header, receipts = block_fixture()
        header.update(timestamp="0x20", timestampMs="0x7d00", baseFeePerGas="0x2")
        for item in receipts:
            item.update(to=BOT, type="0x2", status="0x1", effectiveGasPrice="0x2", l1Fee="0x3")
        methods = {
            "eth_chainId": lambda params: "0x2105", "eth_getBlockByNumber": lambda params: header,
            "eth_getBlockReceipts": lambda params: receipts, "eth_getCode": lambda params: "0x00",
        }
        with tempfile.TemporaryDirectory() as path:
            folder = Path(path)
            # Simulate installation over the earlier decoded-only cache.
            (folder / "blocks").mkdir()
            (folder / "blocks" / "16.json.gz").write_bytes(b"old cache")
            def run(*args):
                argv = ["probes.py", "--data-dir", path, *args]
                with patch("sys.argv", argv), patch.dict("os.environ", {"BASE_RPC_URL": URL}):
                    output = io.StringIO()
                    with redirect_stdout(output):
                        probes.main()
                    return output.getvalue()
            window = ["--end", "16", "--blocks", "1"]
            with patch("evidence.open_request", side_effect=rpc_reply(methods)):
                observed = run(*window, "--csv-dir", str(folder / "online"))
                head = run("--finalized-only")
            with patch("evidence.open_request", side_effect=AssertionError("touched network")):
                replayed = run(*window, "--offline", "--csv-dir", str(folder / "offline"))
                self.assertEqual(head, run("--finalized-only", "--offline"))
                self.assertEqual(observed, run("--finalized", "--blocks", "1", "--offline",
                                               "--csv-dir", str(folder / "offline")))
            self.assertIn("Base finalized 16", head)
            self.assertIn("2 receipts, 18 block gas used", observed)
            self.assertEqual(observed, replayed)
            name = "transactions-16-16-min5.csv"
            self.assertEqual((folder / "online" / name).read_bytes(),
                             (folder / "offline" / name).read_bytes())
