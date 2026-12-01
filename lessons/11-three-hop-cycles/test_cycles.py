"""Offline checks for cycles.py. Run: python3 -m unittest discover -s lessons/11-three-hop-cycles"""

import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

import cycles
from cycles import (
    FEE,
    WETH,
    best_input,
    candidates,
    enumerate_cycles,
    fold,
    least_input,
    measure_cycle,
    simulate,
    zero_size_rate,
)

ETH = 10**18
A = "0x00000000000000000000000000000000000000aa"
B = "0x00000000000000000000000000000000000000bb"


def pool(address, token0, token1, r0, r1, venue="x", ts=0):
    return {
        "address": address,
        "venue": venue,
        "token0": token0,
        "token1": token1,
        "r0": r0,
        "r1": r1,
        "ts": ts,
    }


class FoldTest(unittest.TestCase):
    def test_one_hop_is_the_pool_itself(self):
        self.assertEqual(fold([(100, 200)]), (100, 200))

    def test_folded_pool_gives_the_same_output_as_hop_by_hop(self):
        hops = [(100 * ETH, 300_000 * ETH), (500_000 * ETH, 9 * ETH), (40 * ETH, 80 * ETH)]
        e0, e1 = fold(hops)
        for amount in (ETH // 1000, ETH, 25 * ETH):
            folded = FEE * e1 * amount / (e0 + FEE * amount)
            exact = Fraction(amount)
            for x, y in hops:
                exact = FEE * y * exact / (x + FEE * exact)
            self.assertEqual(folded, exact)

    def test_zero_size_rate_is_the_product_of_the_spot_rates_after_fees(self):
        hops = [(100, 300), (500, 9), (40, 80)]
        spot = Fraction(300, 100) * Fraction(9, 500) * Fraction(80, 40)
        self.assertEqual(zero_size_rate(hops), FEE**3 * spot)


class BestInputTest(unittest.TestCase):
    # WETH -> A -> B -> WETH. The last pool pays 5% more WETH than a fair price.
    HOPS = [
        (1_000 * ETH, 2_000_000 * ETH),
        (3_000_000 * ETH, 1_500_000 * ETH),
        (1_000_000 * ETH, 1_050 * ETH),
    ]

    def test_no_input_when_the_rate_after_fees_is_not_above_one(self):
        fair = [(1_000 * ETH, 2_000_000 * ETH), (2_000_000 * ETH, 1_000 * ETH)]
        self.assertEqual(best_input(fair), 0)

    def test_selected_input_beats_one_percent_away_on_a_deep_route(self):
        dx = best_input(self.HOPS)
        best = simulate(self.HOPS, dx) - dx
        self.assertGreater(best, 0)
        for other in (dx * 99 // 100, dx * 101 // 100):
            self.assertLess(simulate(self.HOPS, other) - other, best)

    def test_integer_rounding_can_move_a_gross_gain_to_the_next_input(self):
        for hops in ([(5, 15), (15, 15)], [(5, 5), (5, 20), (5, 10)]):
            with self.subTest(hops=hops):
                self.assertLessEqual(simulate(hops, 1), 1)
                self.assertEqual(simulate(hops, 2), 3)
                self.assertEqual(best_input(hops), 2)

    def test_integer_gain_at_a_later_hop_boundary(self):
        hops = [(2, 4), (10, 5), (2, 25)]
        # The smooth optimum rounds down to 2. The second hop first pays
        # one unit when the starting input reaches 7.
        self.assertEqual([simulate(hops, size) for size in (1, 2, 3)], [0, 0, 0])
        self.assertEqual([simulate(hops[:2], size) for size in (6, 7)], [0, 1])
        self.assertEqual(simulate(hops, 7), 8)
        self.assertEqual(best_input(hops), 7)

    def test_exactly_reachable_and_unreachable_output_boundaries(self):
        hops = [(997, 2000)]
        self.assertEqual(least_input(hops, 1000), 1000)
        self.assertLess(simulate(hops, 999), 1000)
        self.assertEqual(simulate(hops, 1000), 1000)
        self.assertIsNone(least_input(hops, 2000))

    def test_smooth_profit_is_depth_times_the_square_of_root_rate_minus_one(self):
        for scale in (1, 10):
            for root_rate in (2, 3):
                hops = [(997 * scale, 1000 * scale), (997 * scale, 1000 * scale * root_rate**2)]
                e0, e1 = fold(hops)
                depth = e0 / FEE
                self.assertEqual(depth, 500 * scale)
                self.assertEqual(zero_size_rate(hops), root_rate**2)
                size = depth * (root_rate - 1)
                output = e1 * size / (depth + size)
                self.assertEqual(output - size, depth * (root_rate - 1)**2)

    def test_simulate_uses_the_contract_rounding_at_every_hop(self):
        hops = [(1000, 3000), (5000, 900)]
        # Input 102 gives 276 whole units at the first hop, then 46.
        # Carrying the fractional first output into the second hop gives 47.
        e0, e1 = fold(hops)
        self.assertEqual(int(FEE * e1 * 102 / (e0 + FEE * 102)), 47)
        self.assertEqual(simulate(hops, 102), 46)


class EnumerateTest(unittest.TestCase):
    def setUp(self):
        self.pools = [
            pool("0x01", WETH, A, 100 * ETH, 200_000 * ETH, venue="s"),
            pool("0x02", A, WETH, 150_000 * ETH, 90 * ETH, venue="u"),
            pool("0x03", WETH, B, 100 * ETH, 100_000 * ETH, venue="s"),
            pool("0x04", A, B, 2_000_000 * ETH, 1_000_000 * ETH, venue="s"),
            pool("0x05", A, B, 0, 0, venue="u"),  # empty: never part of a cycle
        ]

    def test_two_hop_cycles_use_two_different_pools_of_one_token(self):
        cycles = [c for c in enumerate_cycles(self.pools) if len(c["pools"]) == 2]
        routes = {tuple(p["address"] for p in c["pools"]) for c in cycles}
        self.assertEqual(routes, {("0x01", "0x02"), ("0x02", "0x01")})

    def test_three_hop_cycles_go_both_ways_round_and_skip_empty_pools(self):
        cycles = [c for c in enumerate_cycles(self.pools) if len(c["pools"]) == 3]
        routes = {tuple(p["address"] for p in c["pools"]) for c in cycles}
        self.assertEqual(
            routes,
            {
                ("0x01", "0x04", "0x03"),
                ("0x03", "0x04", "0x01"),
                ("0x02", "0x04", "0x03"),
                ("0x03", "0x04", "0x02"),
            },
        )

    def test_hops_are_oriented_along_the_route(self):
        route = ["0x02", "0x04", "0x03"]
        cycle = next(
            c for c in enumerate_cycles(self.pools) if [p["address"] for p in c["pools"]] == route
        )
        self.assertEqual(cycle["tokens"], [WETH, A, B])
        self.assertEqual(
            cycle["hops"],
            [(90 * ETH, 150_000 * ETH), (2_000_000 * ETH, 1_000_000 * ETH), (100_000 * ETH, 100 * ETH)],
        )


class MeasureTest(unittest.TestCase):
    def test_oldest_write_across_uint32_wrap(self):
        now = 2**32 + 2
        for timestamps, expected_age in (([1, 0], 2), ([0, 2**32 - 1], 3)):
            with self.subTest(timestamps=timestamps):
                cycle = {"hops": [(10, 20), (20, 10)], "pools": [{"ts": ts} for ts in timestamps]}
                self.assertEqual(measure_cycle(cycle, now, 0)["quiet"], expected_age)

    def test_a_dust_pool_gives_a_huge_rate_and_almost_no_profit(self):
        deep = [(1_000 * ETH, 2_000_000 * ETH), (2_000_000 * ETH, 1_020 * ETH)]
        # A pool holding a millionth of a millionth of a WETH, priced 1000x off.
        dust = [(10**6, 2 * 10**12), (2_000_000 * ETH, 1_000 * ETH)]
        deep_row = measure_cycle({"hops": deep, "pools": [{"ts": 5}, {"ts": 9}]}, now=10, gas_cost=0)
        dust_row = measure_cycle({"hops": dust, "pools": [{"ts": 5}, {"ts": 9}]}, now=10, gas_cost=0)
        self.assertGreater(dust_row["rate"], 100 * deep_row["rate"])
        self.assertLess(dust_row["profit"], deep_row["profit"] // 10**6)
        self.assertEqual(deep_row["quiet"], 5)


class QuantileTest(unittest.TestCase):
    def test_nearest_rank_at_decimal_boundary(self):
        values = range(1, 51)
        self.assertEqual(cycles.quantile(values, 0.14), 7)
        self.assertEqual(cycles.quantile(values, 0.141), 8)


class RpcTest(unittest.TestCase):
    url = "https://example.invalid"

    @staticmethod
    def reply(**fields):
        return io.BytesIO(json.dumps({"jsonrpc": "2.0", "id": 1, **fields}).encode())

    def test_rejects_wrong_id(self):
        with patch("cycles.urllib.request.urlopen", return_value=self.reply(id=999, result="0x1")) as open_url:
            with self.assertRaisesRegex(RuntimeError, "ID"):
                cycles.Rpc(self.url).call("eth_chainId", [])
            self.assertEqual(json.loads(open_url.call_args.args[0].data)["id"], 1)

    def test_retries_json_rpc_rate_limit(self):
        for error in ({"code": 429, "message": "busy"}, {"code": -32000, "message": "Too many requests"}):
            replies = [self.reply(error=error), self.reply(result="0x1")]
            with (
                self.subTest(error=error),
                patch("cycles.urllib.request.urlopen", side_effect=replies),
                patch("cycles.time.sleep") as sleep,
            ):
                self.assertEqual(cycles.Rpc(self.url).call("eth_chainId", []), "0x1")
                sleep.assert_called_once_with(5)

    def test_other_rpc_error_stops_immediately(self):
        error = {"code": -32602, "message": "Invalid params", "data": 429}
        with (
            patch("cycles.urllib.request.urlopen", return_value=self.reply(error=error)),
            patch("cycles.time.sleep") as sleep,
        ):
            with self.assertRaisesRegex(RuntimeError, "Invalid params"):
                cycles.Rpc(self.url).call("eth_chainId", [])
            sleep.assert_not_called()

    def test_http_429_retry_after(self):
        cases = (("120", 120), ("Thu, 01 Jan 1970 00:02:00 GMT", 120), ("2", 5), ("invalid", 5))
        for header, delay in cases:
            limited = HTTPError(self.url, 429, "busy", {"Retry-After": header}, None)
            with (
                self.subTest(header=header),
                patch("cycles.urllib.request.urlopen", side_effect=[limited, self.reply(result="0x1")]),
                patch("cycles.time.time", return_value=0),
                patch("cycles.time.sleep") as sleep,
            ):
                self.assertEqual(cycles.Rpc(self.url).call("eth_chainId", []), "0x1")
                sleep.assert_called_once_with(delay)


class MulticallCacheTest(unittest.TestCase):
    def test_truncated_payload_is_rejected_before_caching(self):
        block_hash = "0x" + "a" * 64
        calls = [(cycles.SUSHISWAP_FACTORY, cycles.ALL_PAIRS_LENGTH)]
        short = "0x" + "".join(cycles.word(n) for n in (32, 1, 32, 1, 64, 64, 4843))
        rpc = cycles.Rpc(RpcTest.url)
        with tempfile.TemporaryDirectory() as directory, rpc.evidence(Path(directory) / "test.sqlite3", False):
            with patch("cycles.urllib.request.urlopen", return_value=RpcTest.reply(result=short)):
                with self.assertRaisesRegex(ValueError, "Truncated Multicall3 reply"):
                    rpc.eth_calls(calls, block_hash)
            self.assertEqual(rpc.db.execute("SELECT count(*) FROM replies").fetchone()[0], 0)

    def test_replays_only_matching_block_hash_and_calldata(self):
        block_a, block_b = ("0x" + digit * 64 for digit in ("a", "b"))
        calls = [(WETH, cycles.SYMBOL)]
        other_calls = [(A, cycles.SYMBOL)]

        def reply(value):
            raw = "0x" + "".join(cycles.word(x) for x in (32, 1, 32, 1, 64, 32, value))
            return RpcTest.reply(id=value, result=raw)

        with tempfile.TemporaryDirectory() as directory, patch("cycles.time.sleep") as pause:
            path = Path(directory) / "test.sqlite3"
            rpc = cycles.Rpc(RpcTest.url)
            with rpc.evidence(path, False), patch("cycles.urllib.request.urlopen",
                                                   side_effect=[reply(1), reply(2), reply(3)]) as request:
                self.assertEqual(rpc.eth_calls(calls, block_a), ["0x" + cycles.word(1)])
                self.assertEqual(json.loads(request.call_args.args[0].data)["params"],
                                 [{"to": cycles.MULTICALL3, "data": cycles.encode_aggregate3(calls)},
                                  {"blockHash": block_a}])
                self.assertEqual(rpc.eth_calls(calls, block_b), ["0x" + cycles.word(2)])
                self.assertEqual(rpc.eth_calls(other_calls, block_a), ["0x" + cycles.word(3)])
                self.assertEqual(rpc.eth_calls(calls, block_a), ["0x" + cycles.word(1)])
            replay = cycles.Rpc("unused")
            with replay.evidence(path, True), patch("cycles.urllib.request.urlopen") as network:
                self.assertEqual(replay.eth_calls(calls, block_a), ["0x" + cycles.word(1)])
                with self.assertRaisesRegex(RuntimeError, "missing saved reply"):
                    replay.eth_calls(other_calls, block_b)
                network.assert_not_called()
            self.assertEqual(pause.call_count, 3)

    def test_search_replays_header_and_raw_batches_without_a_node(self):
        # A factory with no pairs still yields one real Multicall reply.
        empty_factory = "0x" + "".join(cycles.word(n) for n in (32, 1, 32, 1, 64, 32, 0))
        with tempfile.TemporaryDirectory() as directory, patch("cycles.DATA", Path(directory)):
            path = Path(directory)
            online_args = ["cycles.py", "--block", "123", "--save", str(path / "online.json")]
            offline_args = ["cycles.py", "--offline", "--block", "123", "--save", str(path / "offline.json")]
            online_output, offline_output = io.StringIO(), io.StringIO()
            with (
                patch("sys.argv", online_args), patch("cycles.time.sleep"),
                patch("cycles.urllib.request.urlopen", side_effect=[
                    RpcTest.reply(result=ReserveReadTest.HEADER), RpcTest.reply(id=2, result=empty_factory),
                ]),
                redirect_stdout(online_output), redirect_stderr(io.StringIO()),
            ):
                cycles.main()
            with patch("sys.argv", offline_args), patch("cycles.urllib.request.urlopen") as network:
                with redirect_stdout(offline_output), redirect_stderr(io.StringIO()):
                    cycles.main()
                self.assertEqual(online_output.getvalue(), offline_output.getvalue())
                self.assertEqual((path / "online.json").read_bytes(), (path / "offline.json").read_bytes())
                db_path = path / "search-123.sqlite3"
                with closing(sqlite3.connect(db_path)) as db:
                    header, = db.execute("SELECT reply FROM replies WHERE method='eth_getBlockByNumber'").fetchone()
                    self.assertEqual(json.loads(header)["result"], ReserveReadTest.HEADER)
                    params, request_id, raw = db.execute(
                        "SELECT params, request_id, reply FROM replies WHERE method='eth_call'"
                    ).fetchone()
                    self.assertEqual(json.loads(params)[-1], {"blockHash": ReserveReadTest.HEADER["hash"]})
                    self.assertEqual(json.loads(raw), {"jsonrpc": "2.0", "id": request_id, "result": empty_factory})
                    with db:
                        db.execute("UPDATE replies SET request_id=999 WHERE method='eth_call'")
                with self.assertRaisesRegex(RuntimeError, "ID"):
                    cycles.main()
                network.assert_not_called()


class ReserveReadTest(unittest.TestCase):
    HEADER = {"number": "0x7b", "timestamp": "0x2", "baseFeePerGas": "0x1", "hash": "0x" + "12" * 32}

    def test_incomplete_discovery_cannot_report_a_complete_census(self):
        one = "0x" + cycles.word(1)
        zero = "0x" + cycles.word(0)
        sides = ["0x" + cycles.word(A), "0x" + cycles.word(WETH)]
        stages = [
            ("allPairsLength", 0, [None]),
            ("allPairs", 1, [None]),
            ("allPairs", 1, [zero]),
            ("token0", 2, [None, sides[1]]),
            ("token1", 2, [sides[0], None]),
            ("token1", 2, [sides[0], zero]),
            ("identical token0 and token1", 2, [sides[0], sides[0]]),
            ("token1", 2, [sides[0], "0x01"]),
            ("getPair", 3, [None]),
            ("getPair", 3, ["0x" + cycles.word(2**160)]),
        ]
        rpc = cycles.Rpc("unused")
        for getter, batch, replacement in stages:
            with self.subTest(getter=getter, replacement=replacement):
                replies = [[one], [one], sides, [zero], [None]]
                replies[batch] = replacement
                with (
                    patch.object(rpc, "eth_calls", side_effect=replies),
                    self.assertRaisesRegex(RuntimeError, getter),
                ):
                    cycles.read_pools(rpc, self.HEADER["hash"])

        # The Uniswap call succeeded and returned the zero address. The one
        # SushiSwap pool remains in the census despite its failed reserve read.
        with patch.object(rpc, "eth_calls", side_effect=[[one], [one], sides, [zero], [None]]):
            count, listed = cycles.read_pools(rpc, self.HEADER["hash"])
        self.assertEqual(count, 1)
        self.assertEqual([p["address"] for p in listed], [cycles.decode_address(one)])
        self.assertIsNone(listed[0]["r0"])

    def test_failed_price_read_preserves_other_routes(self):
        # Four Sushi pairs: a profitable triangle and an empty USDC/WETH pool.
        # The fifth pool, the Uniswap price reference, fails getReserves().
        def words(*values):
            return "0x" + "".join(cycles.word(v) for v in values)

        pairs = [words(i) for i in range(1, 5)]
        sides = [A, WETH, A, B, B, WETH, cycles.USDC, WETH]
        responses = [
            [words(4)],
            pairs,
            [words(token) for token in sides],
            [words(0), words(0), words(0), words(5)],
            [
                words(200 * ETH, 100 * ETH, 1),
                words(100 * ETH, 200 * ETH, 1),
                words(100 * ETH, 100 * ETH, 1),
                words(0, 0, 0),
                None,
            ],
            [None, None],  # symbol calls for the two rankings
            [None, None],
        ]
        with tempfile.TemporaryDirectory() as directory:
            saved = Path(directory) / "candidates.json"
            args = ["cycles.py", "--block", "123", "--save", str(saved)]
            output = io.StringIO()
            with patch("cycles.Rpc") as rpc, patch("sys.argv", args), redirect_stdout(output), redirect_stderr(io.StringIO()):
                rpc.return_value.call.return_value = self.HEADER
                rpc.return_value.eth_calls.side_effect = responses
                cycles.main()
            candidate = json.loads(saved.read_text())
        self.assertEqual(candidate["block"], 123)
        self.assertEqual(candidate["first"], [cycles.decode_address(pairs[0])])
        self.assertEqual(candidate["third"], [cycles.decode_address(pairs[2])])
        self.assertGreater(int(candidate["predicted"][0]), 0)
        report = output.getvalue()
        self.assertIn("USDC/WETH price unavailable", report)
        self.assertRegex(report, r"failed reserve reads\s+1\b")
        self.assertRegex(report, r"with an empty reserve\s+1\b")
        self.assertRegex(report, r"with positive reserves\s+3\b")
        self.assertIn("profit WETH", report)

    def test_empty_price_pool_with_no_other_cycles(self):
        reference = pool("0x01", cycles.USDC, WETH, 10, 0, venue="Uniswap V2")
        output = io.StringIO()
        with (
            patch("cycles.Rpc") as rpc,
            patch("sys.argv", ["cycles.py", "--block", "123"]),
            patch("cycles.read_pools", return_value=(1, [reference])),
            redirect_stdout(output), redirect_stderr(io.StringIO()),
        ):
            rpc.return_value.call.return_value = self.HEADER
            cycles.main()
        self.assertIn("USDC/WETH price unavailable", output.getvalue())
        self.assertRegex(output.getvalue(), r"failed reserve reads\s+0\b")
        self.assertRegex(output.getvalue(), r"with an empty reserve\s+1\b")


class CandidatesTest(unittest.TestCase):
    def test_only_three_hop_gains_after_gas_are_saved_largest_first(self):
        def row(hops, net, name):
            pools = [{"address": f"0x{name}{i}"} for i in range(hops)]
            return {"pools": pools, "tokens": [WETH, A, B][:hops], "input": 7, "profit": net + 1, "net": net}

        saved = candidates([row(3, 5, "a"), row(2, 99, "b"), row(3, -1, "c"), row(3, 50, "d")], 123)
        self.assertEqual(saved["block"], 123)
        self.assertEqual(saved["first"], ["0xd0", "0xa0"])
        self.assertEqual(saved["third"], ["0xd2", "0xa2"])
        self.assertEqual(saved["tokenA"], [A, A])
        self.assertEqual(saved["predicted"], ["51", "6"])


if __name__ == "__main__":
    unittest.main()
