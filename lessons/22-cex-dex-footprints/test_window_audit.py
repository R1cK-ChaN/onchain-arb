"""Receipt coverage when the address-filtered range scan reports no swap."""

import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock

import footprints as fp
from test_footprints import HEADER, receipt, swap_log


class EntireWindowTest(unittest.TestCase):
    def test_omitted_swap_in_a_scan_negative_block_stops_the_report(self):
        row = swap_log()
        earlier = dict(HEADER, number="0x6", hash="0x" + "66" * 32)
        window = Mock()
        window.block_receipts.side_effect = [{}, {row["transactionHash"]: receipt(row)}]
        with self.assertRaisesRegex(ValueError, "disagree at block 7"):
            fp.verified_receipts(window, {6: earlier, 7: HEADER}, [])
        self.assertEqual([call.args[0] for call in window.block_receipts.call_args_list],
                         [earlier, HEADER])

    def test_even_an_empty_scan_requires_every_blocks_receipts(self):
        window = Mock()
        window.block_receipts.return_value = {"tx": {"logs": []}}
        with redirect_stdout(io.StringIO()):
            self.assertEqual(fp.verified_receipts(window, {7: HEADER}, []), {})
        window.block_receipts.assert_called_once_with(HEADER)


if __name__ == "__main__":
    unittest.main()
