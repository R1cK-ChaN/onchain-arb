"""Offline checks for the pinned sample, measured receipts and report completeness."""

import json
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from unittest.mock import Mock

from prepare import prepare
from report import direction_rows, parse, percent, receipt_class, render


def record(name, *fields):
    def word(value):
        if isinstance(value, str):
            return value.encode().hex().ljust(64, "0")
        return f"{value:064x}"

    return f"  {name}: 0x{''.join(map(word, fields))}\n"


def fork_log():
    lines = [
        "[PASS] test_CensusSample() (gas: 1)",
        record("sample", 100, 1000, 7, 1),
        record("token", 10, 1, 1, 100, 5, 10, 2, 1),
        record("idle", 0, 0, 1, 10, 0, 0, 1, 11),
        record("payout", 99, 0, 0, "zero-credit", 99, "zero-credit", 99, 0, 0),
        record("payout", 9, 0, 0, "pair-transfer", 0, "", 0, 0, 0),
    ]
    for size in (1, 2, 4):
        lines.append(record("trip", size, 0, "sell", 20, "ok", 1, 2))
        lines.append(record("trip", size, 1, "buy", 20, "zero-credit", 0, 0))
    return lines + ["[PASS] test_USDCControl() (gas: 1)", record("control", 100, 10, 11)]


class ReportTest(unittest.TestCase):
    def test_untried_and_unreadable_payouts_in_all_summaries(self):
        lines = fork_log()
        lines[4] = record("payout", 0, 0, 0, "empty-domain", 0, "", 0, 0, 0)
        lines[5] = record("payout", 9, 0, 0, "unreadable", 0, "", 0, 0, 0)
        result = render(*parse(lines))
        self.assertIn("neither for 0. For 1, at least one pool was untried or unreadable.", result)
        self.assertIn("0 had no observed credit at the tested sizes. "
                      "1 had no positive size to try and 1 had an unreadable one-unit result.", result)
        self.assertIn("| C → buyer | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 |", result)
        self.assertIn("| D → buyer | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |", result)
        self.assertIn("| untried (empty-domain) | unknown (unreadable at one unit) |", result)

        lines[4] = record("payout", 99, 1, 1, "unreadable", 0, "ok", 1, 0, 1)
        lines[6:6] = [
            record("outgoing", 0, "ok", 1, 0, 1, "ok", 1, 1),
            record("outgoing", 1, "ok", 1, 0, 1, "ok", 1, 1),
            record("outgoing", 2, "ok", 1, 0, 1, "", 0, 0),
            record("watch", 1, 1, 10, 1, 10, "ok", 1, 10),
        ]
        result = render(*parse(lines))
        self.assertIn("only from C for 0, only from D for 0, and from neither for 0. For 1,", result)
        self.assertIn("| 1 (unreadable) | unknown (unreadable at one unit) |", result)
        self.assertIn("| C → buyer | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |", result)

    def test_watch_uses_other_pool_readings_across_peer_attempt(self):
        for status, known, balance, expected in (
            ("zero-credit", 1, 120, "+10 / +20"),
            ("token-refused", 1, 100, "+10 / 0"),
            ("ok", 0, 0, "+10 / —"),
        ):
            with self.subTest(status=status):
                lines = fork_log()
                lines[4] = record("payout", 99, 1, 1, "pair-transfer", 0, "ok", 1, 0, 1)
                lines[6:6] = [
                    record("outgoing", 0, "ok", 1, 0, 1, "ok", 1, 1),
                    record("outgoing", 1, "ok", 1, 0, 1, "ok", 1, 1),
                    record("outgoing", 2, status, 1, 0, int(status == "ok"), "", 0, 0),
                    record("watch", 1, 1, 90, 1, 100, status, known, balance),
                ]
                cases = parse(lines)[2]
                self.assertEqual(next(direction_rows(cases))[-1], expected)

    def test_unknown_inventory_zero_receipt_and_unfunded_wallet_stay_distinct(self):
        header, control, cases = parse(fork_log())
        case = cases[0]
        self.assertEqual(case.idle, [None, 10, None, 11])
        self.assertEqual(case.payouts[0].leg.received(), "0%")
        self.assertEqual(receipt_class(case.payouts[1].leg, "failed"), "failed")
        self.assertIsNone(case.best(1))
        self.assertIn("| Buyer → peer | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 |", render(header, control, cases))

    def test_realized_weth_and_conditional_bound_are_separate(self):
        case = parse(fork_log())[2][0]
        self.assertEqual((case.best(0).net, case.best(0).size), (1, 1))
        self.assertEqual(case.fixed_share_bound(0), Fraction(994009, 400000))
        self.assertIsNone(case.fixed_share_bound(1))

    def test_requires_control_at_same_block(self):
        lines = fork_log()
        lines[-1] = record("control", 101, 10, 11)
        with self.assertRaises(ValueError):
            parse(lines)
        with self.assertRaises(ValueError):
            parse(fork_log()[:-2])

    def test_losing_an_input_on_both_routes_is_detected(self):
        lines = fork_log()
        del lines[8:10]
        with self.assertRaisesRegex(ValueError, "incomplete size sweep"):
            parse(lines)

    def test_small_and_extra_credits_do_not_round_to_zero_or_full(self):
        self.assertEqual(percent(1, 10**20), "<0.01%")
        self.assertEqual(percent(10**20 + 1, 10**20), ">100%")
        self.assertEqual(percent(1, 3), "33.33%")
        self.assertEqual(percent(-1, 2), "-50%")
        self.assertEqual(percent(-1, 3), "-33.33%")

    def test_negative_receipt_inequalities(self):
        self.assertEqual(percent(-1, 20_000), "-0.01% < change < 0%")
        self.assertEqual(percent(-2, 20_000), "-0.01%")
        self.assertEqual(percent(-20_001, 20_000), "<-100%")


class PrepareTest(unittest.TestCase):
    def setUp(self):
        self.sample = {"block": 17, "tokens": ["0x" + "ab" * 20], "inputs": ["1"], "predicted": ["5"]}
        self.rpc = Mock()
        self.rpc.header.side_effect = lambda height: {"hash": f"0x{height:064x}"}
        self.rpc.eth_calls.return_value = ["0x" + "00" * 12 + "cd" * 20, "0x" + "00" * 12 + "ef" * 20]
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "sample.json"

    def test_each_run_checks_the_raw_factory_batch_at_the_pinned_hash(self):
        prepare(self.sample, self.path, self.rpc)
        queries, block = self.rpc.eth_calls.call_args.args
        self.assertEqual((len(queries), block), (2, f"0x{17:064x}"))
        self.assertEqual(json.loads(self.path.read_text())["sushi"], ["0x" + "cd" * 20])
        prepare(self.sample, self.path, self.rpc)
        self.assertEqual(self.rpc.eth_calls.call_count, 2)
        prepare(dict(self.sample, block=18), self.path, self.rpc)
        self.assertEqual(self.rpc.eth_calls.call_args.args[1], f"0x{18:064x}")

    def test_failed_refresh_keeps_previous_complete_sample(self):
        prepare(self.sample, self.path, self.rpc)
        before = self.path.read_bytes()
        self.rpc.eth_calls.return_value = [None, None]
        with self.assertRaises(ValueError):
            prepare(dict(self.sample, inputs=["2"]), self.path, self.rpc)
        self.assertEqual(self.path.read_bytes(), before)

    def test_nonzero_pool_address_padding_is_rejected(self):
        bad = "0x" + "ff" * 12 + "11" * 20
        good = "0x" + "00" * 12 + "ef" * 20
        for venue, results in (("sushi", [bad, good]), ("uni", [good, bad])):
            with self.subTest(venue=venue):
                self.rpc.eth_calls.return_value = results
                output = self.path.with_name(f"{venue}.json")
                with self.assertRaises(ValueError):
                    prepare(self.sample, output, self.rpc)
                self.assertFalse(output.exists())

    def test_candidate_arrays_are_checked_before_fetch(self):
        with self.assertRaises(ValueError):
            prepare(dict(self.sample, inputs=[]), self.path, self.rpc)
        self.rpc.eth_calls.assert_not_called()


if __name__ == "__main__":
    unittest.main()
