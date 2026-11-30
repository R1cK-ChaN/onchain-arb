import json
import tempfile
import unittest
from contextlib import redirect_stdout
from functools import partial
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import compare
from curve_math import CurvePool
from snapshot import BLOCK_HASHES, quote_inputs, snapshot


def report_state(block):
    # The two V2 reserve pairs below were identical at both blocks.
    timestamp, base_fee, curve_usdc, curve_usdt = {
        16_805_000: (1_678_539_599, 51_751_408_096, 333_638_659_030_681, 10_060_090_560_452),
        16_805_001: (1_678_539_611, 52_453_696_266, 333_691_002_889_518, 10_012_316_507_006),
    }[block]
    balances = (40_968_865_766_218_220_702_144_827, curve_usdc, curve_usdt)
    pool = CurvePool(balances, 2_000, 1_000_000)
    return dict(
        block=block, block_hash=BLOCK_HASHES[block], timestamp=timestamp, base_fee=base_fee,
        balances=balances, amplification=2_000, fee=1_000_000,
        dai_usdc=(16_181_738_798_196_077_656_892_895, 16_570_961_272_602),
        usdc_weth=(35_573_091_366_386, 22_759_743_435_384_998_153_670),
        quotes=[(i, j, dx, pool.get_dy(i, j, dx)) for i, j, dx in quote_inputs()],
    )


class ForkGasTests(unittest.TestCase):
    def test_report_rejects_previous_hash_with_fork_block_number(self):
        state = report_state(16_805_000)
        state["block"] = 16_805_001
        with self.assertRaisesRegex(ValueError, "block"), redirect_stdout(StringIO()):
            compare.report(state)

    def test_previous_block_cli_reports_gross_and_gas_bound(self):
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            (data / "16805000.json").write_text(json.dumps(report_state(16_805_000)))
            output = StringIO()
            with (
                patch("sys.argv", ["compare.py", "--block", "16805000", "--offline"]),
                patch.object(compare, "snapshot", partial(snapshot, data=data)),
                patch("snapshot.rpc", side_effect=AssertionError("offline replay made an RPC call")),
                redirect_stdout(output),
            ):
                compare.main()
        report = output.getvalue()
        self.assertIn("Curve -> V2: one best input 750.841279 USDC, gross 0.034278 USDC", report)
        self.assertIn("V2 -> Curve: one best input 0.000000 USDC, gross 0.000000 USDC", report)
        self.assertIn("gas lower bound costs 1.358894 USDC", report)
        self.assertNotIn("Fork at ", report)

    def test_report_uses_gas_after_each_routes_refund(self):
        output = StringIO()
        with redirect_stdout(output):
            compare.report(report_state(16_805_001))

        _, routes = output.getvalue().split("Curve -> V2:")
        curve_first, v2_first = routes.split("V2 -> Curve:")
        for section, gross_gas, returned, cost, net in (
            (curve_first, 235_424, "750.804870", "15.808528", "-15.844937"),
            (v2_first, 228_677, "746.161839", "15.255381", "-19.934821"),
        ):
            # The fork applied the same 42,600 gas refund in both directions.
            self.assertIn(
                f"Fork at 750.841279 USDC: returned {returned}, "
                f"gas {gross_gas - 42_600} = {cost} USDC, net {net} USDC",
                section,
            )
