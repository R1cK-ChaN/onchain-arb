"""Test integer rounding, Forge call selection and publication comparisons offline."""

import json
import unittest
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import results as r


def words(*values):
    return "".join(f"{value:064x}" for value in values)


def error(reason):
    text = reason.encode()
    return "0x08c379a0" + words(32, len(text)) + text.hex().ljust(64, "0")


def call(data, address="", *, output="0x", caller="", success=True, value=0):
    return {"data": data, "address": address, "caller": caller, "output": output, "success": success,
            "value": hex(value)}


def callback(amount, fee):
    return call("0xf04f2707" + words(128, 192, 256, 320, 1, int(r.WETH, 16), 1, amount, 1, fee, 0),
                caller=r.VAULT)


def forge_fixture():
    """Only the fields consumed by the reader. Gas here is an invented reading."""
    state = {"block_number": 26_527_187, "block_hash": "0x" + "12" * 32,
             "timestamp": int(datetime(2026, 11, 30, 9, 26, 47, tzinfo=timezone.utc).timestamp()),
             "uni_usdc": 8_272_851_997_870, "uni_weth": 5_000_342_211_666_266_551_105,
             "sushi_usdc": 108_389_371_450, "sushi_weth": 65_488_480_076_670_939_076,
             "aave_bps": 5, "balancer_rate": 0, "collector": "0x" + "77" * 20}
    principal = 4_411_703_929_376_820_811
    setup = ["fork block: 26527187", f"WETH sold into SushiSwap (wei): {5 * r.WAD}",
             "USDC the whale received (base units): 7667011989", "Aave premium (bps): 5",
             "Vault fee rate (1e18 = 100%): 0", f"route input (WETH wei): {principal}",
             "first leg output (USDC base units): 7270682712", "second leg output (WETH wei): 4732389126040677427"]
    tests = {}
    for names in r.SUITES.values():
        for name in names:
            tests[name] = {"status": "Success", "decoded_logs": list(setup), "traces": []}
    premium = 2_205_851_964_688_411
    for name, label in r.ROUTES.values():
        fee = premium if name == "AaveFlashLoan" else 0
        tests[name]["decoded_logs"].extend([
            f"profit after lender fee, before gas (WETH wei): {320_685_196_663_856_616 - fee}",
            f"additional lender fee (WETH wei): {fee}", "gas used by the isolated run transaction: 123",
        ])
        tests[name]["gas_snapshots"] = {r.COMPARISON: {label: "123"}}
    rate = call("0xd877845c", state["collector"], output=hex(10**14))
    borrower = "0x" + "ab" * 20
    traces = {
        r.PAIR_UNPAID: [call("0x022c0d9f", r.UNI, output=error("UniswapV2: INSUFFICIENT_INPUT_AMOUNT"), success=False)],
        r.AAVE_UNPAID: [call("0x23b872dd" + words(1, 2, principal + premium), r.WETH, success=False)],
        r.VAULT_UNPAID: [call("0x5c38449e", r.VAULT, output=error("BAL#515"), success=False)],
        r.MOCK_PAID: [rate, callback(principal, 441_170_392_937_683)],
        r.MOCK_UNPAID: [rate, callback(1, 1), call("0x5c38449e", r.VAULT, output=error("BAL#602"), success=False)],
        r.SMALL: [call("0xd0e30db0", r.WETH, value=25 * r.WAD // 10),
                  call("0x7c1b0cd8" + words(2, principal, 1), borrower, output=error("no WETH profit"), success=False),
                  call("0x7c1b0cd8" + words(3, principal, 1), borrower),
                  call("0x70a08231" + words(int(borrower, 16)), r.WETH, output=hex(1_884_119_428_790_362))],
    }
    for name, calls in traces.items():
        tests[name]["traces"] = [["Execution", {"arena": [{"trace": entry} for entry in calls]}]]
    forge = {r.PREFIX + suite: {"test_results": {f"test_{name}()": tests[name] for name in names}}
             for suite, names in r.SUITES.items()}
    return state, forge


class ResultsTest(unittest.TestCase):
    def test_published_comparison_includes_every_amount_in_both_tables(self):
        root = Path(__file__).resolve().parent
        translations = {"自有 WETH": "Own WETH", "Uniswap V2 闪电兑换": "Uniswap V2 flash swap"}
        for filename, heading in (("README.md", "Observed "), ("README.zh.md", "区块 ")):
            with self.subTest(filename=filename):
                sections = (root / filename).read_text(encoding="utf-8").split("\n## ")
                observed = next(section for section in sections if section.startswith(heading))
                table = next(p for p in observed.split("\n\n") if p.startswith("|"))
                rows = {}
                for line in table.splitlines()[2:]:
                    label, fee, profit, gas = (cell.strip() for cell in line.strip("|").split("|"))
                    rows[translations.get(label, label)] = (
                        Decimal(fee) * r.WAD, Decimal(profit) * r.WAD, int(gas.replace(",", "")),
                    )
                self.assertEqual(rows, r.PUBLISHED_ROUTES)

    def test_forge_and_abi_reads_rebuild_the_report(self):
        state, forge = forge_fixture()
        report = r.summarize(json.loads(json.dumps(forge)), state)
        self.assertEqual(report["mock_fee_wei"], 441_170_392_937_683)
        self.assertEqual(report["tiny_fee_wei"], 1)
        self.assertEqual(report["small_aave_shortfall_wei"], 321_732_535_898_049)
        self.assertEqual(report["reverts"]["Aave WETH transferFrom"], "empty data")
        self.assertEqual(report["differences"]["Own WETH gas"], {"published": 135_849, "rerun": 123})
        self.assertEqual(len(report["differences"]), 5)  # Four gas rows and the hypothetical cost.

    def test_missing_or_unsuccessful_test_rejected(self):
        _, forge = forge_fixture()
        results = forge[r.PREFIX + r.COMPARISON]["test_results"]
        results["test_OwnCapital()"]["status"] = "Skipped"
        with self.assertRaisesRegex(ValueError, "OwnCapital"):
            r.passed_tests(forge)
        del results["test_OwnCapital()"]
        with self.assertRaisesRegex(ValueError, "FundingComparisonTest"):
            r.passed_tests(forge)

    def test_pinned_inputs_must_agree_with_forge_measurements(self):
        state, forge = forge_fixture()
        state["sushi_usdc"] //= 2
        with self.assertRaisesRegex(ValueError, "pinned reads"):
            r.summarize(forge, state)

    def test_ambiguous_or_malformed_vault_callback_rejected(self):
        trace = callback(1, 1)
        arena = [{"trace": trace}]
        test = {"traces": [["Execution", {"arena": arena}]]}
        self.assertEqual(r.callback_loan(test), (1, 1))
        arena.append({"trace": trace})
        with self.assertRaisesRegex(ValueError, "expected one"):
            r.callback_loan(test)
        arena.pop()
        trace["data"] = "0xf04f2707" + words(1, 192, 256, 320)
        with self.assertRaisesRegex(ValueError, "single-token"):
            r.callback_loan(test)


if __name__ == "__main__":
    unittest.main()
