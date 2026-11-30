"""Hand-made swaps, receipts, block headers and candles. No public data needed."""

import io
import json
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stdout
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import footprints as fp
import public_data as public


V2, V3_USDC, V3_USDT = public.POOLS
SENDER = "0x" + "ab" * 20
RECIPIENT = "0x" + "cd" * 20
HASH = "0x" + "11" * 32
HEADER = {"number": "0x7", "hash": HASH, "baseFeePerGas": "0x64", "timestamp": "0x64",
          "miner": RECIPIENT, "extraData": "0x54657374"}


def swap_log(pool=V2, amounts=None, block=7, tx_index=2, log_index=10):
    if amounts is None:
        amounts = (200 * fp.MICRO, 0, 0, fp.WEI)
    return {
        "address": pool.address,
        "topics": [pool.topic, "0x" + "00" * 32, "0x" + "00" * 32],
        "data": "0x" + "".join((value % 2**256).to_bytes(32, "big").hex() for value in amounts),
        "blockNumber": hex(block), "blockHash": HASH, "transactionIndex": hex(tx_index),
        "transactionHash": f"0x{block * 1000 + tx_index:064x}", "logIndex": hex(log_index),
        "removed": False,
    }


def receipt(log, rate=1, others=()):
    return {
        "transactionHash": log["transactionHash"], "transactionIndex": log["transactionIndex"],
        "blockHash": HASH, "from": SENDER, "status": "0x1",
        "effectiveGasPrice": hex(100 + rate), "gasUsed": hex(99_999), "logs": [*others, log],
    }


def side_event(address, topic):
    return {"topics": [topic] if topic else [], "address": address, "logIndex": "0x1"}


def candle(second, price, trades=1):
    return [second * 1000, price, price, price, price, "1", second * 1000 + 999, "1", trades]


class FilterTest(unittest.TestCase):
    def test_swap_signs_and_token_order(self):
        expected = (fp.WEI, -200 * fp.MICRO)
        cases = ((V2, (200 * fp.MICRO, 0, 0, fp.WEI)),
                 (V3_USDC, (200 * fp.MICRO, -fp.WEI, 24, 4, -1)),
                 (V3_USDT, (-fp.WEI, 200 * fp.MICRO, 24, 4, 1)))
        for pool, amounts in cases:
            with self.subTest(pool=pool):
                swap = fp.decode_swap(swap_log(pool, amounts))
                self.assertEqual((swap.weth, swap.quote), expected)
                self.assertTrue(swap.buys_weth)

    def test_order_is_per_block_pool_and_direction(self):
        buy = fp.decode_swap(swap_log())
        sell = fp.decode_swap(swap_log(V2, (0, fp.WEI, 200 * fp.MICRO, 0), tx_index=33, log_index=99))
        later_buy = replace(buy, log_index=100, tx_index=35)
        other_pool = replace(later_buy, pool=V3_USDT, log_index=101)
        next_block = replace(later_buy, block=8, log_index=0)
        rows = [later_buy, next_block, sell, other_pool, buy]
        self.assertEqual(fp.first_swaps(rows), [buy, sell, other_pool, next_block])
        self.assertTrue(sell.tx_index >= 3)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            fp.first_swaps([buy, buy])

    def test_failed_first_buy_never_promotes_later_buy(self):
        early = swap_log()
        later = swap_log(tx_index=3, log_index=11)
        first = fp.first_swaps([fp.decode_swap(later), fp.decode_swap(early)])
        receipts = {early["transactionHash"]: receipt(early, rate=0),
                    later["transactionHash"]: receipt(later, rate=9)}
        passed, rejected = fp.select(first, {7: HEADER}, receipts, {"USDC"})
        self.assertEqual(passed, [])
        self.assertEqual(rejected, {"zero priority fee": 1})

    def test_same_token_repayment_leaves_first_weth_trade_available(self):
        cases = (
            ((1004, 0, 1000, 0), (0, -4), (200 * fp.MICRO, 0, 0, fp.WEI)),
            ((0, 1004, 0, 1000), (-4, 0), (0, fp.WEI, 200 * fp.MICRO, 0)),
        )
        for repayment, net, trade in cases:
            with self.subTest(net=net):
                early = swap_log(V2, repayment, tx_index=2, log_index=10)
                later = swap_log(V2, trade, tx_index=3, log_index=11)
                swap = fp.decode_swap(early)
                self.assertEqual((swap.weth, swap.quote), net)
                first = fp.first_swaps([swap, fp.decode_swap(later)])
                receipts = {log["transactionHash"]: receipt(log) for log in (early, later)}
                passed, _ = fp.select(first, {7: HEADER}, receipts, {"USDC"})
                self.assertEqual([candidate.swap.tx_index for candidate in passed], [3])

    def test_two_swaps_in_one_receipt_even_outside_the_sample(self):
        log = swap_log()
        for topic in (fp.V2_SWAP, fp.V3_SWAP, fp.V4_SWAP):
            with self.subTest(topic=topic):
                extra = side_event(RECIPIENT, topic)
                self.assertEqual(fp.single_swap(fp.decode_swap(log), [log, extra]), "multiple swaps")
        second = dict(log, logIndex="0xb")
        self.assertEqual(fp.single_swap(fp.decode_swap(log), [log, second]), "multiple swaps")

    def test_only_expected_emitters_can_supply_auxiliary_events(self):
        log = swap_log()
        swap = fp.decode_swap(log)
        auxiliary = [side_event(V2.address, fp.SYNC), side_event(public.WETH, fp.WITHDRAWAL),
                     side_event(public.WETH, fp.DEPOSIT), side_event(public.WETH, fp.APPROVAL),
                     side_event(public.QUOTES["USDC"], fp.TRANSFER)]
        self.assertEqual(fp.single_swap(swap, [*auxiliary, log]), "single swap")
        for extra in (side_event(RECIPIENT, fp.TRANSFER), side_event(V2.address, None),
                      side_event(public.WETH, "0xfeed"), side_event(RECIPIENT, fp.SYNC)):
            self.assertEqual(fp.single_swap(swap, [log, extra]), "unclassified receipt")
        with self.assertRaisesRegex(ValueError, "lacks"):
            fp.single_swap(swap, auxiliary)

    def test_receipt_fee_sender_market_and_identity(self):
        log = swap_log()
        swap = fp.decode_swap(log)
        receipts = {swap.tx: receipt(log, rate=3)}
        passed, rejected = fp.select([swap], {7: HEADER}, receipts, {"USDC"})
        self.assertEqual(rejected, {})
        self.assertEqual((passed[0].sender, passed[0].tip), (SENDER, 299_997))
        passed, rejected = fp.select([swap], {7: HEADER}, receipts, {"USDT"})
        self.assertEqual(passed, [])
        self.assertEqual(rejected, {"unconfirmed Binance market": 1})
        for field in ("blockHash", "transactionHash", "transactionIndex", "status"):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "mismatch"):
                fp.select([swap], {7: HEADER}, {swap.tx: dict(receipt(log), **{field: "0x0"})}, {"USDC"})

    def test_ambiguous_direction_fails_before_filtering(self):
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            fp.decode_swap(swap_log(V2, (40, 20, 0, 0)))


class MarkoutTest(unittest.TestCase):
    def test_buys_and_sells_keep_opposite_signs_at_all_horizons(self):
        buy = fp.decode_swap(swap_log())
        sell = replace(buy, pool=V3_USDT, weth=-fp.WEI, quote=200 * fp.MICRO)
        usdc = {100 + offset: (199 + offset) * public.PRICE_UNIT for offset in fp.HORIZONS}
        usdt = {100 + offset: (201 + offset) * public.PRICE_UNIT for offset in fp.HORIZONS}
        prices = {"USDC": usdc, "USDT": usdt}
        self.assertEqual(list(fp.at_horizons(buy, 100, prices).values()),
                         [amount * fp.MARK_UNIT for amount in (-1, 0, 1, 4, 9)])
        self.assertEqual(list(fp.at_horizons(sell, 100, prices).values()),
                         [amount * fp.MARK_UNIT for amount in (-1, -2, -3, -6, -11)])

    def test_missing_second_stays_missing(self):
        buy = fp.decode_swap(swap_log())
        marks = fp.at_horizons(buy, 100, {"USDC": {101: 201 * public.PRICE_UNIT}})
        self.assertEqual(marks, {0: None, 1: fp.MARK_UNIT, 2: None, 5: None, 10: None})

    def test_combined_mark_uses_the_price_of_each_quote_currency(self):
        buy = replace(fp.decode_swap(swap_log()), quote=-100 * fp.MICRO)
        sell = replace(buy, pool=V3_USDT, weth=-fp.WEI, quote=200 * fp.MICRO)
        prices = {quote: dict.fromkeys((100 + offset for offset in fp.HORIZONS), rate * public.PRICE_UNIT)
                  for quote, rate in (("USDC", 200), ("USDT", 400))}
        marks = {swap: fp.at_horizons(swap, 100, prices) for swap in (buy, sell)}
        self.assertEqual(marks[buy][0], 100 * fp.MARK_UNIT)
        self.assertEqual(marks[sell][0], -200 * fp.MARK_UNIT)
        self.assertEqual(fp.combined_curve([buy, sell], marks, prices, {7: HEADER}),
                         dict.fromkeys(fp.HORIZONS, 0))

    def test_negative_combined_mark_rounds_down_to_wei(self):
        buy = replace(fp.decode_swap(swap_log()), quote=-4 * fp.MICRO)
        prices = {"USDC": {100 + offset: 3 * public.PRICE_UNIT for offset in fp.HORIZONS}}
        marks = {buy: fp.at_horizons(buy, 100, prices)}
        # The buy loses one USDC, or one third of an ETH.
        self.assertEqual(fp.combined_curve([buy], marks, prices, {7: HEADER}),
                         dict.fromkeys(fp.HORIZONS, -333_333_333_333_333_334))

    def test_pool_and_combined_curves_use_only_fully_priced_swaps(self):
        buy = fp.decode_swap(swap_log())
        partial = fp.decode_swap(swap_log(block=8))
        headers = {7: HEADER, 8: dict(HEADER, timestamp=hex(200))}
        seconds = [100 + offset for offset in fp.HORIZONS] + [200]
        prices = {"USDC": dict.fromkeys(seconds, 250 * public.PRICE_UNIT)}
        swaps = [buy, partial]
        candidates = [fp.Candidate(swap, SENDER, 99_999, 1) for swap in swaps]
        marks = {swap: fp.at_horizons(swap, fp.timestamp(headers[swap.block]), prices) for swap in swaps}
        output = io.StringIO()
        with redirect_stdout(output):
            fp.report_pools(swaps, candidates, dict.fromkeys(public.POOLS, 0), marks,
                            {"USDC"}, prices, headers)
        for label, cell in ((V2.name, "+50.00 (+2500.00)"), ("All pools (WETH)", "+0.20000 (+2000.00)")):
            self.assertIn(f"{label} | 1/2 | " + " | ".join([cell] * len(fp.HORIZONS)),
                          output.getvalue().splitlines())

    def test_one_wei_and_eight_decimal_price_are_preserved(self):
        dust = replace(fp.decode_swap(swap_log()), weth=-1, quote=0)
        price = public.price_ticks("100.1234567800")
        self.assertEqual(price, 10_012_345_678)
        self.assertEqual(fp.markout(dust, price), -price)
        self.assertEqual(fp.exact(-price, fp.MARK_UNIT), "-0.00000000000000010012345678")

    def test_asof_excludes_the_unfinished_second(self):
        window = public.Window(7, 7, True)
        rows = [candle(99, "199", 300), candle(100, "206", 7), candle(101, "206", 0)]
        with patch.object(window, "cached", return_value=rows):
            prices, trades = window.prices("ETHUSDC", 100, 100, 2)
        self.assertEqual(prices, {100: 199 * public.PRICE_UNIT, 101: 206 * public.PRICE_UNIT,
                                  102: 206 * public.PRICE_UNIT})
        self.assertEqual(trades, 7)

    def test_live_fetch_waits_for_the_last_requested_candle_to_close(self):
        window = public.Window(7, 7, False)
        rows = [candle(second, "200") for second in range(99, 110)]
        with tempfile.TemporaryDirectory() as temp, patch("time.time", return_value=104), \
             patch("time.sleep") as sleep, patch.object(public, "request_json", return_value=rows):
            window.directory = Path(temp)
            prices, _ = window.prices("ETHUSDC", 100, 100, 10)
        sleep.assert_called_once_with(6)
        self.assertIn(110, prices)

    def test_missing_page_preserves_earlier_prices_and_listing_evidence(self):
        window = public.Window(7, 7, True)
        pages = [[candle(99, "200"), candle(100, "201", 4)], public.Unavailable("missing page")]
        with patch.object(window, "cached", side_effect=pages), redirect_stdout(io.StringIO()):
            prices, trades = window.prices("ETHUSDC", 100, 1100, 10)
        self.assertEqual((len(prices), trades), (2, 4))
        self.assertNotIn(1110, prices)

    def test_missing_first_page_preserves_later_prices_and_listing_evidence(self):
        window = public.Window(7, 7, True)
        with tempfile.TemporaryDirectory() as temp, redirect_stdout(io.StringIO()):
            window.directory = Path(temp)
            for low, high in ((1099, 2098), (2099, 3098), (3099, 3697)):
                rows = [candle(second, "200", 4 if second < 1793 else 3)
                        for second in range(low, high + 1)]
                public.write_json(window.directory / f"ETHUSDC-{low}-{high}.json", rows)
            prices, trades = window.prices("ETHUSDC", 100, 3688, 10)
        self.assertEqual((len(prices), trades), (2599, 8464))
        self.assertEqual(set(prices), set(range(1100, 3699)))


class InputsTest(unittest.TestCase):
    def test_unavailable_pool_state_retries_same_canonical_hash(self):
        words = (32, 1, 32, 1, 64, 32, 18)
        reply = {"id": 0, "result": "0x" + "".join(public.word(word) for word in words)}
        with patch.object(public, "request_json", side_effect=[public.Unavailable("HTTP 403"), reply]) as request:
            self.assertEqual(public.multicall_words([(public.WETH, "313ce567")], HASH), [18])
        primary, fallback = (call.args for call in request.call_args_list)
        self.assertEqual((primary[0], fallback[0]), (public.RPC, "https://eth.drpc.org"))
        self.assertEqual(primary[1], fallback[1])
        self.assertEqual(primary[1]["method"], "eth_call")
        self.assertEqual(primary[1]["params"][1], {"blockHash": HASH, "requireCanonical": True})

    def test_http_429_backoff_honors_retry_after(self):
        error = urllib.error.HTTPError(public.RPC, 429, "rate limit", {"Retry-After": "9"}, None)
        with patch("urllib.request.urlopen", side_effect=[error, io.BytesIO(b"[42]")]), \
             patch("time.sleep") as sleep:
            self.assertEqual(public.request_json(public.KLINES), [42])
        sleep.assert_called_once_with(9)

    def test_batch_response_order_is_not_request_order(self):
        replies = [{"id": 1, "result": "second"}, {"id": 0, "result": "first"}]
        with patch.object(public, "request_json", return_value=replies):
            self.assertEqual(public.rpc_batch("eth_getBlockByNumber", [[], []]), ["first", "second"])

    def test_beacon_proposer_requires_matching_execution_hash(self):
        window = public.Window(7, 7, False)
        response = {"execution_optimistic": False, "data": {"message": {
            "slot": "5", "proposer_index": "123",
            "body": {"execution_payload_header": {"block_hash": "other hash"}},
        }}}
        with tempfile.TemporaryDirectory() as temp, patch.object(public, "request_json", return_value=response):
            window.directory = Path(temp)
            public.write_json(window.directory / "beacon-clock.json", [40, 12])
            with self.assertRaisesRegex(ValueError, "does not match"):
                window.proposers({7: HEADER})

    def test_missing_beacon_record_preserves_later_cached_proposer(self):
        window = public.Window(7, 8, True)
        next_hash = "0x" + "22" * 32
        headers = {7: HEADER, 8: dict(HEADER, number="0x8", hash=next_hash, timestamp="0x70")}
        with tempfile.TemporaryDirectory() as temp, redirect_stdout(io.StringIO()):
            window.directory = Path(temp)
            public.write_json(window.directory / "beacon-clock.json", [40, 12])
            public.write_json(window.directory / f"proposers/{next_hash}.json", 77)
            self.assertEqual(window.proposers(headers), {8: 77})

    def test_offline_report_has_all_volume_but_one_passing_transaction(self):
        with tempfile.TemporaryDirectory() as temp, patch("urllib.request.urlopen", side_effect=AssertionError):
            window = public.Window(7, 7, True)
            window.directory = Path(temp)
            buy = swap_log()
            late = swap_log(tx_index=30, log_index=12)
            sell = swap_log(V2, (0, fp.WEI, 200 * fp.MICRO, 0), tx_index=26, log_index=11)
            public.write_json(window.directory / "swaps-7-7.json", [late, sell, buy])
            public.write_json(window.directory / "eth_getBlockByNumber/7.json", HEADER)
            for log, rate in ((buy, 0), (sell, 3)):
                name = f"eth_getTransactionReceipt/{log['transactionHash']}.json"
                public.write_json(window.directory / name, receipt(log, rate))
            state = [18, 6, 6]
            for pool in public.POOLS:
                addresses = [int(public.WETH, 16), int(public.QUOTES[pool.quote], 16)]
                state.extend([int(pool.address, 16), *sorted(addresses), 1000 * fp.WEI])
            public.write_json(window.directory / f"pool-state-{HASH}.json", state)
            for symbol in ("ETHUSDC", "ETHUSDT"):
                rows = [candle(second, "201") for second in range(99, 110)]
                public.write_json(window.directory / f"{symbol}-99-109.json", rows)
            public.write_json(window.directory / "beacon-clock.json", [40, 12])
            public.write_json(window.directory / f"proposers/{HASH}.json", 123)
            output = io.StringIO()
            with redirect_stdout(output):
                fp.run(window)
            self.assertIn("1/3 | 1.0000/3.0000 | 33.3%", output.getvalue())
            self.assertIn("passing | 1 | 1 | 0 | 0", output.getvalue())
            rows = json.loads((window.directory / "candidates.json").read_text())
            self.assertEqual(len(rows), 1)
            self.assertEqual((rows[0]["sender"], rows[0]["proposer_index"]), (SENDER, 123))
            self.assertEqual(rows[0]["priority_wei"], 299_997)
            self.assertEqual(rows[0]["markout_quote"], {str(offset): "-1" for offset in fp.HORIZONS})
            self.assertEqual(rows[0]["binance_quote_per_eth"], {str(offset): "201" for offset in fp.HORIZONS})


if __name__ == "__main__":
    unittest.main()
