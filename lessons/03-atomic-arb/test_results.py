"""Exercise the evidence comparison with small hand-written results."""

import unittest

from results import (
    EVEN, LATE, PAIRS, UNTOUCHED, WETH_TOKEN, WIN,
    decode_reserves, figure_scenarios, forge_logs, last_trade, reserve_calldata,
)


def words(*values):
    return "".join(f"{v:064x}" for v in values)


class ReserveTest(unittest.TestCase):
    def test_both_pools_in_order_and_both_results_required(self):
        calldata = reserve_calldata()
        self.assertEqual(calldata[:10], "0x82ad56cb")
        self.assertEqual([int(calldata[start:start + 64], 16) for start in (266, 586)],
                         [int(pair, 16) for pair in PAIRS])
        values = [32, 2, 64, 256, 1, 64, 96, 7, 11, 3, 1, 64, 96, 9, 13, 2]
        self.assertEqual(decode_reserves("0x" + words(*values)), [(7, 11), (9, 13)])
        values[10] = 0
        with self.assertRaisesRegex(ValueError, "Invalid getReserves"):
            decode_reserves("0x" + words(*values))
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            decode_reserves("0x" + words(*values[:-1]))


class ForgeTest(unittest.TestCase):
    def test_all_four_passes_and_block_are_required(self):
        tests = {name: {"status": "Success", "decoded_logs": ["fork block: 123"]}
                 for name in (UNTOUCHED, WIN, EVEN, LATE)}
        self.assertEqual(forge_logs(123, tests)[EVEN]["fork block"], 123)
        with self.assertRaisesRegex(ValueError, "fork block"):
            forge_logs(124, tests)
        tests[EVEN]["status"] = "Skipped"
        with self.assertRaisesRegex(ValueError, "successful Forge test"):
            forge_logs(123, tests)

    def test_reverted_trade_uses_its_trace_and_surrounding_reads(self):
        def node(address, data, output, success=True):
            return {"parent": 0, "trace": {"address": address, "data": data, "success": success, "output": output}}

        before = [node(WETH_TOKEN, "0x70a08231" + words(0xa11ce), "0x" + words(17))]
        for pair in PAIRS:
            before.append(node(pair, "0x0902f1ac", "0x" + words(3, 7, 123)))
        route = words(*(int(address, 16) for address in (*PAIRS, WETH_TOKEN)))
        trade = node("0xa", "0x0f2e4e0f" + route + words(8), "0x843e30ec" + words(8, 7), False)
        arena = [*before, trade, *before]
        test = {"traces": [["Execution", {"arena": arena}]]}
        self.assertEqual(last_trade(test, 8, 7, True), ("Reverted", 0, False))
        with self.assertRaisesRegex(ValueError, "revert data"):
            last_trade(test, 8, 6)
        arena[-1] = node(PAIRS[1], "0x0902f1ac", "0x" + words(3, 8, 123))
        self.assertTrue(last_trade(test, 8, 7, True)[2])

        trade["trace"].update(success=True, output="0x" + words(2))
        arena[4] = node(WETH_TOKEN, "0x70a08231" + words(0xa11ce), "0x" + words(19))
        self.assertEqual(last_trade(test, 8, 10), ("Filled", 2, False))

    def test_figure_reads_wei_from_observations(self):
        observed = {
            "Untouched loss": "0.021000000000000002", "Untouched outcome": "Reverted",
            "Untouched balance change": "0", "First trader outcome": "Filled",
            "Quoted profit": "0.123000000000000003", "WETH balance gain": "0.123000000000000003",
            "Late trader quoted loss": "0.456000000000000004", "Late trader outcome": "Reverted",
            "Late trader balance change": "0",
        }
        rows = [{"measurement": label, "rerun": amount} for label, amount in observed.items()]
        self.assertEqual(figure_scenarios(rows), (
            ("Inside the fee band", "Reverted", -21_000_000_000_000_002, 0),
            ("First after the sale", "Filled", 123_000_000_000_000_003, 123_000_000_000_000_003),
            ("Second, same trade", "Reverted", -456_000_000_000_000_004, 0),
        ))


if __name__ == "__main__":
    unittest.main()
