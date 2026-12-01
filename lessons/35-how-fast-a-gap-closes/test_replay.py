"""Replay hand-made Ethereum logs, including gaps hidden at block end."""

from itertools import product
import unittest

from replay import (
    SUSHI, UNI, SWAP_TOPIC, SYNC_TOPIC, WETH,
    amount_out, best_trade, direction, replay_window,
)


def address(number):
    return f"0x{number:040x}"


def pool(venue, symbol="USDC", weth_is_first=False, initial=(1000, 1000), final=(1000, 1000)):
    tokens = (WETH, address(10)) if weth_is_first else (address(10), WETH)
    return {"venue": venue, "symbol": symbol, "token0": tokens[0], "token1": tokens[1],
            "initial": initial, "final": final}


def log(pool_address, block, tx, index, topic, values):
    topics = [topic]
    if topic == SWAP_TOPIC:
        topics += ["0x" + "00" * 32] * 2
    return {
        "blockNumber": hex(block), "transactionIndex": hex(tx), "logIndex": hex(index),
        "transactionHash": f"0x{block * 1000 + tx:064x}", "address": pool_address,
        "topics": topics, "data": "0x" + "".join(f"{v:064x}" for v in values),
    }


def window(logs, **kwargs):
    return {
        "first": 11, "last": 15, "logs": logs,
        "pools": {address(1): pool(UNI, **kwargs), address(2): pool(SUSHI)},
    }


class ReplayTest(unittest.TestCase):
    def test_two_pool_swaps_update_reserves_once_in_block_log_order(self):
        # Both pools receive 100 countertokens and pay out 90 WETH.
        logs = [
            log(address(1), 12, 3, 20, SYNC_TOPIC, (1100, 910)),
            log(address(1), 12, 3, 21, SWAP_TOPIC, (100, 0, 0, 90)),
            log(address(2), 12, 8, 52, SYNC_TOPIC, (1100, 910)),
            log(address(2), 12, 8, 53, SWAP_TOPIC, (100, 0, 0, 90)),
        ]
        sample = window(list(reversed(logs)), final=(1100, 910))
        sample["pools"][address(2)]["final"] = (1100, 910)
        episode, = replay_window(sample)
        opening, closing = episode["opening"], episode["closing"]
        self.assertEqual((opening["tx_index"], closing["tx_index"]), (3, 8))
        self.assertEqual(closing["log_index"] - opening["log_index"], 32)
        self.assertEqual((opening["trigger"], closing["swap_weth_delta"]), ("swap", -90))
        self.assertEqual((opening["swap_countertoken_delta"], closing["swap_countertoken_delta"]),
                         (100, 100))
        self.assertEqual(episode["direction"], UNI)
        self.assertEqual(episode["opening_state"], {UNI: (910, 1100), SUSHI: (1000, 1000)})
        self.assertEqual(episode["block_ends_outside"], 0)
        self.assertGreater(episode["gain_wei"], 0)

    def test_flip_stays_outside_until_one_sync_reaches_band(self):
        logs = [
            log(address(1), 11, 0, 10, SYNC_TOPIC, (1100, 1000)),
            log(address(1), 12, 4, 29, SYNC_TOPIC, (900, 1000)),
            log(address(1), 15, 0, 10, SYNC_TOPIC, (1000, 1000)),
        ]
        row, = replay_window(window(logs))
        self.assertEqual((row["direction"], row["flips"], row["block_ends_outside"]),
                         (UNI, 1, 4))
        self.assertEqual(row["opening"]["trigger"], "other_sync")
        self.assertIsNone(row["closing"]["swap_weth_delta"])
        self.assertIsNone(row["closing"]["swap_countertoken_delta"])

    def test_parent_is_left_censored_and_final_opening_is_right_censored(self):
        logs = [
            log(address(1), 11, 1, 9, SYNC_TOPIC, (1000, 1000)),
            log(address(1), 15, 2, 8, SYNC_TOPIC, (850, 1000)),
        ]
        inherited, observed = replay_window(
            window(logs, initial=(800, 1000), final=(850, 1000))
        )
        self.assertIsNone(inherited["opening"])
        self.assertIsNone(inherited["gain_wei"])
        self.assertEqual(inherited["block_ends_outside"], 0)
        self.assertIsNone(observed["closing"])
        self.assertEqual((observed["direction"], observed["block_ends_outside"]), (SUSHI, 1))

    def test_inherited_usdc_gap_has_no_opening_state(self):
        # USDC/WETH reserves at the end of 16,805,600, after log 230.
        uni = (35_678_877_656_092, 22_675_590_558_429_318_938_719)
        sushi = (19_394_033_746_230, 12_401_044_799_055_096_302_407)
        sushi_close = (19_395_529_546_230, 12_400_091_288_680_829_942_385)
        sample = {
            "first": 16_805_601, "last": 16_805_602,
            "pools": {address(1): pool(UNI, initial=uni, final=uni),
                      address(2): pool(SUSHI, initial=sushi, final=sushi_close)},
            "logs": [log(address(2), 16_805_602, 2, 13, SYNC_TOPIC, sushi_close)],
        }
        row, = replay_window(sample)
        self.assertEqual(row["closing"]["log_index"], 13)
        self.assertIsNone(row["opening"])
        self.assertIsNone(row["opening_state"])

    def test_pairs_are_independent_and_weth_can_be_token0(self):
        logs = [
            log(address(3), 12, 2, 8, SYNC_TOPIC, (1100, 910)),
            log(address(3), 12, 2, 9, SWAP_TOPIC, (100, 0, 0, 90)),
            log(address(3), 12, 2, 21, SYNC_TOPIC, (1000, 1000)),
            log(address(1), 12, 2, 27, SYNC_TOPIC, (910, 1100)),
        ]
        sample = window(logs, final=(910, 1100))
        sample["pools"].update({
            address(3): pool(UNI, "USDT", weth_is_first=True),
            address(4): pool(SUSHI, "USDT", weth_is_first=True),
        })
        usdc, usdt = sorted(replay_window(sample), key=lambda r: r["symbol"])
        self.assertIsNone(usdc["closing"])
        self.assertEqual(usdt["opening"]["swap_weth_delta"], 100)
        self.assertEqual(usdt["opening"]["tx_hash"], usdt["closing"]["tx_hash"])

    def test_no_log_can_leave_a_left_censored_episode_open(self):
        row, = replay_window(window([], initial=(700, 1000), final=(700, 1000)))
        self.assertIsNone(row["opening"])
        self.assertIsNone(row["closing"])
        self.assertEqual(row["block_ends_outside"], 5)

    def test_empty_reserve_during_gap_rejects_window(self):
        weth = 100 * 10**18
        initial = (100_000 * 10**6, weth)
        events = [
            log(address(1), block, 1, 4, SYNC_TOPIC, (usdc * 10**6, weth))
            for block, usdc in [(11, 120_000), (12, 0), (13, 120_000), (14, 100_000)]
        ]
        sample = window(events, initial=initial, final=initial)
        sample["pools"][address(2)].update(initial=initial, final=initial)
        with self.assertRaisesRegex(ValueError, "zero reserve"):
            replay_window(sample)

    def test_empty_parent_reserve_rejects_window(self):
        with self.assertRaisesRegex(ValueError, "zero reserve"):
            replay_window(window([], initial=(0, 1000), final=(0, 1000)))

    def test_malformed_swap_cannot_label_write(self):
        for reserves, amounts, indexed in (
            ((1100, 1000), (100, 0, 0, 0), True),
            ((1100, 910), (100, 0, 0, 90), False),
            ((1000, 990), (10, 0, 10, 10), True),
        ):
            sync = log(address(1), 12, 3, 20, SYNC_TOPIC, reserves)
            swap = log(address(1), 12, 3, 21, SWAP_TOPIC, amounts)
            if not indexed:
                swap["topics"] = [SWAP_TOPIC]
            with self.subTest(amounts=amounts, indexed=indexed), self.assertRaisesRegex(ValueError, "Swap"):
                replay_window(window([sync, swap], final=reserves))

    def test_swap_with_same_token_repayment_keeps_its_net_amounts(self):
        sync = log(address(1), 12, 3, 20, SYNC_TOPIC, (1100, 910))
        swap = log(address(1), 12, 3, 21, SWAP_TOPIC, (101, 0, 1, 90))
        episode, = replay_window(window([sync, swap], final=(1100, 910)))
        self.assertEqual(episode["opening"]["trigger"], "swap")
        self.assertEqual(episode["opening"]["swap_countertoken_delta"], 100)

    def test_transaction_order_follows_block_log_order(self):
        opening = log(address(1), 12, 9, 4, SYNC_TOPIC, (1100, 1000))
        earlier = log(address(1), 12, 2, 6, SYNC_TOPIC, (1000, 1000))
        for closing in (earlier, dict(earlier, transactionIndex="0x9"),
                        dict(earlier, transactionIndex="0xa", transactionHash=opening["transactionHash"])):
            with self.subTest(closing=closing), self.assertRaisesRegex(ValueError, "transaction"):
                replay_window(window([closing, opening]))

    def test_rejects_missing_or_mismatched_data(self):
        with self.assertRaisesRegex(ValueError, "end state"):
            replay_window(window([], final=(600, 1000)))
        sync = log(address(1), 12, 2, 17, SYNC_TOPIC, (1000, 1000))
        for position, tx, pool_number in [(18, 4, 1), (21, 2, 1), (18, 2, 2)]:
            swap = log(address(pool_number), 12, tx, position, SWAP_TOPIC, (100, 0, 0, 90))
            with self.assertRaisesRegex(ValueError, "preceding Sync"):
                replay_window(window([sync, swap]))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            replay_window(window([sync, sync]))
        swap = log(address(1), 12, 2, 18, SWAP_TOPIC, (100, 0, 0, 90))
        with self.assertRaisesRegex(ValueError, "Swap amounts"):
            replay_window(window([sync, swap]))


class SizingTest(unittest.TestCase):
    def test_optimum_fits_both_input_reserves(self):
        maximum = 2**112 - 1
        for reserves, expected in (
            ((100, 1000, maximum, maximum), (0, 0)),
            ((100, 1000, maximum - 9, maximum), (1, 7)),
            ((maximum - 2, maximum, 100, 1000), (2, 7)),
            ((maximum, maximum, 100, 1000), (0, 0)),
        ):
            with self.subTest(reserves=reserves):
                self.assertEqual(best_trade(*reserves), expected)

    def test_usdc_to_weth_quote_floors_to_the_wei(self):
        usdc, weth = 10**6, 10**18
        self.assertEqual(amount_out(1_000 * usdc, 2_000_000 * usdc, 1_000 * weth),
                         498_251_621_566_649_025)

    def test_strict_fee_band_and_positive_rate_that_rounds_to_zero(self):
        equal = {UNI: (1000**2, 997**2), SUSHI: (1000, 1000)}
        self.assertIsNone(direction(equal))
        self.assertIsNone(direction({UNI: equal[SUSHI], SUSHI: equal[UNI]}))
        self.assertEqual(direction({UNI: (5, 6), SUSHI: (5, 5)}), UNI)
        self.assertEqual(best_trade(5, 6, 5, 5), (0, 0))

    def test_sizing_matches_all_inputs_for_small_pools(self):
        for reserves in product((2, 7, 15, 31), repeat=4):
            i, j, k, m = reserves
            def gross(size):
                return amount_out(amount_out(size, i, j), k, m) - size

            size, gain = best_trade(*reserves)
            with self.subTest(reserves=reserves):
                self.assertEqual(gain, max(map(gross, range(m))))
                self.assertEqual(gross(size), gain)


if __name__ == "__main__":
    unittest.main()
