"""Small, offline Forge logs for the published comparison."""

import copy
import json
import tempfile
import unittest
from pathlib import Path

import fork_results as results


def sample():
    token = results.SHORT_INPUT_TOKEN
    other = "0x" + "09" * 20
    block = 26_527_251
    candidates = {"block": block, "tokens": [token, other], "inputs": ["55", "1000"], "predicted": ["15", "18"]}
    logs = [
        f"fork block: {block}",
        f"{token} | 50.00% | direct | loss | 0.000000000000000015 | -0.000000000000000034 | 214.78% | 90.00%",
        f"{other} | unavailable | via probe | buy reverts | 0.000000000000000018 | final reason | a small buy works",
        "candidates: 2", "as predicted: 0, predicted 0.0 WETH",
        "a gain, but not the predicted one: 0, predicted 0.0 WETH",
        "break even: 0, predicted 0.0 WETH", "a loss: 1, predicted 0.000000000000000015 WETH",
        "buy reverts: 1, predicted 0.000000000000000018 WETH", "sell reverts: 0, predicted 0.0 WETH",
        "buy reverts, but a buy 1000 times smaller goes through: 1",
        "WETH actually gained, all candidates: 0.000000000000000000",
        "WETH actually lost, all candidates: 0.000000000000000034",
        "1 WETH in USDC at the Uniswap price: 1655.417268",
    ]
    control = [
        f"fork block: {block}", "USDC control input (wei): 123",
        "USDC control: predicted and actual profit (WETH): 0.000000000000000001",
    ]
    tests = {name: {"status": "Success", "decoded_logs": lines} for name, lines in
             ((results.CANDIDATE_TEST, logs), (results.CONTROL_TEST, control))}
    return candidates, {"test/LongTail.t.sol:LongTailTest": {"test_results": tests}}


class ForkOutputTest(unittest.TestCase):
    def test_saved_output_rebuilds_the_same_rows_and_reports_differences(self):
        candidates, output = sample()
        run = results.parse_forge(output, candidates)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "forge.json"
            path.write_text(json.dumps(output))
            self.assertEqual(run, results.parse_forge(json.loads(path.read_text()), candidates))
        self.assertEqual(run["total_quote_wei"], 33)
        self.assertEqual(run["net_wei"], -34)
        self.assertEqual(run["groups"]["buy reverts"]["change_wei"], None)
        self.assertEqual(run["usdc_per_weth_micro"], 1_655_417_268)
        checks = results.compare_published({"26527251": run}, {})
        self.assertEqual(checks["26527251 matched reserve quotes"], {"published": 29, "observed": 2})
        self.assertEqual(checks[f"26527251 {results.SHORT_INPUT_TOKEN} WETH returned (wei)"],
                         {"published": 21, "observed": 21})
        self.assertEqual(checks["26527251 figure (buy reverts, sell reverts, losses, break even, gains)"]["observed"],
                         [1, 0, 1, 0, 0])

    def test_rejects_wrong_test_block_and_wrong_census_order(self):
        candidates, output = sample()
        with self.assertRaisesRegex(ValueError, "wrong fork block"):
            results.parse_forge(output, {**candidates, "block": 1})
        with self.assertRaisesRegex(ValueError, "candidate and logged row"):
            results.parse_forge(output, {**candidates, "tokens": list(reversed(candidates["tokens"]))})
        tests = output["test/LongTail.t.sol:LongTailTest"]["test_results"]
        tests[results.CONTROL_TEST]["status"] = "Failure"
        with self.assertRaisesRegex(ValueError, "Forge failed"):
            results.parse_forge(output, candidates)

    def test_rejects_changed_row_and_inconsistent_summary(self):
        candidates, output = sample()
        logs = output["test/LongTail.t.sol:LongTailTest"]["test_results"][results.CANDIDATE_TEST]["decoded_logs"]
        with self.assertRaisesRegex(ValueError, "candidate and logged row"):
            results.parse_forge(output, {**candidates, "predicted": ["16", "18"]})
        logs[1] = logs[1].replace("-0.000000000000000034", "-0.000000000000000033")
        with self.assertRaisesRegex(ValueError, "WETH or small-buy totals"):
            results.parse_forge(output, candidates)
        logs[7] = "a loss: 1, predicted 0.000000000000000016 WETH"
        with self.assertRaisesRegex(ValueError, "subtotal disagrees"):
            results.parse_forge(output, candidates)

    def test_revision_deltas_match_tokens_in_any_order(self):
        candidates, output = sample()
        old = results.parse_forge(output, candidates)
        old["block"] = 26_503_367
        new = copy.deepcopy(old)
        new["rows"] = dict(reversed(list(new["rows"].items())))
        changed = new["rows"][results.SHORT_INPUT_TOKEN]
        changed.update(input_wei=56, change_wei=-33)
        new["rows"][candidates["tokens"][1]]["quoted_wei"] += 94
        new.update(net_wei=-33, total_quote_wei=127)
        checks = results.compare_published({"26503367-old": old, "26503367-new": new}, {"26503367-old": 123})
        self.assertEqual(checks["26503367 changed inputs"]["observed"], 1)
        self.assertEqual(checks["26503367 changes in quotes (wei)"]["observed"], [94])
        self.assertEqual(checks["26503367 changed quotes with both buys reverted"]["observed"], 1)
        self.assertEqual(checks["26503367 reductions in losing trades (wei)"]["observed"], [1])


if __name__ == "__main__":
    unittest.main()
