"""Check reporting where a transaction closes multiple gaps or earns another token."""

import unittest

from attribution import V2_TOPIC
from measure import attribute, receipt_plan, summarize
from replay import SYNC_TOPIC, replay_window
from test_replay import SUSHI, UNI, address, log, window


class MeasurementTest(unittest.TestCase):
    def test_closing_surplus_compared_in_its_own_unit(self):
        # A reserve update opens the gap. A later two-pool cycle leaves
        # three countertokens and uses exactly the WETH the other leg paid.
        logs = [
            log(address(1), 11, 0, 5, SYNC_TOPIC, (1200, 1000)),
            log(address(1), 12, 2, 6, SYNC_TOPIC, (1149, 1045)),
            log(address(1), 12, 2, 7, V2_TOPIC, (0, 45, 51, 0)),
            log(address(2), 12, 2, 9, SYNC_TOPIC, (1048, 955)),
            log(address(2), 12, 2, 10, V2_TOPIC, (48, 0, 0, 45)),
        ]
        sample = window(logs, final=(1149, 1045))
        sample["pools"][address(2)]["final"] = (1048, 955)
        episodes = replay_window(sample)
        e, = episodes
        h = logs[-1]["transactionHash"]
        receipts = {h: {
            "transactionHash": h, "blockNumber": "0xc", "transactionIndex": "0x2",
            "from": address(3), "to": address(4), "status": "0x1", "logs": logs[1:],
        }}
        pools, needed = receipt_plan(sample, episodes)
        attribute(episodes, pools, needed, receipts)
        self.assertEqual((e["direction"], e["closing"]["venue"]), (UNI, SUSHI))
        cycle = e["closing"]["cycle"]
        self.assertEqual((cycle["gain_raw"], cycle["token"]), (3, "USDC"))
        # Brute-force the countertoken-first route on these tiny reserves.
        def gain(dx):
            weth = dx * 997 * 1000 // (1000 * 1000 + dx * 997)
            return weth * 997 * 1200 // (1000 * 1000 + weth * 997) - dx
        self.assertEqual(cycle["opening_quote_raw"], max(map(gain, range(1200))))
        self.assertTrue(cycle["same_opening_direction"])

    def test_censored_rows_and_one_closer_counted_once_for_concentration(self):
        op = dict(block=1, log_index=3, tx_hash="0x1", trigger="swap")
        cl = dict(block=1, log_index=8, tx_hash="0x2", sender="s", target="t",
                  pool_count=1, classification="one_pool")
        rows = [
            dict(opening=op, closing=cl, block_ends_outside=0),
            dict(opening=None, closing=cl, block_ends_outside=0),
            dict(opening=op, closing=None, block_ends_outside=1),
        ]
        summary = summarize(rows)
        self.assertEqual(summary["opened"], 2)
        self.assertEqual(summary["closed_in_window"], 2)
        self.assertEqual(summary["both_endpoints_observed"], 1)
        self.assertEqual(summary["same_block_log_distance_counts"], {5: 1})
        self.assertEqual(summary["sender_transaction_counts"], {"s": 1})
        self.assertEqual(summary["opened_and_visible_at_a_block_end"], 1)
