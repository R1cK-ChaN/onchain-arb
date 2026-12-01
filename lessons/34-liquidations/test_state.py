import unittest
from unittest.mock import patch

import state


DEBT = "0x" + "11" * 20
USER = "0x" + "22" * 20
LIQUIDATOR = "0x" + "33" * 20
ORACLE = "0x" + "44" * 20
ZERO = "0x" + "00" * 20
BLOCK_HASH = "0x" + "cd" * 32


def abi_word(number):
    return number.to_bytes(32, "big")


def address_word(address):
    return abi_word(int(address, 16))


def make_log():
    return {
        "address": state.POOL, "blockNumber": "0x64", "transactionIndex": "0xb",
        "logIndex": "0x40", "transactionHash": "0x" + "ab" * 32,
        "topics": [state.LIQUIDATION_TOPIC] + [
            "0x" + address_word(a).hex() for a in (state.WETH, DEBT, USER)
        ],
        "data": "0x" + (abi_word(123_456_789) + abi_word(10**20 + 9)
                        + address_word(LIQUIDATOR) + abi_word(1)).hex(),
    }


class EventTests(unittest.TestCase):
    def test_indexed_addresses_and_amounts(self):
        event = state.decode_event(make_log())
        self.assertEqual((event["block"], event["tx_index"], event["log_index"]), (100, 11, 64))
        self.assertEqual((event["debt"], event["collateral"], event["user"]),
                         (DEBT, state.WETH, USER))
        self.assertEqual(event["debt_repaid"], 123_456_789)
        self.assertEqual(event["collateral_seized"], 10**20 + 9)
        self.assertEqual(event["liquidator"], LIQUIDATOR)
        self.assertTrue(event["receive_atoken"])

    def test_reject_removed_foreign_or_malformed_log(self):
        log = make_log()
        for override in ({"removed": True}, {"address": USER}, {"topics": []},
                         {"data": log["data"][:-1] + "2"}, {"data": log["data"][:-64]}):
            with self.subTest(override=override), self.assertRaises(ValueError):
                state.decode_event({**log, **override})

    def test_liquidation_abi_hex(self):
        for field in ("data", 1, 2, 3):
            for prefix in ("zz", "  "):
                log = make_log()
                fields = log if field == "data" else log["topics"]
                fields[field] = prefix + fields[field][2:]
                with self.subTest(field=field, prefix=prefix), self.assertRaises(ValueError):
                    state.decode_event(log)


class MulticallTests(unittest.TestCase):
    def test_aliased_offsets_and_unpadded_tail(self):
        for count, words, tail in ((2, (32, 2, 64, 64, 1, 64, 32, 6), b""),
                                   (1, (32, 1, 32, 1, 96, 0, 32, 6), b""),
                                   (1, (32, 1, 32, 1, 64, 1), b"\x06")):
            with self.subTest(words=words), self.assertRaises(ValueError):
                state.decode_aggregate3("0x" + (b"".join(map(abi_word, words)) + tail).hex(), count)

    def test_request_and_response_at_pinned_block(self):
        calldata = bytes.fromhex("313ce567").ljust(32, b"\x00")
        request = b"".join(abi_word(n) for n in (32, 1, 32, int(DEBT, 16), 1, 96, 4))
        expected = "0x82ad56cb" + (request + calldata).hex()
        reply = b"".join(abi_word(n) for n in (32, 1, 32, 1, 64, 32, 6))

        def rpc(method, params, *, decode):
            self.assertEqual(method, "eth_call")
            self.assertEqual(params, [{"to": state.MULTICALL3, "data": expected},
                                      {"blockHash": BLOCK_HASH, "requireCanonical": True}])
            return decode("0x" + reply.hex())

        self.assertEqual(state.multicall(rpc, BLOCK_HASH, [(DEBT, state.DECIMALS)]), [abi_word(6)])

    def test_decode_failed_and_dynamic_returns_and_reject_truncation(self):
        # Array offsets are relative to its head after the length word.
        first = abi_word(1) + abi_word(64) + abi_word(64) + b"M" * 64
        second = abi_word(0) + abi_word(64) + abi_word(0)
        heads = b"".join(abi_word(n) for n in (32, 2, 64, 64 + len(first)))
        encoded = "0x" + (heads + first + second).hex()
        self.assertEqual(state.decode_aggregate3(encoded, 2), [b"M" * 64, None])
        with self.assertRaises(ValueError):
            state.decode_aggregate3(encoded[:-2], 2)
        with self.assertRaises(ValueError):
            state.decode_aggregate3(encoded, 1)


class QuoteTests(unittest.TestCase):
    def test_zero_oracle(self):
        def block_state(rpc, block, calls, *, decode):
            return [decode(call, value) for call, value in zip(calls, [address_word(ZERO), abi_word(18), None])]

        with (patch.object(state, "multicall", side_effect=block_state),
              self.assertRaisesRegex(ValueError, "oracle")):
            state.read_market(None, BLOCK_HASH, [])

    def test_historical_oracle_currency_token_decimals_and_fee_asset(self):
        debt_symbol = abi_word(32) + abi_word(4) + b"USDC".ljust(32, b"\0")
        calls_seen = []
        replies = {
            (state.PROVIDER, state.GET_PRICE_ORACLE): address_word(ORACLE),
            (DEBT, state.DECIMALS): abi_word(6),
            (DEBT, state.SYMBOL): debt_symbol,
            (state.WETH, state.DECIMALS): abi_word(18),
            (state.WETH, state.SYMBOL): b"WETH".ljust(32, b"\0"),
            (ORACLE, state.BASE_CURRENCY): address_word(ZERO),
            (ORACLE, state.BASE_CURRENCY_UNIT): abi_word(10**8),
            (ORACLE, state.GET_ASSET_PRICE + address_word(DEBT).hex()): abi_word(99_000_001),
            (ORACLE, state.GET_ASSET_PRICE + address_word(state.WETH).hex()): abi_word(2345 * 10**8),
        }

        def block_state(rpc, block, calls, *, decode):
            self.assertEqual(block, BLOCK_HASH)
            calls_seen.append(list(calls))
            return [decode(key, replies[key]) for key in calls]

        with patch.object(state, "multicall", side_effect=block_state):
            market = state.read_market(None, BLOCK_HASH, [DEBT, DEBT])
        self.assertEqual(len(calls_seen), 2)
        self.assertEqual((market["oracle"], market["base_currency"], market["base_unit"]),
                         (ORACLE, ZERO, 10**8))
        debt, eth = market["assets"][DEBT], market["assets"][state.WETH]
        self.assertEqual((debt["symbol"], eth["symbol"]), ("USDC", "WETH"))
        self.assertEqual(state.value(10**6 + 1, debt), 99_000_100)
        self.assertEqual(state.value(10**18, eth), 2345 * 10**8)
        self.assertEqual(state.format_units(10**20 + 9, 18), "100.000000000000000009")
        self.assertEqual(state.format_units(-99, 8), "-0.00000099")

    def test_missing_word_and_absent_optional_symbol(self):
        with self.assertRaises(ValueError):
            state.uint_result(None, "oracle price")
        self.assertIsNone(state.token_symbol(None))
        self.assertIsNone(state.token_symbol(abi_word(32) + abi_word(9)))


class HealthTests(unittest.TestCase):
    def test_find_contiguous_threshold_crossing_including_same_block(self):
        events = [{"block": 105, "user": USER}, {"block": 105, "user": LIQUIDATOR},
                  {"block": 104, "user": USER}, {"block": 105, "user": USER}]
        hf = state.HF_THRESHOLD
        health = {(104, USER): hf - 1, (103, USER): hf - 1, (102, USER): hf,
                  (104, LIQUIDATOR): hf}
        batches = []

        def block_state(rpc, block, calls):
            self.assertTrue(all(target == state.POOL for target, _ in calls))
            users = ["0x" + data[-40:] for _, data in calls]
            batches.append((block, len(users)))
            return [bytes(160) + abi_word(health[block, user]) for user in users]

        with patch.object(state, "multicall", side_effect=block_state):
            results = state.health_history(None, events, lookback=3)
        self.assertEqual(batches, [(104, 2), (103, 1), (102, 1)])
        crossed = results[105, USER]
        self.assertEqual(crossed, {"status": "end_block_crossing", "first_unhealthy_block": 103,
                                   "delay_blocks": 2, "min_delay_blocks": 2,
                                   "parent_health_factor": hf - 1})
        self.assertEqual(results[104, USER]["delay_blocks"], 1)
        self.assertEqual(results[105, LIQUIDATOR]["status"], "within_block")
        self.assertEqual(results[105, LIQUIDATOR]["delay_blocks"], 0)
        self.assertEqual(results[105, LIQUIDATOR]["first_unhealthy_block"], 105)

    def test_read_bound_and_gap_preserve_only_measured_lower_bound(self):
        event = {"block": 105, "user": USER}
        low = bytes(160) + abi_word(state.HF_THRESHOLD - 1)
        for replies, status, minimum in (
            ([[low], [low]], "lookback_limit", 2),
            ([[low], [None]], "unavailable", 1),
            ([RuntimeError("no archive state")], "unavailable", 0),
        ):
            with self.subTest(status=status, minimum=minimum):
                with patch.object(state, "multicall", side_effect=replies):
                    result = state.health_history(None, [event], lookback=2)[105, USER]
                self.assertIsNone(result["delay_blocks"])
                self.assertIsNone(result["first_unhealthy_block"])
                self.assertEqual(result["min_delay_blocks"], minimum)
                self.assertEqual(result["status"], status)


if __name__ == "__main__":
    unittest.main()
