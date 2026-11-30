"""Offline checks from market metadata and books through the printed report."""

import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import yes_no
from test_yes_no import NO, YES, book


def run_report(books, **fee_fields):
    listing = {
        "question": "Sample market",
        "conditionId": "condition",
        "version": "v2",
        "positionIds": ["YES", "NO"],
        "acceptingOrders": True,
        "enableOrderBook": True,
        "feesEnabled": False,
        **fee_fields,
    }
    polls = []
    for i, (yes, no) in enumerate(books, start=1):
        polls.append([
            dict(yes, asset_id="YES", timestamp=str(i), hash=f"YES-{i}"),
            dict(no, asset_id="NO", timestamp=str(i), hash=f"NO-{i}"),
        ])
    with patch.object(yes_no, "fetch_json", side_effect=[[listing], *polls]):
        markets = yes_no.pick_markets(1)
        measurements, skipped = yes_no.observe(markets, len(polls), 0)
    output = io.StringIO()
    with redirect_stdout(output):
        yes_no.report(markets, measurements, skipped, len(polls))
    return output.getvalue()


class ReportTest(unittest.TestCase):
    def test_cost_includes_both_usdc_fees_at_parity(self):
        yes = book(bids=[("0.38", "100")], asks=[("0.40", "100")])
        output = run_report(
            [(yes, NO)], feesEnabled=True, feeSchedule={"rate": "0.05", "exponent": 1}
        )
        # At asks of 0.40 and 0.62, the two fees are 1.20000 and 1.17800 USDC.
        lines = [" ".join(line.split()) for line in output.splitlines()]
        self.assertIn("paid above 100 pUSD median 2.00000 90% 2.00000 max 2.00000 pUSD", lines)
        self.assertIn("taker fees median 2.37800 90% 2.37800 max 2.37800 USDC", lines)
        self.assertIn("loss, before gas median 4.37800 90% 4.37800 max 4.37800 pUSD", lines)
        self.assertIn("smallest loss 4.37800 pUSD", lines)
        self.assertIn("1 USDC = 1 pUSD", output)

    def test_shallow_quote_is_excluded_from_100_pair_costs(self):
        # 80 YES at 0.40, then 20 at 0.41, plus 100 NO at 0.62 costs 102.20.
        # The first quote still contributes to the per-pair ask sum.
        exact_depth = book(bids=[("0.38", "120.5")], asks=[("0.39", "100")])
        output = run_report([(YES, NO), (exact_depth, NO)])
        self.assertIn("priced at both best asks with a known fee: 1 of 2 ask pairs", output)
        self.assertRegex(
            output, r"paid above 100 pUSD\s+median 1\.00000\s+90% 1\.00000\s+max 1\.00000"
        )
        self.assertRegex(output, r"asks sum to 1 plus:.*max 0\.0200")

    def test_all_fee_rates_unknown(self):
        yes = book(bids=[("0.38", "120.5")], asks=[("0.40", "100")])
        for schedule in (None, {"rate": "0.05", "exponent": 2}):
            with self.subTest(schedule=schedule):
                output = run_report([(yes, NO)], feesEnabled=True, feeSchedule=schedule)
                self.assertIn("fee rate unknown or unsupported in 1 of 1 with enough depth", output)
                self.assertIn("priced at both best asks with a known fee: 0 of 1 ask pairs", output)
                self.assertNotIn("smallest loss", output)
                self.assertIn("last measured state", output)

    def test_ask_and_bid_counts_have_independent_denominators(self):
        ask_only = (book([], [("0.40", "80")]), book([("0.60", "80")], [("0.58", "200")]))
        bid_only = (book([("0.42", "80")], []), book([("0.60", "80")], [("0.58", "80")]))
        output = run_report([ask_only, bid_only, (YES, NO)])
        self.assertRegex(output, r"best asks for less than 1 pUSD\s+1 of 2")
        self.assertRegex(output, r"best bids for more than 1 pUSD\s+1 of 2")
        self.assertRegex(output, r"both sums miss 1 by exactly the YES spread\s+1 of 1")
        self.assertIn("priced at both best asks with a known fee: 0 of 2 ask pairs", output)

    def test_only_bids_are_reported_without_ask_statistics(self):
        output = run_report([(book([("0.42", "80")], []), NO)])
        self.assertRegex(output, r"best asks for less than 1 pUSD\s+0 of 0")
        self.assertRegex(output, r"best bids for more than 1 pUSD\s+1 of 1")
        self.assertNotIn("asks sum to 1 plus:", output)
        self.assertIn("last measured state", output)
