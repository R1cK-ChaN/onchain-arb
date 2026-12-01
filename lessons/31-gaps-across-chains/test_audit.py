import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import audit
from figures import LESSON, TARGETS


def sample_rows():
    rows = []
    for target in TARGETS:
        chains = {}
        for chain in ("ethereum", "base", "arbitrum"):
            root = 2**95
            chains[chain] = dict(
                block=100, timestamp_ms=target * 1000, liquidity=1,
                weth_balance=10**18 - 1, usdc_balance=10**6 + 1,
                sqrt_price_x96=root, buy_sqrt_price_x96=root, sell_sqrt_price_x96=root,
                weth_is_token0=True, fee=500, buy_usdc=120, sell_usdc=110, gas_wei=1,
            )
        rows.append({"target": target, "chains": chains})
    return rows


class AuditTest(unittest.TestCase):
    def test_table_cells_come_from_each_publication(self):
        for name in ("README.md", "README.zh.md"):
            text = (LESSON / name).read_text(encoding="utf-8")
            expected = audit.published_tables(text)
            self.assertEqual(len(expected), 279)
            self.assertEqual(expected["10:50 Ethereum / Arbitrum", "after fees (bp)"], "-4.354250")
            changed = audit.published_tables(text.replace("−4.354250", "−4.354251"))
            self.assertEqual(changed["10:50 Ethereum / Arbitrum", "after fees (bp)"], "-4.354251")

    def test_direction_probes_liquidity_gas_rounding_and_lags(self):
        rows = sample_rows()
        rows[0]["chains"]["base"].update(liquidity=0, buy_sqrt_price_x96=2**96,
                                         timestamp_ms=rows[0]["target"] * 1000 - 200)
        actual = audit.measurements(rows)
        self.assertEqual(actual["window", "positive starting liquidity"], "218")
        self.assertEqual(actual["window", "both probes equal stored price"], "218")
        self.assertEqual(actual["window", "largest timestamp spread (ms)"], "200")
        self.assertEqual(actual["Base", "maximum lag (s)"], "0.2 s")
        self.assertEqual(actual["Base", "first whole WETH"], "0")
        self.assertEqual(actual["Base", "first whole USDC"], "1")
        self.assertEqual(actual["Ethereum / Arbitrum", "best after gas (USDC)"], "-0.000012")
        self.assertEqual(actual["10:50 Ethereum / Arbitrum", "after fees (bp)"], "-9.997500")

    def test_reject_shifted_window(self):
        rows = sample_rows()
        rows[0]["target"] += 1
        with self.assertRaisesRegex(ValueError, "published"):
            audit.measurements(rows)

    def test_mismatch_report_identifies_source_point_and_both_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "synthetic.json"
            path.write_text(json.dumps(sample_rows()), encoding="utf-8")
            output = io.StringIO()
            with redirect_stdout(output), patch("sys.argv", ["audit.py", str(path)]):
                self.assertEqual(audit.main(), 1)
        lines = output.getvalue().splitlines()
        self.assertEqual(len(lines), 1 + 2 * 279 + len(audit.WINDOW) + len(audit.TRADE) + 2)
        for name in ("README.md", "README.zh.md"):
            self.assertIn("\t".join([name, "10:50 Ethereum / Arbitrum", "after fees (bp)",
                                     "-4.354250", "-9.997500", "DIFFERS"]), lines)


if __name__ == "__main__":
    unittest.main()
