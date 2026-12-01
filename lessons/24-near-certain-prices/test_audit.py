import csv
import io
import unittest

import audit
import near_certain as model


def cells(tsv):
    return {row["measurement"]: row for row in csv.DictReader(io.StringIO(tsv), delimiter="\t")}


def position(market_id, held):
    return model.Position(market_id, "Home win?", "Home", 100, 100 + held, 50, 990000,
                          1000000, 99000000, "no dispute flag")


class AuditTest(unittest.TestCase):
    def test_compares_displayed_values_without_changing_precision_or_units(self):
        self.assertTrue(audit.equal("−16,117.206%", "-16117.206%"))
        self.assertTrue(audit.equal("0%", "0.000%"))
        self.assertFalse(audit.equal("0.334%", "0.335%"))
        self.assertFalse(audit.equal("0.334%", "0.334"))
        self.assertEqual(audit.cash(-98514770), "-98.51477")

    def test_main_report_and_figure_follow_the_input_positions(self):
        study = model.Study(1, 1, "")
        win = position("7", 3600)
        for threshold in model.THRESHOLDS:
            study.rows[threshold].append(win)
        report, svg = audit.build_comparison(study, [], [100], "16-22")
        rows = cells(report)
        self.assertEqual(rows["responses read"]["status"], "separate recording")
        self.assertEqual(rows["0.95 positions"]["measured"], "1")
        self.assertEqual(rows["0.95 positions"]["status"], "differs")
        self.assertEqual(rows["0.99 entry fees pUSD"]["measured"], "0.00000")
        self.assertEqual(rows["0.99 net gain pUSD"]["measured"], "1.00000")
        self.assertEqual(rows["0.99 #7030542 entry"]["measured"], "missing")
        self.assertEqual(svg.count(b"0 of 1 paid zero"), 3)
        self.assertEqual(svg.count(b"1.010%"), 6)
        self.assertEqual(rows["figure SHA-256"]["status"], "differs")

    def test_rounding_comparison_checks_every_displayed_duration(self):
        study = model.Study(1, 1, "")
        study.rows[990000].append(position("7290731", 7299))
        report, svg = audit.build_comparison(study, [], [100], "17-23", original=True)
        rows = cells(report)
        self.assertIsNone(svg)
        self.assertEqual(rows["first read UTC"]["status"], "differs")
        self.assertEqual(rows["#7290731 exact hours"]["status"], "match")
        self.assertEqual(rows["#7290731 displayed hours"]["measured"], "2.028")
        changes = rows["only changed holding-time display"]["measured"].split(",")
        self.assertIn("7290731", changes)
        self.assertIn("990000/all/mean_hold", changes)
        self.assertIn("990000/no dispute flag/median_hold", changes)


if __name__ == "__main__":
    unittest.main()
