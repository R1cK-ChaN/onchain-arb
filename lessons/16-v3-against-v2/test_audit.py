"""Check that differences in the saved inputs reach the publication audit."""

import unittest
from dataclasses import asdict

from audit import comparisons
from test_compare import POOL, QUOTES, RESERVES


def sample():
    return dict(block=19_000_000,
                block_hash="0xcf384012b91b081230cdf17a3f7dd370d8e67056058af6b272b3d54aa2714fac",
                timestamp=1705173443, base_fee=20065519804, pool=asdict(POOL),
                quotes=[row.copy() for row in QUOTES], reserve0=RESERVES[0], reserve1=RESERVES[1])


def differences(snapshot, fork=None):
    return {label for label, published, actual, _ in comparisons(snapshot, fork) if published != actual}


class PublicationAudit(unittest.TestCase):
    def test_chain_only_walk_and_report(self):
        snapshot = sample()
        self.assertEqual(differences(snapshot), set())
        snapshot["quotes"][0]["amount_out"] += 1
        self.assertEqual(differences(snapshot), {"100 USDC: QuoterV2 output (raw)"})

    def test_net_and_figure_use_the_fork_gas(self):
        fork = dict(
            test_V3ThenV2=dict(gas=158592, amount_out=9_964_161_830),
            test_V2ThenV3=dict(gas=152216, amount_out=9_961_492_385),
            test_V3Hop=dict(gas=128448, amount_out=3_897_453_410_145_418_127),
            test_V3HopCrossing=dict(gas=206314, amount_out=389_052_783_850_653_038_326),
            test_OneMicroV3ThenV2RevertsAndRestoresUsdc=dict(
                status="Success", balance_before=2, balance_after=2, v3_delta0=1, v3_delta1=0,
                revert_reason="UniswapV2: INSUFFICIENT_OUTPUT_AMOUNT"),
            test_OneMicroV2ThenV3ReturnsZero=dict(status="Success", balance_before=2, balance_after=1,
                                                  v2_weth_out=100, v3_delta0=0),
        )
        self.assertEqual(differences(sample(), fork), set())
        fork["test_V3ThenV2"]["gas"] += 1
        self.assertEqual(differences(sample(), fork), {
            "V3 then V2: gas after refunds", "V3 then V2: gas cost (USDC)",
            "V3 then V2: net gain (USDC)", "round-trip-losses.svg (SHA-256)",
        })


if __name__ == "__main__":
    unittest.main()
