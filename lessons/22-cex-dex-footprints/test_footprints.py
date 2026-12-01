"""Hand-made swaps, receipts, block headers and candles. No public data needed."""

import io
import json
import tempfile
import unittest
from urllib.parse import parse_qs, urlsplit
from contextlib import redirect_stdout
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from evidence import MissingEvidence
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
        "blockHash": log["blockHash"], "blockNumber": log["blockNumber"], "from": SENDER, "status": "0x1",
        "effectiveGasPrice": hex(100 + rate), "gasUsed": hex(99_999), "logs": [*others, log],
    }


def side_event(address, topic):
    return {"topics": [topic] if topic else [], "address": address, "logIndex": "0x1"}


def candle(second, price, trades=1):
    return [second * 1000, price, price, price, price, "1", second * 1000 + 999, "1", trades]


def pool_state_reply():
    values = [18, 6, 6]
    for pool in public.POOLS:
        addresses = [int(public.WETH, 16), int(public.QUOTES[pool.quote], 16)]
        values.extend([int(pool.address, 16), *sorted(addresses), 1000 * fp.WEI])
    heads = [32 * len(values) + 128 * index for index in range(len(values))]
    payloads = [word for value in values for word in (1, 64, 32, value)]
    return "0x" + "".join(public.word(word) for word in [32, len(values), *heads, *payloads])


def block_fixture(receipts):
    indexed = {int(row["transactionIndex"], 16): row for row in receipts}
    hashes = [f"0x{7000 + index:064x}" for index in range(max(indexed, default=-1) + 1)]
    rows = [
        indexed.get(index, {"transactionHash": tx, "transactionIndex": hex(index),
                            "blockHash": HASH, "blockNumber": "0x7", "logs": []})
        for index, tx in enumerate(hashes)
    ]
    return dict(HEADER, transactions=hashes), rows


def beacon_reply(header=HEADER):
    return {
        "execution_optimistic": False, "finalized": True,
        "data": {"message": {
            "slot": str((int(header["timestamp"], 16) - 40) // 12), "proposer_index": "123",
            "body": {"execution_payload_header": {
                "block_number": str(int(header["number"], 16)), "block_hash": header["hash"],
            }},
        }},
    }


def http_reply(value):
    response = io.BytesIO(json.dumps(value, indent=2).encode())
    response.status, response.headers = 200, {}
    return response


class AuditTest(unittest.TestCase):
    def test_omitted_earlier_swap_stops_report(self):
        early = swap_log(tx_index=2, log_index=10)
        late = swap_log(tx_index=3, log_index=11)
        early_receipt = receipt(early, rate=0)
        header, full = block_fixture([early_receipt, receipt(late, rate=9)])
        window = public.Window(7, 7, True)
        partial = [row for row in full if row["transactionHash"] != early["transactionHash"]]
        for batch in (full, partial):
            with self.subTest(batch_size=len(batch)), patch.object(
                window, "rpc_batch", side_effect=[[batch], [early_receipt]]
            ), self.assertRaisesRegex(ValueError, "scan and receipts disagree"):
                fp.verified_receipts(window, {7: header}, [late])
        with patch.object(window, "rpc_batch", return_value=[full]), redirect_stdout(io.StringIO()):
            verified = fp.verified_receipts(window, {7: header}, [late, early])
        first = fp.first_swaps([fp.decode_swap(late), fp.decode_swap(early)])
        passed, rejected = fp.select(first, {7: header}, verified, {"USDC"})
        self.assertEqual(passed, [])
        self.assertEqual(rejected, {"zero priority fee": 1})

    def test_removed_receipt_log_stops_selection(self):
        row = swap_log()
        swap = fp.decode_swap(row)
        auxiliary = dict(side_event(V2.address, fp.SYNC), removed=True)
        for location, record in (("swap", receipt(dict(row, removed=True))),
                                 ("auxiliary", receipt(row, others=[auxiliary]))):
            with self.subTest(location=location), self.assertRaisesRegex(ValueError, "removed"):
                fp.select([swap], {7: HEADER}, {swap.tx: record}, {"USDC"})

    def test_block_receipts_require_the_pinned_transaction_list(self):
        row = receipt(swap_log(tx_index=0))
        tx = row["transactionHash"]
        header = dict(HEADER, transactions=[tx])
        window = public.Window(7, 7, True)
        for field in ("blockHash", "blockNumber", "transactionHash", "transactionIndex"):
            with self.subTest(field=field), patch.object(
                window, "rpc_batch", return_value=[[dict(row, **{field: "0xff"})]]
            ), self.assertRaisesRegex(ValueError, "pinned block"):
                window.block_receipts(header)
        with patch.object(window, "rpc_batch", return_value=[[row, row]]), self.assertRaisesRegex(
            ValueError, "duplicate receipt"
        ):
            window.block_receipts(header)
        with patch.object(window, "rpc_batch", side_effect=[[[]], [row]]) as rpc:
            self.assertEqual(window.block_receipts(header), {tx: row})
        self.assertEqual(rpc.call_args.args, ("eth_getTransactionReceipt", [[tx]]))

    def test_missing_block_receipts_do_not_trigger_unbounded_fallback(self):
        header, _ = block_fixture([receipt(swap_log(tx_index=4))])
        window = public.Window(7, 7, False)
        with patch.object(window, "rpc_batch", side_effect=public.Unavailable("HTTP 429")) as rpc:
            with self.assertRaisesRegex(public.Unavailable, "429"):
                window.block_receipts(header)
            rpc.assert_called_once_with("eth_getBlockReceipts", [["0x7"]])


class FilterTest(unittest.TestCase):
    def test_small_positive_share_differs_from_zero(self):
        for part, expected in ((0, "0.0%"), (1, "<0.1%"), (9, "<0.1%"), (10, "0.1%")):
            with self.subTest(part=part):
                self.assertEqual(fp.percent(part, 10_000), expected)
        self.assertEqual(fp.percent(0, 0), "n/a")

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

    def test_v2_repayment_in_both_tokens_counts_toward_turnover_only(self):
        repayment = fp.decode_swap(swap_log(V2, (1004, 1, 1000, 0)))
        self.assertEqual((repayment.weth, repayment.quote), (-1, -4))
        self.assertIsNone(repayment.buys_weth)
        sale_log = swap_log(V2, (0, 2, 1, 0), tx_index=3, log_index=11)
        sale = fp.decode_swap(sale_log)
        swaps = [repayment, sale]
        first = fp.first_swaps(swaps)
        self.assertEqual(first, [sale])
        passed, _ = fp.select(first, {7: HEADER}, {sale.tx: receipt(sale_log)}, {"USDC"})
        output = io.StringIO()
        with redirect_stdout(output):
            fp.report_pools(swaps, passed, dict.fromkeys(public.POOLS, 0),
                            {sale: dict.fromkeys(fp.HORIZONS)}, {"USDC"}, {}, {7: HEADER})
        # Both logs count. The passing sale contributes 2 of the 3 wei of turnover.
        self.assertIn("1/2 | 0.0000/0.0000 | 66.7%", output.getvalue())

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

    def test_v2_without_output_fails_before_filtering(self):
        with self.assertRaisesRegex(ValueError, "expected an output"):
            fp.decode_swap(swap_log(V2, (40, 20, 0, 0)))


class MarkoutTest(unittest.TestCase):
    def test_swap_mark_excludes_separate_token_payment(self):
        log = swap_log()
        swap = fp.decode_swap(log)
        usdc = public.QUOTES["USDC"]
        fee = {"address": usdc, "topics": [fp.TRANSFER, "0x" + public.word(SENDER),
                                           "0x" + public.word(RECIPIENT)],
               "logIndex": "0x1", "data": "0x" + public.word(2 * fp.MICRO)}
        passed, _ = fp.select([swap], {7: HEADER}, {swap.tx: receipt(log, others=[fee])}, {"USDC"})
        self.assertEqual([trade.swap for trade in passed], [swap])
        mark = fp.markout(swap, 201 * public.PRICE_UNIT)
        self.assertEqual(mark, fp.MARK_UNIT)
        payment = int(fee["data"], 16) * (fp.MARK_UNIT // fp.MICRO)
        self.assertEqual(mark - payment, -fp.MARK_UNIT)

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
        with patch.object(window.evidence, "request_json", return_value=rows):
            prices, trades = window.prices("ETHUSDC", 100, 100, 2)
        self.assertEqual(prices, {100: 199 * public.PRICE_UNIT, 101: 206 * public.PRICE_UNIT,
                                  102: 206 * public.PRICE_UNIT})
        self.assertEqual(trades, 7)

    def test_live_fetch_waits_for_the_last_requested_candle_to_close(self):
        window = public.Window(7, 7, False)
        rows = [candle(second, "200") for second in range(99, 110)]
        with patch("time.time", return_value=104), patch("time.sleep") as sleep, \
             patch.object(window.evidence, "request_json", return_value=rows):
            prices, _ = window.prices("ETHUSDC", 100, 100, 10)
        sleep.assert_called_once_with(6)
        self.assertIn(110, prices)

    def test_missing_page_preserves_earlier_prices_and_listing_evidence(self):
        window = public.Window(7, 7, True)
        pages = [[candle(99, "200"), candle(100, "201", 4)], public.Unavailable("missing page")]
        with patch.object(window.evidence, "request_json", side_effect=pages), redirect_stdout(io.StringIO()):
            prices, trades = window.prices("ETHUSDC", 100, 1100, 10)
        self.assertEqual((len(prices), trades), (2, 4))
        self.assertNotIn(1110, prices)

    def test_missing_first_page_preserves_later_prices_and_listing_evidence(self):
        window = public.Window(7, 7, True)
        pages = [public.Unavailable("HTTP 404")]
        for low, high in ((1099, 2098), (2099, 3098), (3099, 3697)):
            pages.append([candle(second, "200", 4 if second < 1793 else 3)
                          for second in range(low, high + 1)])
        with patch.object(window.evidence, "request_json", side_effect=pages), redirect_stdout(io.StringIO()):
            prices, trades = window.prices("ETHUSDC", 100, 3688, 10)
        self.assertEqual((len(prices), trades), (2599, 8464))
        self.assertEqual(set(prices), set(range(1100, 3699)))


class Lesson6ComparisonTest(unittest.TestCase):
    def test_lookback_uses_candle_close_time(self):
        swap = fp.decode_swap(swap_log())
        window = public.Window(7, 7, True)
        for opened, expected in ((39, None), (40, fp.MICRO)):
            with self.subTest(opened=opened), patch.object(window.evidence, "request_json", return_value=[candle(opened, "199")]):
                prices, _ = window.prices("ETHUSDC", 40, 100, 0)
                self.assertEqual(fp.lesson6_pool_result(swap, prices, 100), expected)

    def test_historical_swap_uses_the_close_available_at_the_block(self):
        swap = fp.decode_swap(swap_log(V2, (0, 539_430_518_073_168_510, 888_963_584, 0),
                                       block=26527332, tx_index=171))
        second = 1_796_032_547
        header = dict(HEADER, number=hex(swap.block), timestamp=hex(second))
        market = {second: public.price_ticks("1648.23"), second + 1: public.price_ticks("1647.90")}
        output = io.StringIO()
        with redirect_stdout(output):
            fp.report_positions([swap], [swap], [], {swap.block: header}, {"USDC": market})
        self.assertIn("V2 pool losses (lesson 6 clock) | 0 | 0 | 0 | 0", output.getvalue())
        self.assertIn("V2 priced for lesson 6 comparison: 1/1", output.getvalue())
        self.assertEqual(fp.lesson6_pool_result(swap, market, second), 141_978)
        self.assertEqual(fp.lesson6_pool_result(swap, market, second + 1), -36_034)

    def test_price_precision_signed_floor_and_sixty_second_lookback(self):
        swap = fp.decode_swap(swap_log(V2, (200 * fp.MICRO, 0, 0, fp.WEI + 1)))
        market = {41: public.price_ticks("200.00000099"), 101: public.price_ticks("199")}
        self.assertEqual(fp.lesson6_pool_result(swap, market, 100), -1)
        self.assertEqual(fp.lesson6_pool_result(replace(swap, weth=fp.WEI), market, 100), 0)
        self.assertIsNone(fp.lesson6_pool_result(swap, {101: market[101]}, 100))


class InputsTest(unittest.TestCase):
    def test_default_window_requires_finalized_end_hash(self):
        window = public.Window(7, 7, True)
        wrong_hash = "0x" + "bb" * 32
        with patch("sys.argv", ["footprints.py", "--blocks", "1"]), \
             patch.object(fp, "latest_window", return_value=(window, wrong_hash)) as select_head, \
             patch.object(window, "headers", return_value={7: HEADER}), \
             patch.object(window, "check_finalized") as beacon, self.assertRaisesRegex(ValueError, "end hash"):
            fp.main()
        select_head.assert_called_once_with(1)
        beacon.assert_not_called()

    def test_default_selection_fetches_a_fresh_head_and_keeps_each_reply(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(public, "DATA", Path(temp)), \
             patch("evidence.open_request") as fetch:
            parsed = []
            for number in (7, 8):
                header = dict(HEADER, number=hex(number), hash=f"0x{number:064x}")
                fetch.return_value = http_reply({"id": 0, "result": header})
                window, end_hash = public.latest_window(1)
                self.assertEqual((window.first, window.last, end_hash), (number, number, header["hash"]))
                parsed.append(json.loads(fetch.call_args.args[0].data))
                fetch.side_effect = AssertionError("offline selection opened network")
                offline = public.Window(number, number, True)
                self.assertEqual(offline.selected_end_hash(), end_hash)
                fetch.side_effect = None
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual([row["params"] for row in parsed], [["finalized", False]] * 2)

    def test_replay_requires_recorded_requests_even_with_legacy_files(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(public, "DATA", Path(temp)), \
             patch("evidence.open_request", side_effect=AssertionError):
            window = public.Window(7, 7, True)
            public.write_json(window.directory / "eth_getBlockByNumber/7.json", dict(HEADER, transactions=[]))
            public.write_json(window.directory / "ETHUSDC-99-109.json", [])
            public.write_json(window.directory / f"proposers/{HASH}.json", 123)
            for read in (window.headers, lambda: window.prices("ETHUSDC", 100, 100, 10),
                         lambda: window.proposers({7: HEADER}), lambda: window.check_finalized(HEADER)):
                with self.subTest(read=read), self.assertRaises(MissingEvidence):
                    read()

    def test_candidate_block_must_be_an_ancestor_of_the_end_block(self):
        window = public.Window(7, 9, True)
        first = dict(HEADER, hash="0x" + "77" * 32, transactions=[])
        middle = dict(HEADER, number="0x8", parentHash=first["hash"], transactions=[])
        end = dict(HEADER, number="0x9", hash="0x" + "a9" * 32, parentHash="0xbad", transactions=[])
        with patch.object(window, "rpc_batch", return_value=[first, middle, end]):
            with self.assertRaisesRegex(ValueError, "parent"):
                window.headers()
            end["parentHash"] = middle["hash"]
            self.assertEqual(window.headers(), {7: first, 8: middle, 9: end})

    def test_unavailable_pool_state_retries_same_canonical_hash(self):
        window = public.Window(7, 7, False)
        words = (32, 1, 32, 1, 64, 32, 18)
        reply = {"id": 0, "result": "0x" + "".join(public.word(word) for word in words)}
        with patch.object(window.evidence, "request_json",
                          side_effect=[public.Unavailable("HTTP 403"), reply]) as request:
            self.assertEqual(public.multicall_words(window, [(public.WETH, "313ce567")], HASH), [18])
        primary, fallback = (call.args for call in request.call_args_list)
        self.assertEqual((primary[0], fallback[0]), (public.RPC, "https://eth.drpc.org"))
        self.assertEqual(primary[1], fallback[1])
        self.assertEqual(primary[1]["method"], "eth_call")
        self.assertEqual(primary[1]["params"][1], {"blockHash": HASH, "requireCanonical": True})

    def test_log_and_receipt_providers_selected_per_method_replay_offline(self):
        header, receipts = block_fixture([receipt(swap_log(tx_index=0))])
        second = dict(HEADER, number="0x8", hash="next", transactions=[])
        calls = []

        def provider(request):
            body = json.loads(request.data)
            calls.append((body["method"], request.full_url))
            if request.full_url == public.RPC:
                return http_reply({"id": body["id"], "error": {"message": "archive access denied"}})
            if body["method"] == "eth_getLogs":
                query = body["params"][0]
                self.assertLessEqual(int(query["toBlock"], 16) - int(query["fromBlock"], 16), 99)
                rows = [swap_log(tx_index=0)] if query["fromBlock"] == "0x7" else []
            else:
                rows = receipts if body["params"] == ["0x7"] else []
            return http_reply({"id": body["id"], "result": rows})

        with tempfile.TemporaryDirectory() as temp, patch.object(public, "DATA", Path(temp)), \
             patch("evidence.open_request", side_effect=provider) as fetch, patch("time.sleep"):
            for mode in ("fresh", "resume", "offline"):
                with self.subTest(mode=mode):
                    if mode != "fresh":
                        fetch.side_effect = AssertionError("repeated a completed request")
                    window = public.Window(7, 108, mode == "offline")
                    self.assertEqual(window.logs(), [swap_log(tx_index=0)])
                    self.assertEqual(list(window.block_receipts(header).values()), receipts)
                    self.assertEqual(window.block_receipts(second), {})
                    self.assertEqual(window.evidence.network_requests, 6 if mode == "fresh" else 0)
        self.assertEqual(calls, [(method, host) for method in ("eth_getLogs", "eth_getBlockReceipts")
                                 for host in (public.RPC, public.ARCHIVE_RPC, public.ARCHIVE_RPC)])

    def test_batch_rejects_extra_reply_with_duplicate_id(self):
        replies = [{"id": index, "result": value} for index, value in ((0, "A"), (1, "B"), (0, "C"))]
        window = public.Window(7, 7, True)
        with patch.object(window.evidence, "request_json", return_value=replies), self.assertRaises(public.Unavailable):
            window.rpc_batch("eth_getBlockByNumber", [["0x7", False], ["0x8", False]])

    def test_batch_response_order_is_not_request_order(self):
        replies = [{"id": 1, "result": "second"}, {"id": 0, "result": "first"}]
        window = public.Window(7, 7, True)
        with patch.object(window.evidence, "request_json", return_value=replies):
            self.assertEqual(window.rpc_batch("eth_getBlockByNumber", [[], []]), ["first", "second"])

    def test_beacon_finality_and_proposer_require_matching_execution_hash(self):
        window = public.Window(7, 7, True)
        with patch.object(window, "beacon_clock", return_value=(40, 12)):
            response = beacon_reply(dict(HEADER, hash="bad hash"))
            with patch.object(window.evidence, "request_json", return_value=response), \
                 self.assertRaisesRegex(ValueError, "does not match"):
                window.proposers({7: HEADER})
            for fields in ({"finalized": False}, {"execution_optimistic": True}):
                with self.subTest(fields=fields), patch.object(
                    window.evidence, "request_json", return_value=beacon_reply() | fields
                ), self.assertRaisesRegex(ValueError, "finalized|does not match"):
                    window.check_finalized(HEADER)

    def test_missing_beacon_record_preserves_later_proposer(self):
        window = public.Window(7, 8, True)
        next_header = dict(HEADER, number="0x8", hash="0x" + "22" * 32, timestamp="0x70")
        replies = [public.Unavailable("HTTP 404"), beacon_reply(next_header)]
        with patch.object(window, "beacon_clock", return_value=(40, 12)), redirect_stdout(io.StringIO()), \
             patch.object(window.evidence, "request_json", side_effect=replies):
            self.assertEqual(window.proposers({7: HEADER, 8: next_header}), {8: 123})

    def test_report_replays_raw_inputs_including_missing_receipt_and_state_fallback(self):
        buy = swap_log()
        late = swap_log(tx_index=30, log_index=12)
        sell = swap_log(V2, (0, fp.WEI, 200 * fp.MICRO, 0), tx_index=26, log_index=11)
        missing_receipt = receipt(sell, 3)
        header, full = block_fixture([receipt(buy, 0), missing_receipt, receipt(late)])
        partial = [row for row in full if row["transactionHash"] != sell["transactionHash"]]
        methods = {
            "eth_getBlockByNumber": header, "eth_call": pool_state_reply(),
            "eth_getBlockReceipts": partial, "eth_getTransactionReceipt": missing_receipt,
            "eth_getLogs": [late, sell, buy],
        }

        def provider(request):
            if request.data is not None:
                message = json.loads(request.data)
                if message["method"] == "eth_call" and request.full_url == public.RPC:
                    return http_reply({"id": message["id"], "error": {"message": "state unavailable"}})
                if message["method"] == "eth_getTransactionReceipt":
                    self.assertEqual(message["params"], [sell["transactionHash"]])
                return http_reply({"id": message["id"], "result": methods[message["method"]]})
            if request.full_url.startswith(public.KLINES):
                query = parse_qs(urlsplit(request.full_url).query)
                if query["startTime"] == ["39000"]:
                    return http_reply([candle(98, "199")])
                rows = [candle(second, "201") for second in range(99, 110)]
                return http_reply(rows[1:] if query["symbol"] == ["ETHUSDC"] else rows)
            response = {
                public.BEACON + "/beacon/genesis": {"data": {"genesis_time": "40"}},
                public.BEACON + "/config/spec": {"data": {"SECONDS_PER_SLOT": "12"}},
                public.BEACON + "/beacon/blinded_blocks/5": beacon_reply(),
            }
            return http_reply(response[request.full_url])

        with tempfile.TemporaryDirectory() as temp, patch.object(public, "DATA", Path(temp)), \
             patch("evidence.open_request", side_effect=provider) as fetch, patch("time.sleep"):
            live = public.Window(7, 7, False)
            with redirect_stdout(io.StringIO()) as report:
                fp.run(live)
            output = report.getvalue()
            candidates = live.directory / "candidates.json"
            published = candidates.read_bytes()
            self.assertGreater(fetch.call_count, 0)
            fetch.side_effect = AssertionError("offline replay opened network")
            offline = public.Window(7, 7, True)
            # A stale derived output must have no influence on a replay.
            candidates.write_text("[]")
            with redirect_stdout(io.StringIO()) as replay:
                fp.run(offline)
            self.assertEqual(offline.evidence.network_requests, 0)
            self.assertEqual(candidates.read_bytes(), published)
            self.assertEqual(replay.getvalue(), output)
            self.assertIn("1/3 | 1.0000/3.0000 | 33.3%", output)
            self.assertIn("passing | 1 | 1 | 0 | 0", output)
            self.assertIn("V2 pool losses (lesson 6 clock) | 1 | 1 | 0 | 0", output)
            self.assertIn("V2 priced for lesson 6 comparison: 3/3", output)
            rows = json.loads(published)
            self.assertEqual(len(rows), 1)
            self.assertEqual((rows[0]["sender"], rows[0]["proposer_index"]), (SENDER, 123))
            self.assertEqual(rows[0]["priority_wei"], 299_997)
            self.assertEqual(rows[0]["markout_quote"],
                             {str(offset): "-1" if offset else None for offset in fp.HORIZONS})
            self.assertEqual(rows[0]["binance_quote_per_eth"],
                             {str(offset): "201" if offset else None for offset in fp.HORIZONS})


if __name__ == "__main__":
    unittest.main()
