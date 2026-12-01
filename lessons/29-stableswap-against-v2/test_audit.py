import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

import audit
from test_fork_gas import report_state


class AuditTests(unittest.TestCase):
    def test_measured_gas_drives_report_and_figure(self):
        state = report_state(audit.BLOCK)
        # Deliberately different measurements from the printed table.
        route = {"input": 750_841_279, "returned": 750_804_870, "curve_gas": 152_366, "route_gas": 192_825}
        fork = {"block": state["block"], "block_hash": state["block_hash"], "dust_passed": True, "routes": {
            "curve_first": route, "v2_first": {**route, "returned": 746_161_839,
                                               "curve_gas": 104_353, "route_gas": 186_077},
        }}
        fork["dust"] = {
            "first_input": 1, "v2_dai_output": 973_582_239_219, "first_retained": 1,
            "second_input": 2, "second_returned": 1,
        }
        rows = list(audit.fork_rows(state, fork, "header", "calls"))
        differences = [name for _, name, old, new, _ in rows if old != new]
        self.assertEqual(differences, [
            "Curve then V2: Whole transaction, after refunds (gas)",
            "Curve then V2: Gas cost (USDC)",
            "Curve then V2: Net profit (USDC)",
            "Rendered figure SHA-256",
        ])

    def test_difference_is_retained_and_returns_failure(self):
        rows = [
            (audit.BLOCK, "A", "pool", "123", "122", "first.body"),
            (audit.BLOCK, "B", "gas", "456", "456", "forge.json.gz"),
        ]
        output = StringIO()
        with patch.object(audit, "audit", return_value=rows), patch("sys.argv", ["audit", "--offline"]), redirect_stdout(output):
            self.assertEqual(audit.main(), 1)
        self.assertIn("\t123\t122\tfirst.body\tDIFFERS\n", output.getvalue())
        self.assertIn("\t456\t456\tforge.json.gz\tmatch\n", output.getvalue())
