"""Hand-made parent state, pool logs, and reference V3 swap steps."""

import unittest
from dataclasses import replace
from math import isqrt

from events import Event
from replay import TickWindow, compare_episode, compare_swap
from scan import summarize
from v3_math import MAX_TICK, Q96, Pool, quote, sqrt_at_tick, swap_step


def encode(words):
    return "0x" + "".join(f"{v % (1 << 256):064x}" for v in words)


def summarize_position(mint, rows):
    position = dict(block=mint.block, pool=mint.pool, mint={"owner": mint.owner},
                    mint_tx_sender="lp", burn_tx_sender="lp", marked={"remainder_wei": None},
                    lp_tx_same_pool_swap_logs=[], costs={"shared_hashes": []},
                    swaps=[dict(event={"index": i}, outside_lp_senders=True, comparison=row)
                           for i, row in rows.items()])
    return summarize([position])


class StateRpc:
    def __init__(self, ticks=None):
        self.ticks = {} if ticks is None else ticks
        self.blocks = []
        self.words = []
        self.bitmap_batches = []

    def multicall(self, block, calls):
        self.blocks.append(block)
        rows = []
        previous = len(self.words)
        for _, data in calls:
            selector, argument = data[:10], data[10:]
            arg = int(argument or "0", 16)
            if arg >= 1 << 255:
                arg -= 1 << 256
            if selector == "0x5339c296":
                self.words.append(arg)
                flags = sum(1 << ((t // 10) % 256) for t in self.ticks if t // 10 // 256 == arg)
                row = [flags]
            elif selector == "0xf30dba93":
                row = [*self.ticks[arg], 0, 0, 0, 0, 0, 1]
            else:
                row = {"0x3850c7bd": [Q96, 0, 0, 0, 0, 0, 1],
                       "0x1a686502": [900_000], "0xd0c93a7c": [10], "0xddca3f43": [500]}[selector]
            rows.append(encode(row))
        if len(self.words) > previous:
            self.bitmap_batches.append(self.words[previous:])
        return rows


class StepTest(unittest.TestCase):
    # Independent expected results from v3-core v1.0.0 test/SwapMath.spec.ts.
    def test_exact_output_interior_and_cap(self):
        self.assertEqual(swap_step(Q96, 10 * Q96, 2 * 10**18, -10**18, 600),
                         (2 * Q96, 2 * 10**18 + 1200720432259356, 10**18))
        target = isqrt(101 * Q96**2 // 100)
        self.assertEqual(swap_step(Q96, target, 2 * 10**18, -10**18, 600),
                         (target, 9975124224178055 + 5988667735148, 9925619580021728))

    def test_exact_output_rounding_caps_one_unit(self):
        self.assertEqual(swap_step(417332158212080721273783715441582, 1452870262520218020823638996,
                                   159344665391607089467575320103, -1, 1),
                         (417332158212080721273783715441581, 2, 1))


class ReplayTest(unittest.TestCase):
    def setUp(self):
        # Before minting, tick 10 carries 110k net from an existing position.
        self.rpc = StateRpc({10: (110_000, 110_000)})
        self.mint = Event("Mint", "pool", 50, 8, "mint-tx", owner="lp", lower=-10,
                          upper=10, liquidity=100_000)
        # Result of the one-crossing integer vector from lesson 16.
        self.swap = Event("Swap", "pool", 50, 12, "swap-tx", amount0=-595, amount1=600,
                          sqrt_price=79275393560480422271114004158, tick=11, liquidity=1_010_000)

    def test_swap_crosses_out_of_position(self):
        result = compare_swap(self.rpc, [self.swap, self.mint], self.mint, self.swap)
        self.assertEqual(set(self.rpc.blocks), {49})
        self.assertEqual(self.rpc.words, [0])
        self.assertEqual(result["start_share"], [100_000, 1_000_000])
        self.assertEqual([s["share"] for s in result["steps"]], [[100_000, 1_000_000], [0, 1_010_000]])
        with_input, with_output = result["comparisons"]
        self.assertTrue(with_input["verified"])
        self.assertTrue(with_input["no_jit_full_fill"])
        self.assertEqual(with_input["no_jit_input"], 600)
        self.assertGreater(with_input["no_jit_sqrt_price"], self.swap.sqrt_price)
        self.assertIn("reason", with_output)
        self.assertNotIn("no_jit_input", with_output)

    def test_price_limit_keeps_partial_fills(self):
        swap = replace(self.swap, amount0=-499, amount1=502, sqrt_price=sqrt_at_tick(10), tick=10)
        result = compare_swap(self.rpc, [self.mint, swap], self.mint, swap,
                              amount_specified=600, price_limit=swap.sqrt_price)
        case, = result["comparisons"]
        self.assertTrue(case["verified"])
        self.assertFalse(case["no_jit_full_fill"])
        self.assertEqual((case["no_jit_input"], case["no_jit_output"]), (452, 449))
        self.assertIsNone(case["extra_output"])
        self.assertIsNone(case["input_saved"])

    def test_changed_fill_restarts_next_swap_from_observed_price(self):
        rpc = StateRpc()
        mint = replace(self.mint, lower=-1000, upper=1000, liquidity=9_000_000)
        first = replace(self.swap, amount0=-598, amount1=600, liquidity=9_900_000,
                        sqrt_price=79232956218238685506495317288, tick=1)
        second = replace(first, index=20, tx="second", amount0=8_000, amount1=-7_988,
                         sqrt_price=79169017660262791774557624257, tick=-15)
        events = [mint, first, second]
        limit = sqrt_at_tick(-500)
        args = {first.index: (False, 600, sqrt_at_tick(5)), second.index: (True, 8_000, limit)}
        rows = compare_episode(rpc, events, mint, [first, second], args)
        opening = rows[first.index]
        case, = opening["comparisons"]
        self.assertIsNone(opening["path_reason"])
        self.assertEqual((opening["observed_input"], case["no_jit_input"]), (600, 227))

        fallback = rows[second.index]
        self.assertEqual(fallback["baseline"], "observed pre-swap price")
        self.assertEqual(fallback["path_reason"], "alternate filled amount changed at log 12")
        self.assertEqual((fallback["no_jit_start_tick"], fallback["comparisons"][0]["no_jit_output"]),
                         (1, 7_924))
        self.assertEqual(fallback["comparisons"][0]["extra_output"], 64)
        # The same fixed call from the first alternate ending state has a different output.
        alternate = case["no_jit_sqrt_price"], case["no_jit_tick"], case["no_jit_liquidity"]
        carried = compare_swap(rpc, events, mint, second, amount_specified=8_000,
                               price_limit=limit, alternate_start=alternate)
        self.assertEqual((carried["no_jit_start_tick"], carried["comparisons"][0]["no_jit_output"]),
                         (5, 7_928))

        self.assertEqual(summarize_position(mint, rows)["external_swap_position_comparisons"],
                         {"exact input, different fills": 1, "unverified or conditional": 1})

    def test_traced_exact_output_measures_input_for_same_output(self):
        pool = Pool(Q96, 0, 1_000_000, 10, 500, {0: 1 << 1}, {10: 10_000})
        observed = quote(pool, False, -195)
        swap = replace(self.swap, amount0=-195, amount1=observed.amount_in_used,
                       tick=observed.tick, sqrt_price=observed.sqrt_price_x96,
                       liquidity=observed.liquidity)
        result = compare_swap(self.rpc, [self.mint, swap], self.mint, swap,
                              amount_specified=-195, price_limit=sqrt_at_tick(887272) - 1)
        case, = result["comparisons"]
        self.assertTrue(case["verified"])
        self.assertEqual(case["no_jit_output"], 195)
        self.assertEqual(case["input_saved"], case["no_jit_input"] - swap.amount1)

    def test_new_pool_has_no_parent_bitmap(self):
        initialized = Event("Initialize", "pool", 50, 1, "init", tick=0, sqrt_price=Q96)
        base = replace(self.mint, index=3, owner="old", lower=-1000, upper=1000, liquidity=900_000)
        old_range = replace(self.mint, index=4, owner="old", lower=10, upper=1000, liquidity=110_000)
        result = compare_swap(self.rpc, [initialized, base, old_range, self.mint, self.swap],
                              self.mint, self.swap)
        self.assertTrue(result["comparisons"][0]["verified"])
        self.assertEqual(self.rpc.blocks, [50])  # Only the immutable pool parameters.

    def test_trace_supplies_direction_through_an_empty_range(self):
        initialized = Event("Initialize", "pool", 50, 1, "init", tick=0, sqrt_price=Q96)
        mint = replace(self.mint, lower=100, upper=200)
        limit = sqrt_at_tick(5)
        swap = replace(self.swap, amount0=0, amount1=0, sqrt_price=limit, tick=5, liquidity=0)
        row, = compare_episode(self.rpc, [initialized, mint, swap], mint, [swap],
                               {swap.index: (False, 77, limit)}).values()
        self.assertEqual(row["start_share"], [0, 0])
        self.assertTrue(row["comparisons"][0]["verified"])
        self.assertFalse(row["comparisons"][0]["no_jit_full_fill"])

    def test_empty_words_batched_through_both_protocol_price_limits(self):
        spacing = 10
        for left in (True, False):
            with self.subTest(left=left):
                step = -1 if left else 1
                last_word = (step * MAX_TICK) // spacing // 256
                first_word = last_word - 10 * step
                tick = first_word * 256 * spacing
                pool = Pool(sqrt_at_tick(tick), tick, 0, spacing, 500, {}, {})
                limit = sqrt_at_tick(step * MAX_TICK) - step
                rpc = StateRpc()
                window = TickWindow(rpc, self.swap, pool, [self.mint], self.mint, left, False, None)
                result = window.quote(window.without, 100, limit)
                self.assertEqual((result.sqrt_price_x96, result.amount_in_used, result.amount_out),
                                 (limit, 0, 0))
                words = list(range(first_word, last_word + step, step))
                self.assertEqual(rpc.bitmap_batches, [[w] for w in words[:8]] + [words[8:]])

    def test_no_phantom_boundary_after_removing_mint(self):
        rpc = StateRpc()
        actual = Pool(Q96, 0, 1_000_000, 10, 500, {0: 0, -1: 1 << 255}, {-10: 100_000})
        observed = quote(actual, True, 2_000)
        swap = replace(self.swap, amount0=2_000, amount1=-observed.amount_out,
                       tick=observed.tick, sqrt_price=observed.sqrt_price_x96, liquidity=900_000)
        result = compare_swap(rpc, [self.mint, swap], self.mint, swap)
        expected = swap_step(Q96, sqrt_at_tick(-2560), 900_000, 2_000, 500)
        self.assertEqual(result["comparisons"][0]["no_jit_output"], expected[2])
        self.assertEqual(rpc.words, [0, -1])

    def test_preceding_swap_overrides_parent_active_state(self):
        # The prior Swap already incorporates an earlier same-block mint.
        early = replace(self.mint, index=2, owner="other", liquidity=23, upper=20)
        prior = replace(self.swap, index=6, liquidity=900_000, tick=0, sqrt_price=Q96)
        unrelated = replace(self.mint, index=7, block=49)
        later = replace(self.mint, index=20)
        events = [self.mint, self.swap, unrelated, later, prior, early]
        result = compare_swap(self.rpc, events, self.mint, self.swap)
        self.assertEqual(result["start_share"], [100_000, 1_000_000])
        self.assertTrue(result["comparisons"][0]["verified"])

    def test_wrong_logged_price_blocks_comparison(self):
        corrupted = replace(self.swap, sqrt_price=self.swap.sqrt_price + 1)
        result = compare_swap(self.rpc, [self.mint, corrupted], self.mint, corrupted)
        for case in result["comparisons"]:
            self.assertIn("differs", case["reason"])
            self.assertNotIn("no_jit_output", case)

    def test_partial_burn_leaves_a_measurable_paid_step(self):
        init = Event("Initialize", "pool", 50, 1, "init", tick=0, sqrt_price=Q96)
        mint = replace(self.mint, lower=-1000, upper=1000)
        base = replace(mint, index=2, tx="other-mint", owner="other", liquidity=900_000)
        partial = replace(mint, kind="Burn", index=9, tx="partial", liquidity=60_000)
        close = replace(partial, index=20, tx="close", liquidity=40_000)
        # Fee of one raw unit leaves 599 of the 600 token1 input to move the price.
        swap = replace(self.swap, amount0=-598, amount1=600, liquidity=940_000,
                       sqrt_price=Q96 + (599 << 96) // 940_000, tick=12)
        events = [init, base, mint, partial, swap, close]
        args = {swap.index: (False, 600, sqrt_at_tick(100))}
        rows = compare_episode(StateRpc(), events, mint, [swap], args)
        row = rows[swap.index]
        self.assertEqual(row["steps"], [dict(start_tick=0, share=[40_000, 940_000],
                                             gross_input=600, output=598)])
        self.assertEqual(row["start_share"], [40_000, 940_000])
        case, = row["comparisons"]
        self.assertTrue(case["verified"])
        self.assertNotIn("no_jit_input", case)
        self.assertIn("burn", case["reason"])
        summary = summarize_position(mint, rows)
        self.assertEqual(summary["positions_active_in_verified_paid_steps"], 1)
        self.assertEqual(summary["external_swap_position_comparisons"], {"unverified or conditional": 1})

    def test_burn_after_another_deposit_has_ambiguous_minted_share(self):
        top_up = replace(self.mint, index=9, liquidity=1)
        burn = replace(self.mint, kind="Burn", index=10, liquidity=1)
        result = compare_swap(self.rpc, [self.mint, top_up, burn, self.swap], self.mint, self.swap)
        self.assertIn("ambiguous", result["reason"])
        self.assertIsNone(result["start_share"])

    def test_multiswap_carries_price_and_intervening_active_liquidity(self):
        rpc = StateRpc()
        mint = replace(self.mint, lower=-1000, upper=1000, liquidity=9_000_000)
        middle = replace(mint, index=14, lower=20, upper=30, liquidity=100_000, owner="other")
        pool = Pool(Q96, 0, 9_900_000, 10, 500,
                    {0: 1 << 100, -1: 1 << 156}, {-1000: 9_000_000, 1000: -9_000_000})
        first = quote(pool, False, 1000)
        swap1 = replace(self.swap, amount0=-first.amount_out, amount1=1000, sqrt_price=first.sqrt_price_x96,
                        tick=first.tick, liquidity=first.liquidity)
        # The intervening mint is above the actual price and in range at the alternate price.
        second = quote(replace(pool, sqrt_price_x96=first.sqrt_price_x96, tick=first.tick), True, 100)
        swap2 = replace(self.swap, index=20, amount0=100, amount1=-second.amount_out,
                        sqrt_price=second.sqrt_price_x96, tick=second.tick, liquidity=second.liquidity)
        right_limit = sqrt_at_tick(887272) - 1
        left_limit = sqrt_at_tick(-887272) + 1
        args = {swap1.index: (False, 1000, right_limit), swap2.index: (True, 100, left_limit)}
        events = [mint, swap1, middle, swap2]
        # The first swap still moves the alternate price if only the second is reported.
        only, = compare_episode(rpc, events, mint, [swap2], args).values()
        self.assertEqual(only["baseline"], "without mint from episode start")
        self.assertIsNone(only["path_reason"])
        self.assertEqual(only["no_jit_start_liquidity"], 1_000_000)
        self.assertTrue(20 <= only["no_jit_start_tick"] < 30)
        self.assertLess(only["start_tick"], 20)
        self.assertTrue(only["comparisons"][0]["no_jit_full_fill"])
        # Missing a prior call's price limit breaks the joint counterfactual.
        del args[swap1.index]
        conditional, = compare_episode(rpc, events, mint, [swap2], args).values()
        self.assertEqual(conditional["baseline"], "observed pre-swap price")
        self.assertEqual(conditional["no_jit_start_liquidity"], 900_000)
        self.assertIn("log 12", conditional["path_reason"])


if __name__ == "__main__":
    unittest.main()
