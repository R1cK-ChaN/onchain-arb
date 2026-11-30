"""Offline checks for the comparison at Ethereum block 19000000."""

import unittest
from contextlib import redirect_stdout
from dataclasses import asdict, replace
from io import StringIO

from compare import quoter_bitmap_count, report, validate_quotes
from sizing import round_trip
from v3_math import Pool, Q96, quote, sqrt_at_tick


# USDC/WETH 0.05% pool at block 19000000. The six swaps stay in word 77.
# Only the eight initialized ticks they actually cross need liquidity changes.
POOL = Pool(
    sqrt_price_x96=1564525149135458224111612559198848,
    tick=197825,
    liquidity=10995107450860422904,
    tick_spacing=10,
    fee=500,
    bitmap={77: 0xdffffffffffffffe7fff7bfffbf8ffff9fd7bdb7ffff5fbfffeffff7beeffdfb},
    liquidity_net={
        197790: -5823777093292242,
        197800: 9553685877735529,
        197810: 52082031549805609,
        197830: 32156058696464708,
        197840: -9798089151685094,
        197850: -50996171302408833,
        197860: 72738491706053555,
        197870: 76792124006119,
    },
)
RESERVES = (49_422_826_860_781, 19_269_716_861_587_999_119_523)

# QuoterV2.quoteExactInputSingle at the same block. Amounts are in raw units.
QUOTES = [
    dict(zero_for_one=direction, amount_in=amount, amount_out=out,
         sqrt_price_x96=price, crossings=count)
    for direction, amount, out, price, count in (
        (True, 100 * 10**6, 38975226733106716, 1564524868289126213119555178170422, 0),
        (True, 10_000 * 10**6, 3897453410145418127, 1564497065001351229941670558474176, 0),
        (True, 1_000_000 * 10**6, 389052783850653038326, 1561713302716423052047423364969042, 4),
        (False, 10**17, 256316561, 1564525869351688824116344830726408, 0),
        (False, 10 * 10**18, 25630488091, 1564597170758518224584839711954885, 0),
        (False, 500 * 10**18, 1278644261570, 1568120922125224867949272958824683, 5),
    )
]


class QuoterComparison(unittest.TestCase):
    def test_six_pinned_quotes_match(self):
        results = validate_quotes(POOL, QUOTES)
        self.assertEqual([result.crossings for result in results], [0, 0, 3, 0, 0, 5])
        self.assertEqual(results[2].tick, 197789)

    def test_corrupt_quoter_count_is_rejected_for_each_sample(self):
        for index, row in enumerate(QUOTES):
            with self.subTest(index=index):
                rows = QUOTES.copy()
                rows[index] = {**row, "crossings": 99}
                with self.assertRaisesRegex(ValueError, "bitmap count"):
                    validate_quotes(POOL, rows)

    def test_million_usdc_quoter_counts_the_next_bitmap_bit(self):
        # The swap ends at 197789, above the untraversed boundary at 197780.
        word, bit = divmod(197780 // POOL.tick_spacing, 256)
        bitmap = {word: POOL.bitmap[word] & ~(1 << bit)}
        pool = replace(POOL, bitmap=bitmap)
        with self.assertRaisesRegex(ValueError, "bitmap count"):
            validate_quotes(pool, QUOTES)
        rows = QUOTES.copy()
        rows[2] = {**rows[2], "crossings": 3}
        results = validate_quotes(pool, rows)
        self.assertEqual(results[2].crossings, 3)

    def test_bitmap_endpoint_rounding_across_word_zero(self):
        # Set the bits for ticks -10 and 0. Solidity compresses -11 to -1 and -1 to 0.
        bitmap = {-1: 1 << 255, 0: 1}
        for start, end, expected in ((-11, -1, 2), (-1, -11, 2), (0, -10, 1), (-10, -10, 1)):
            with self.subTest(start=start, end=end):
                pool = replace(POOL, tick=start, bitmap=bitmap)
                self.assertEqual(quoter_bitmap_count(pool, end), expected)

    def test_exact_downward_boundary_uses_the_pool_tick_for_the_recount(self):
        pool = Pool(Q96, 0, 1_000_000, 10, 500, {-1: 1 << 255, 0: 0}, {-10: 0})
        result = quote(pool, True, 502)
        self.assertEqual(result.sqrt_price_x96, sqrt_at_tick(-10))
        self.assertEqual(result.tick, -11)
        self.assertEqual(quoter_bitmap_count(pool, result.tick), 1)
        after = replace(pool, tick=result.tick, sqrt_price_x96=result.sqrt_price_x96)
        dust = quote(after, True, 1)
        self.assertEqual((dust.tick, dust.sqrt_price_x96), (result.tick, result.sqrt_price_x96))

    def test_one_unit_mismatch_in_any_output_or_ending_price_is_rejected(self):
        for index, row in enumerate(QUOTES):
            for field in ("sqrt_price_x96", "amount_out"):
                with self.subTest(index=index, field=field):
                    rows = QUOTES.copy()
                    rows[index] = {**row, field: row[field] + 1}
                    with self.assertRaisesRegex(ValueError, "quote mismatch"):
                        validate_quotes(POOL, rows)


class RouteReport(unittest.TestCase):
    def report_text(self, reserves=RESERVES):
        snapshot = dict(
            block=19_000_000, block_hash="0xcf384012b91b081230cdf17a3f7dd370d8e67056058af6b272b3d54aa2714fac",
            timestamp=1705173443, base_fee=20065519804,
            v3_pool="0x88e6a0c2ddd26feeb64f039a2c41296fcb3f5640",
            v2_pair="0xb4e16d0168e52d35cacd2c6185b44281ec28c9dc",
            reserve0=reserves[0], reserve1=reserves[1],
            quotes=QUOTES, pool=asdict(POOL),
        )
        output = StringIO()
        with redirect_stdout(output):
            report(snapshot)
        return output.getvalue()

    def test_input_maximizing_gross_can_lose_after_gas(self):
        output = self.report_text(reserves=(40_000, 10**13))
        self.assertIn("No swap earns 0 USDC and uses no gas.", output)
        v3_first = output.split("V3 then V2:")[1].split("V2 then V3:")[0]
        self.assertIn("input maximizing gross profit 0.006349 USDC, gross 0.001565 USDC", v3_first)
        self.assertIn("estimated net at this input -12.727359 USDC", v3_first)

    def test_sample_net_uses_measured_fork_gas(self):
        output = self.report_text()
        v3_first, v2_first = output.split("V3 then V2:")[1].split("V2 then V3:")
        self.assertIn("158,592 gas costs 8.161762 USDC, net -43.999932 USDC", v3_first)
        self.assertIn("152,216 gas costs 7.833628 USDC, net -46.341243 USDC", v2_first)

    def test_ten_thousand_usdc_matches_both_fork_receipts(self):
        for v3_first, received in ((True, 9_964_161_830), (False, 9_961_492_385)):
            with self.subTest(v3_first=v3_first):
                self.assertEqual(round_trip(POOL, *RESERVES, v3_first, 10_000 * 10**6), received)

    def test_one_micro_usdc_neighbor_in_each_direction(self):
        v3_first, v2_first = self.report_text().split("V3 then V2:")[1].split("V2 then V3:")
        v3_neighbor = next(line for line in v3_first.splitlines() if "neighbor" in line)
        self.assertIn("neighbor 0.000001 USDC: reverts", v3_neighbor)
        self.assertNotIn("gross", v3_neighbor)
        self.assertIn("neighbor 0.000001 USDC: gross -0.000001 USDC", v2_first)


if __name__ == "__main__":
    unittest.main()
