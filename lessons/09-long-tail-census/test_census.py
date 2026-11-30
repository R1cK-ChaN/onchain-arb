"""Offline checks for census.py. Run: python3 -m unittest discover -s lessons/09-long-tail-census"""

import unittest

from census import (
    AGE_BUCKETS,
    FEE_BAND_BPS,
    WETH,
    age_bucket,
    amount_out,
    candidates,
    decode_address,
    decode_aggregate3,
    decode_reserves,
    decode_symbol,
    encode_aggregate3,
    measure_pair,
    oriented,
    quote_round_trip,
)

ETH = 10**18
TOKEN = "0x00000000000000000000000000000000000000aa"


def word(value):
    return f"{value:064x}"


class DecodeTest(unittest.TestCase):
    def test_address_is_the_low_20_bytes(self):
        self.assertEqual(decode_address("0x" + "0" * 24 + "ab" * 20), "0x" + "ab" * 20)

    def test_reserves_come_with_the_time_of_the_last_write(self):
        result = "0x" + word(5 * ETH) + word(7_000) + word(1_795_000_000)
        self.assertEqual(decode_reserves(result), (5 * ETH, 7_000, 1_795_000_000))

    def test_a_failed_call_decodes_to_nothing(self):
        self.assertIsNone(decode_reserves(None))
        self.assertIsNone(decode_reserves("0x"))

    def test_symbol_as_a_string(self):
        result = "0x" + word(32) + word(4) + b"USDC".hex().ljust(64, "0")
        self.assertEqual(decode_symbol(result), "USDC")

    def test_symbol_as_bytes32(self):
        self.assertEqual(decode_symbol("0x" + b"MKR".hex().ljust(64, "0")), "MKR")

    def test_symbol_that_is_not_text_is_shown_as_a_question_mark(self):
        self.assertEqual(decode_symbol(None), "?")
        self.assertEqual(decode_symbol("0x" + word(32) + word(2) + "0a1b".ljust(64, "0")), "??")


class Multicall3Test(unittest.TestCase):
    """Reference encodings produced with Foundry's `cast`."""

    def test_calldata_matches_cast(self):
        calls = [
            ("0xc0aee478e3658e2610c5f7a4a2e1777ce9e4f2ac", "0x574f2ba3"),
            ("0x397ff1542f962076d0bfe58ea045ffa2d347aca0", "0x0902f1ac"),
        ]
        expected = "0x82ad56cb" + "".join(
            [
                word(0x20),
                word(2),
                word(0x40),
                word(0xE0),
                word(0xC0AEE478E3658E2610C5F7A4A2E1777CE9E4F2AC),
                word(1),
                word(0x60),
                word(4),
                "574f2ba3".ljust(64, "0"),
                word(0x397FF1542F962076D0BFE58EA045FFA2D347ACA0),
                word(1),
                word(0x60),
                word(4),
                "0902f1ac".ljust(64, "0"),
            ]
        )
        self.assertEqual(encode_aggregate3(calls), expected)

    def test_results_decode_and_a_failed_call_is_nothing(self):
        result = "0x" + "".join(
            [
                word(0x20),
                word(2),
                word(0x40),
                word(0xC0),
                word(1),
                word(0x40),
                word(0x20),
                word(0x12EB),
                word(0),
                word(0x40),
                word(0),
            ]
        )
        self.assertEqual(decode_aggregate3(result), ["0x" + word(0x12EB), None])


class OrientedTest(unittest.TestCase):
    def test_weth_reserve_comes_first_whichever_slot_it_is_in(self):
        self.assertEqual(oriented((5, 7), WETH, TOKEN), (5, 7))
        self.assertEqual(oriented((5, 7), TOKEN, WETH), (7, 5))


class RoundTripTest(unittest.TestCase):
    def test_integer_round_trip_gains_at_two_wei(self):
        buy = (5, 15)
        sell = (15, 15)
        self.assertEqual(amount_out(amount_out(1, *buy), sell[1], sell[0]), 1)
        self.assertEqual(amount_out(amount_out(2, *buy), sell[1], sell[0]), 3)
        self.assertEqual(quote_round_trip(buy, sell), (2, 1))

    def test_first_token_boundary_far_from_the_smooth_input(self):
        buy = (997, 2)
        sell = (4_000, 1)
        # The smooth candidate is 609 wei. Even 999 wei buys zero tokens.
        self.assertEqual(amount_out(999, *buy), 0)
        self.assertEqual(amount_out(1_000, *buy), 1)
        self.assertEqual(quote_round_trip(buy, sell), (1_000, 996))

    def test_no_trade_inside_the_fee_band(self):
        buy = (100 * ETH, 100_000 * ETH)
        sell = (100 * ETH, 99_500 * ETH)  # token 50 bps dearer here
        self.assertEqual(quote_round_trip(buy, sell), (0, 0))

    def test_quote_beats_inputs_one_percent_away_in_a_deep_pair(self):
        buy = (100 * ETH, 100_000 * ETH)
        sell = (100 * ETH, 90_000 * ETH)  # token about 11% dearer here
        dx, profit = quote_round_trip(buy, sell)
        self.assertGreater(profit, 0)
        for other in (dx * 99 // 100, dx * 101 // 100):
            tokens = amount_out(other, buy[0], buy[1])
            self.assertLess(amount_out(tokens, sell[1], sell[0]) - other, profit)


class MeasurePairTest(unittest.TestCase):
    def test_one_wei_crosses_the_fee_band_in_either_pool_order(self):
        scale = 10**24
        cheap = (997**2 * scale, 1, 0)
        at_band = (1000**2 * scale, 1, 0)
        for offset in (1, 0, -1):
            dear = (at_band[0] + offset, 1, 0)
            for sushi, uni in ((cheap, dear), (dear, cheap)):
                with self.subTest(offset=offset, sushi=sushi):
                    gap = measure_pair(sushi, uni, 0, 0)["gap_bps"]
                    self.assertEqual(gap > FEE_BAND_BPS, offset > 0)
                    self.assertEqual(gap == FEE_BAND_BPS, offset == 0)

    def test_round_trip_buys_where_the_token_is_cheap(self):
        sushi = (100 * ETH, 100_000 * ETH, 1_000)
        uni = (100 * ETH, 90_000 * ETH, 4_000)
        row = measure_pair(sushi, uni, now=10_000, gas_cost=10**15)
        self.assertEqual(row["buy_on"], "SushiSwap")
        self.assertGreater(row["profit"], 0)
        self.assertEqual(row["net"], row["profit"] - 10**15)
        self.assertAlmostEqual(row["gap_bps"], 1111.1, places=1)

    def test_age_uses_the_most_recent_reserve_write(self):
        sushi = (100 * ETH, 100_000 * ETH, 1_000)
        uni = (100 * ETH, 90_000 * ETH, 4_000)
        before = measure_pair(sushi, uni, now=10_000, gas_cost=0)
        after_sync = measure_pair((*sushi[:2], 9_000), uni, now=10_000, gas_cost=0)
        self.assertEqual((before["age"], after_sync["age"]), (6_000, 1_000))
        self.assertEqual(before["gap_bps"], after_sync["gap_bps"])

    def test_a_tiny_pool_can_be_far_apart_and_still_lose_to_gas(self):
        sushi = (10**15, 10**18, 1_000)  # 0.001 WETH
        uni = (100 * ETH, 50_000 * ETH, 4_000)
        row = measure_pair(sushi, uni, now=10_000, gas_cost=10**15)
        self.assertGreater(row["profit"], 0)
        self.assertLess(row["net"], 0)

    def test_an_empty_pool_is_not_measured(self):
        self.assertIsNone(measure_pair((0, 0, 0), (ETH, ETH, 1), now=10, gas_cost=0))


class CandidatesTest(unittest.TestCase):
    def test_only_gains_after_gas_are_kept_largest_first(self):
        rows = [
            {"token": "0xa", "input": 5, "profit": 30, "net": 20},
            {"token": "0xb", "input": 7, "profit": 9, "net": -1},
            {"token": "0xc", "input": 10**30, "profit": 10**31, "net": 10**31 - 10},
        ]
        self.assertEqual(
            candidates(rows, 123),
            {
                "block": 123,
                "tokens": ["0xc", "0xa"],
                "inputs": [str(10**30), "5"],
                "predicted": [str(10**31), "30"],
            },
        )


class AgeBucketTest(unittest.TestCase):
    def test_age_buckets_have_disjoint_endpoints(self):
        labels = [label for _, label in AGE_BUCKETS]
        self.assertEqual(age_bucket(0), labels[0])
        for index, end in enumerate((1, 60, 3_600, 86_400, 30 * 86_400)):
            with self.subTest(end=end):
                self.assertEqual(age_bucket(end - 1), labels[index])
                self.assertEqual(age_bucket(end), labels[index + 1])


if __name__ == "__main__":
    unittest.main()
