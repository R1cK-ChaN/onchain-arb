"""Offline checks for census.py. Run: python3 -m unittest discover -s lessons/09-long-tail-census"""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import census as lesson
from census import (
    AGE_BUCKETS,
    FEE_BAND_BPS,
    USDC,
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
BLOCK_HASH = "0x" + "ab" * 32


def word(value):
    return f"{value:064x}"


def aggregate_reply(*rows):
    """Encode successful Multicall results whose payloads are tuples of ABI words."""
    offsets, items = [], []
    offset = 32 * len(rows)
    for row in rows:
        item = word(1) + word(64) + word(32 * len(row)) + "".join(word(n) for n in row)
        offsets.append(word(offset))
        items.append(item)
        offset += len(item) // 2
    return "0x" + word(32) + word(len(rows)) + "".join(offsets + items)


class CensusReadTest(unittest.TestCase):
    block = 123
    sushi = "0x" + "11" * 20
    uni = "0x" + "22" * 20

    def setUp(self):
        reserves = "0x" + word(100) + word(200) + word(0)
        self.replies = {
            (lesson.SUSHISWAP_FACTORY, lesson.ALL_PAIRS_LENGTH): "0x" + word(1),
            (lesson.SUSHISWAP_FACTORY, lesson.ALL_PAIRS): "0x" + lesson.word(self.sushi),
            (self.sushi, lesson.TOKEN0): "0x" + lesson.word(TOKEN),
            (self.sushi, lesson.TOKEN1): "0x" + lesson.word(WETH),
            (lesson.UNISWAP_FACTORY, lesson.GET_PAIR): "0x" + lesson.word(self.uni),
            (self.sushi, lesson.GET_RESERVES): reserves,
            (self.uni, lesson.GET_RESERVES): reserves,
        }

    def eth_calls(self, calls, block_hash):
        self.assertEqual(block_hash, BLOCK_HASH)
        return [self.replies[(target, data[:10])] for target, data in calls]

    def call(self, method, params):
        self.assertEqual((method, params), ("eth_getBlockByNumber", [hex(self.block), False]))
        return {"number": hex(self.block), "hash": BLOCK_HASH, "timestamp": "0x1", "baseFeePerGas": "0x1"}

    def test_reorg_does_not_create_a_candidate(self):
        hash_a, hash_b = "0x" + "aa" * 32, "0x" + "bb" * 32
        reserve_call = encode_aggregate3([(pool, lesson.GET_RESERVES) for pool in (self.sushi, self.uni)])
        for header_hash, fee in ((hash_a, 1), (hash_b, 10**9)):
            with self.subTest(header_hash=header_hash):
                discovery = iter([
                    aggregate_reply((1,)),
                    aggregate_reply((int(self.sushi, 16),)),
                    aggregate_reply((int(TOKEN, 16),), (int(WETH, 16),)),
                    aggregate_reply((int(self.uni, 16),)),
                ])
                block_params = []

                def call(method, params):
                    if method == "eth_getBlockByNumber":
                        self.assertEqual(params, ["0x7b", False])
                        return {"number": "0x7b", "hash": header_hash, "timestamp": "0x7b", "baseFeePerGas": hex(fee)}
                    self.assertEqual(method, "eth_call")
                    query, block = params
                    block_params.append(block)
                    if query["data"] == reserve_call:
                        # At this point a lookup by height always sees state B.
                        sushi_token = 10_000 if block == {"blockHash": hash_a} else 40_000
                        return aggregate_reply((sushi_token, 10_000, 123), (10_000, 10_000, 123))
                    return next(discovery)

                with (
                    patch("sys.argv", ["census.py", "--block", "123", "--gas-units", "1", "--top", "0"]),
                    patch.object(lesson.Rpc, "call", side_effect=call),
                    patch.object(lesson.time, "sleep"),
                    redirect_stdout(io.StringIO()) as stdout,
                ):
                    lesson.main()
                self.assertRegex(stdout.getvalue(), r"above the gas estimate\s+0 pairs")
                self.assertEqual(block_params, [{"blockHash": header_hash}] * 5)

    def test_failed_required_read_stops_the_census(self):
        counts, pairs = lesson.census(self, BLOCK_HASH)
        self.assertEqual(counts, {"sushi": 1, "against_weth": 1, "on_both": 1})
        row = measure_pair(pairs[0]["sushi_reserves"], pairs[0]["uni_reserves"], 1, 0)
        self.assertEqual(row["profit"], 0)
        for target, selector in self.replies:
            for result in (None, "0x01"):
                with self.subTest(target=target, selector=selector, result=result):
                    with patch.dict(self.replies, {(target, selector): result}):
                        with self.assertRaisesRegex(RuntimeError, f"{selector}.*{target}.*block {BLOCK_HASH}"):
                            lesson.census(self, BLOCK_HASH)

    def test_empty_screen_ends_before_the_fork(self):
        for reserve in (100, 0):
            with self.subTest(reserve=reserve), tempfile.TemporaryDirectory() as directory:
                output = Path(directory) / "candidates.json"
                output.write_text('{"block":122,"tokens":["old"]}')
                args = ["census.py", "--block", "123", "--top", "0", "--gas-units", "0", "--save", str(output)]
                reserves = "0x" + word(reserve) + word(200) + word(0)
                with (
                    patch("sys.argv", args),
                    patch.object(lesson, "Rpc", return_value=self),
                    patch.dict(self.replies, {(self.sushi, lesson.GET_RESERVES): reserves}),
                    redirect_stdout(io.StringIO()) as stdout,
                ):
                    lesson.main()
                self.assertEqual(
                    json.loads(output.read_text()),
                    {"block": 123, "tokens": [], "inputs": [], "predicted": []},
                )
                self.assertIn("Skip the lesson 10 fork test", stdout.getvalue())

    def test_negative_gas_rejected_before_saving_a_zero_gain(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "candidates.json"
            args = ["census.py", "--block", "123", "--top", "0", "--gas-units", "-1", "--save", str(output)]
            with (
                patch("sys.argv", args),
                patch.object(lesson, "Rpc", return_value=self) as rpc,
                redirect_stdout(io.StringIO()),
                redirect_stderr(io.StringIO()) as stderr,
                self.assertRaises(SystemExit) as caught,
            ):
                lesson.main()
            self.assertEqual(caught.exception.code, 2)
            self.assertIn("--gas-units", stderr.getvalue())
            rpc.assert_not_called()
            self.assertFalse(output.exists())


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

    def test_rejects_a_short_chunk_before_reading_the_next(self):
        rpc = lesson.Rpc("https://rpc.invalid")
        calls = [(lesson.SUSHISWAP_FACTORY, lesson.ALL_PAIRS + word(i)) for i in range(3)]
        replies = [aggregate_reply((11,)), aggregate_reply((33,), (44,))]
        with (
            patch.object(lesson, "CALLS_PER_REQUEST", 2),
            patch.object(rpc, "call", side_effect=replies) as request,
            patch.object(lesson.time, "sleep"),
        ):
            with self.assertRaisesRegex(RuntimeError, "asked for 2 calls, got 1"):
                rpc.eth_calls(calls, BLOCK_HASH)
        self.assertEqual(request.call_count, 1)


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

    def test_second_hop_boundary_finds_an_extra_wei(self):
        buy = (30, 60_000_000)
        sell = (5_300_000_000, 570_000)
        self.assertEqual(quote_round_trip(buy, sell), (38_611, 5_249_897_933))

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

    def test_most_recent_write_across_uint32_wrap(self):
        now = 2**32 + 2
        for sushi_time, uni_time in ((1, 0), (2**32 - 1, 1), (1, 2**32 - 1)):
            with self.subTest(sushi=sushi_time, uni=uni_time):
                row = measure_pair((1, 1, sushi_time), (1, 1, uni_time), now, 0)
                self.assertEqual(row["age"], 1)

    def test_an_empty_pool_is_not_measured(self):
        self.assertIsNone(measure_pair((0, 0, 0), (ETH, ETH, 1), now=10, gas_cost=0))


class ReportTest(unittest.TestCase):
    def report(self, pairs):
        counts = dict.fromkeys(("sushi", "against_weth", "on_both"), len(pairs))
        output = io.StringIO()
        with (
            patch("sys.argv", ["census.py", "--block", "123"]),
            patch("census.Rpc") as rpc,
            patch("census.census", return_value=(counts, pairs)),
            redirect_stdout(output),
        ):
            rpc.return_value.call.return_value = {"number": "0x7b", "hash": BLOCK_HASH, "timestamp": "0x2", "baseFeePerGas": "0x1"}
            rpc.return_value.eth_calls.side_effect = lambda calls, block_hash: [None] * len(calls)
            lesson.main()
            self.assertEqual(rpc.return_value.eth_calls.call_args.args[1], BLOCK_HASH)
        return output.getvalue()

    def test_empty_uniswap_reference_keeps_other_pairs_in_report(self):
        other = {"token": TOKEN, "sushi_reserves": (1, 2, 0), "uni_reserves": (1, 2, 0)}
        for uni in ((0, 2, 0), (1, 0, 0)):
            with self.subTest(uni=uni):
                reference = {"token": USDC, "sushi_reserves": (1, 2, 0), "uni_reserves": uni}
                report = self.report([reference, other])
                self.assertIn("1 WETH = ? USDC", report)
                self.assertIn(TOKEN, report)

    def test_top_table_shows_small_weth_reserves(self):
        for sushi, uni, expected in (
            (231_123_000_000_000, 101_456_000_000_000, ["0.000231", "0.000101"]),
            (1, 10**12, ["<0.000001", "0.000001"]),
        ):
            with self.subTest(sushi=sushi, uni=uni):
                pair = {"token": TOKEN, "sushi_reserves": (sushi, 1, 0), "uni_reserves": (uni, 1, 0)}
                report = self.report([pair])
                row = next(line for line in report.splitlines() if TOKEN in line)
                self.assertEqual(row.split()[2:4], expected)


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
