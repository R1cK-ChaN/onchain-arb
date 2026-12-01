import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock, patch

from events import (BURN, COLLECT, INITIALIZE, MINT, SWAP, completed_cycle, decode_log,
                    external_swaps, find_candidates, position_account, position_key,
                    position_states, swept_collections)
from scan import analyze_block, summarize


POOL = "0x" + "aa" * 20
OWNER = "0x" + "00" * 19 + "01"
ROUTER = "0x" + "00" * 19 + "02"


def word(value):
    return f"{value % (1 << 256):064x}"


def raw(topic, index, topics, data):
    return dict(address=POOL, blockNumber="0x2a", logIndex=hex(index),
                transactionHash="0x" + word(index + 1),
                topics=[topic] + ["0x" + word(v) for v in topics],
                data="0x" + "".join(word(v) for v in data))


def example():
    return [decode_log(log) for log in [
        raw(MINT, 10, [1, -120, 60], [2, 100, 20, 200]),
        raw(SWAP, 20, [2, 3], [-11, 41, 1 << 96, 1000, -5]),
        raw(BURN, 30, [1, -120, 60], [100, 10, 230]),
        raw(COLLECT, 31, [1, -120, 60], [4, 10, 236]),
    ]]


class DecodeTests(unittest.TestCase):
    def test_canonical_log_layouts(self):
        mint, swap, burn, collect = example()
        self.assertEqual((mint.sender, mint.owner, mint.lower, mint.upper),
                         (ROUTER, OWNER, -120, 60))
        self.assertEqual(mint.position, burn.position)
        self.assertEqual(mint.position, collect.position)
        self.assertEqual((swap.amount0, swap.amount1, swap.liquidity, swap.tick),
                         (-11, 41, 1000, -5))
        self.assertEqual((collect.recipient, collect.amount1), ("0x" + "0" * 39 + "4", 236))
        init = decode_log(raw(INITIALIZE, 0, [], [1 << 96, -1]))
        self.assertEqual((init.sqrt_price, init.tick), (1 << 96, -1))

    def test_rejects_bad_abi_and_removed_logs(self):
        malformed = [
            raw(MINT, 1, [1, (1 << 24) - 1, 60], [2, 100, 20, 200]),
            raw(MINT, 1, [1, -120, 60], [2, 1 << 128, 20, 200]),
            raw(MINT, 1, [1, -120, 60], [1 << 160, 100, 20, 200]),
            raw(COLLECT, 1, [1, -120, 60], [4, 10, 1 << 128]),
            raw(SWAP, 1, [2], [-11, 41, 1 << 96, 1000, -5]),
            raw(BURN, 1, [1, -120, 60], [100, 10]),
            dict(raw(INITIALIZE, 1, [], [1 << 96, -1]), removed=True),
        ]
        for log in malformed:
            with self.subTest(log=log), self.assertRaises(ValueError):
                decode_log(log)


class MatchingTests(unittest.TestCase):
    def assert_counted_cycles(self, edits, expected, missing_parent=False):
        logs = []
        receipts = {}
        for topic, index, owner, amount in edits:
            if topic == SWAP:
                log = raw(SWAP, index, [2, 3], [-11, 41, 1 << 96, 1000, -5])
            else:
                data = [amount, 10, 20]
                log = raw(topic, index, [owner, -120, 60], [2, *data] if topic == MINT else data)
            log["blockHash"] = "0x" + word(42)
            log["transactionIndex"] = hex(len(receipts))
            logs.append(log)
            receipts[log["transactionHash"]] = {"from": ROUTER if topic == SWAP else OWNER, "logs": [log]}
        header = {"hash": logs[0]["blockHash"], "number": "0x2a", "parentHash": "0x" + word(41), "miner": OWNER}
        candidates = find_candidates(map(decode_log, logs))

        def states(rpc, number, mints):
            if missing_parent and number == 41:
                raise RuntimeError("parent position state unavailable")
            return [(0, 0, 0)] * len(mints)

        def comparisons(rpc, events, mint, swaps, args):
            return {s.index: dict(steps=[{"share": [1, 10]}], comparisons=[],
                                  mode_source="fixture", path_reason=None) for s in swaps}

        with (patch("scan.fetch_cost_block", return_value=(header, receipts, 0)),
              patch("scan.position_states", side_effect=states),
              patch("scan.transaction_costs", return_value={"cost_wei": None, "shared_hashes": []}),
              patch("scan.swap_call", return_value=None), patch("scan.compare_episode", comparisons)):
            rows = analyze_block(None, 42, logs, candidates, {POOL: {"token0": OWNER, "token1": ROUTER}})
        self.assertEqual([(r["mint"]["index"], r["burn"]["index"]) for r in rows], expected)
        totals = summarize(rows)
        self.assertEqual(totals["episodes"], len(expected))
        self.assertEqual(totals["positions_active_in_verified_paid_steps"], len(expected))

    def test_split_burn_counts_one_completed_position(self):
        self.assert_counted_cycles([(MINT, 10, 1, 100), (SWAP, 20, 0, 0),
                                    (BURN, 25, 1, 60), (BURN, 30, 1, 40)], [(10, 30)])

    def test_reused_range_counts_three_positions_with_missing_parent_read(self):
        # Log indices from the example at block 20,000,864. The last key is distinct.
        self.assert_counted_cycles([
            (MINT, 9, 1, 100), (SWAP, 20, 0, 0), (BURN, 60, 1, 100),
            (MINT, 69, 1, 200), (SWAP, 80, 0, 0), (BURN, 98, 1, 200),
            (MINT, 107, 2, 100), (SWAP, 110, 0, 0), (BURN, 120, 2, 100),
        ], [(9, 60), (69, 98), (107, 120)], missing_parent=True)

    def test_requires_same_key_and_block_and_swap_between(self):
        mint, swap, burn, collect = example()
        for miss in [replace(burn, pool=OWNER), replace(burn, block=43),
                     replace(burn, owner=POOL), replace(burn, lower=-60),
                     replace(burn, upper=120), replace(burn, liquidity=0)]:
            with self.subTest(miss=miss):
                self.assertEqual(find_candidates([mint, swap, miss, collect]), [])
        for miss in [replace(swap, pool=OWNER), replace(swap, block=43),
                     replace(swap, index=9), replace(swap, index=45)]:
            self.assertEqual(find_candidates([mint, miss, burn]), [])

    def test_sorts_deduplicates_and_keeps_all_swap_legs(self):
        mint, swap, burn, collect = example()
        same_sender = replace(swap, index=21, tx=burn.tx)
        other = replace(swap, index=25, tx="0x" + word(100))
        candidate, = find_candidates([collect, other, burn, same_sender, mint, swap, mint])
        self.assertEqual(candidate.swaps, (swap, same_sender, other))
        # Every swap uses the same router. Only the transaction senders differ.
        senders = {mint.tx: "0x01", burn.tx: "0x02", swap.tx: "0x02", other.tx: "0x03"}
        self.assertEqual(external_swaps(candidate, senders), (other,))
        with self.assertRaises(KeyError):
            external_swaps(candidate, {})
        with self.assertRaisesRegex(ValueError, "conflicting logs"):
            find_candidates([mint, replace(mint, liquidity=99)])

    def test_keeps_ambiguous_pairs_without_assigning_fees_twice(self):
        mint, swap, burn, collect = example()
        second_mint = replace(mint, index=12)
        logs = [mint, second_mint, swap, burn, collect]
        first, second = find_candidates(logs)
        self.assertEqual([c.mint.index for c in (first, second)], [10, 12])
        for candidate in (first, second):
            account = position_account(candidate, logs, (0, 0, 0), (100, 0, 0))
            self.assertIsNone(account["fees"])
            self.assertTrue(account["reasons"])

    def test_proves_closure_between_two_cycles_even_with_split_burns(self):
        mint, swap, burn, collect = example()
        partial = replace(burn, liquidity=60, index=25)
        finish = replace(burn, liquidity=40)
        later = [replace(e, index=e.index + 40) for e in example()]
        logs = [mint, swap, partial, finish, collect, *later]
        pairs = {(c.mint.index, c.burn.index): c for c in find_candidates(logs)}
        zero = (0, 0, 0)
        for opening, closing in [(zero, zero), (zero, None), (None, zero)]:
            with self.subTest(opening=opening, closing=closing):
                self.assertEqual([key for key, c in pairs.items() if completed_cycle(c, logs, opening, closing)],
                                 [(10, 30), (50, 70)])
        for opening, closing in [(None, None), ((1, 0, 0), (1, 0, 0)), (zero, (1, 0, 0))]:
            with self.subTest(opening=opening, closing=closing):
                self.assertFalse(any(completed_cycle(c, logs, opening, closing) for c in pairs.values()))


class PositionAccountingTests(unittest.TestCase):
    def test_initialize_establishes_empty_position_before_mint(self):
        logs = example()
        candidate, = find_candidates(logs)
        init = decode_log(raw(INITIALIZE, 1, [], [1 << 96, -1]))
        initialized = [init, *logs]
        self.assertEqual(position_account(candidate, initialized, None, (0, 0, 0))["fees"], [0, 6])
        self.assertTrue(completed_cycle(candidate, initialized, None, None))
        for wrong in [replace(init, pool=OWNER), replace(init, block=41), replace(init, index=25)]:
            with self.subTest(wrong=wrong):
                self.assertIsNone(position_account(candidate, [wrong, *logs], None, (0, 0, 0))["fees"])
                self.assertFalse(completed_cycle(candidate, [wrong, *logs], None, None))
        prior_mint = replace(logs[0], index=5)
        self.assertIsNone(position_account(candidate, [init, prior_mint, *logs], None, (100, 0, 0))["fees"])

    def test_another_cycle_can_start_empty_after_proven_collection(self):
        first = example()
        second = [replace(e, index=e.index + 40, tx="0x" + word(e.index + 100)) for e in example()]
        logs = first + second
        candidate = next(c for c in find_candidates(logs) if c.mint == second[0])
        collect = first[-1]

        def proof(request0, request1):
            fields = (int(collect.recipient, 16), collect.lower, collect.upper, request0, request1)
            call = SimpleNamespace(kind="CALL", to=POOL, sender=OWNER,
                                   data="0x4f1eb3d8" + "".join(word(x) for x in fields))
            return swept_collections(logs, {collect.tx: [call]})

        maximum = (1 << 128) - 1
        end = (0, 0, 0)
        for parent in [end, None]:
            for swept in [proof(maximum, maximum), proof(11, 237)]:
                with self.subTest(parent=parent, swept=swept):
                    self.assertEqual(swept, {(collect.block, collect.index)})
                    self.assertTrue(completed_cycle(candidate, logs, parent, end))
                    self.assertEqual(position_account(candidate, logs, parent, end, swept)["fees"], [0, 6])
            for ambiguous in [proof(10, 237), proof(11, 236), swept_collections(logs, {})]:
                self.assertEqual(ambiguous, set())
                self.assertIsNone(position_account(candidate, logs, parent, end, ambiguous)["fees"])

        # A new burn can credit the key again after a proven sweep.
        intervening = [replace(first[0], index=38), replace(first[2], index=39)]
        self.assertIsNone(position_account(candidate, logs + intervening, None, end,
                                           proof(maximum, maximum))["fees"])

    def test_position_keys_against_cast_keccak(self):
        vectors = [
            (OWNER, -120, 60, "1b1c53b9ba0a0bece67b8e327c0f7753718fc8a07023a826354fa1845b141747"),
            ("0x" + "22" * 20, -300, -100, "9bf1c09aab471dd691fe859f58c12184c68f52bb42fb5ff6f211029fcb9b4234"),
        ]
        for owner, lower, upper, digest in vectors:
            self.assertEqual(position_key(owner, lower, upper).hex(), digest)

    def test_position_state_batch_uses_unique_keys_at_pinned_block(self):
        mint = example()[0]
        other = replace(mint, lower=-180)
        rpc = Mock()
        rpc.multicall.return_value = ["0x" + "".join(word(x) for x in (41, 42, 43, 44, 45)), None]
        states = position_states(rpc, 41, [mint, other, mint])
        self.assertEqual(states, [(41, 44, 45), None, (41, 44, 45)])
        block, calls = rpc.multicall.call_args.args
        self.assertEqual((block, len(calls)), (41, 2))
        self.assertEqual(calls[0], (POOL, "0x514ea4bf" + position_key(OWNER, -120, 60).hex()))
        rpc.multicall.return_value = ["0x" + word(41)]
        with self.assertRaises(ValueError):
            position_states(rpc, 41, [mint])

    def test_clean_round_trip_recovers_fees_and_both_principal_deltas(self):
        logs = example()
        candidate, = find_candidates(logs)
        account = position_account(candidate, logs, (0, 0, 0), (0, 0, 0))
        self.assertEqual(account["fees"], [0, 6])
        self.assertEqual(account["principal_delta"], [-10, 30])
        self.assertEqual(account["collects"], [logs[-1]])
        self.assertEqual(account["reasons"], [])

    def test_split_burn_attributes_collected_fees_after_subtracting_all_principal(self):
        mint, swap, burn, collect = example()
        partial = replace(burn, index=25, liquidity=60, amount0=6, amount1=138)
        finish = replace(burn, liquidity=40, amount0=4, amount1=92)
        logs = [mint, swap, partial, finish, collect]
        candidate = next(c for c in find_candidates(logs) if c.burn == finish)
        account = position_account(candidate, logs, (0, 0, 0), (0, 0, 0))
        self.assertEqual(account["collect_less_burn"], [0, 6])
        self.assertEqual(account["fees"], [0, 6])
        self.assertIsNone(account["principal_delta"])

    def test_split_collections_with_poke_and_later_unrelated_activity(self):
        mint, swap, burn, collect = example()
        poke = replace(burn, index=21, liquidity=0, amount0=0, amount1=0)
        early = replace(collect, index=22, amount0=0, amount1=2)
        unrelated = replace(collect, index=28, owner=POOL, amount0=8000)
        next_mint = replace(mint, index=40)
        next_collect = replace(collect, index=41, amount1=4444)
        logs = [mint, swap, poke, early, unrelated, burn, collect, next_mint, next_collect]
        candidate, = find_candidates(logs)
        account = position_account(candidate, logs, (0, 0, 0), (100, 0, 0))
        self.assertEqual(account["collects"], [early, collect])
        self.assertEqual(account["fees"], [0, 8])

    def test_missing_state_partial_burn_and_preexisting_balances(self):
        logs = example()
        candidate, = find_candidates(logs)
        for opening in [None, (0, 1, 0), (100, 0, 0)]:
            with self.subTest(opening=opening):
                account = position_account(candidate, logs, opening, None)
                self.assertIsNone(account["fees"])
                self.assertEqual(account["collect_less_burn"], [0, 6])
        prior = replace(logs[-1], index=8, amount0=1, amount1=0)
        account = position_account(candidate, [prior, *logs], (0, 1, 0), (0, 0, 0))
        self.assertEqual(account["fees"], [0, 6])
        logs[2] = replace(logs[2], liquidity=99)
        candidate, = find_candidates(logs)
        account = position_account(candidate, logs, (0, 0, 0), (1, 0, 0))
        self.assertIsNone(account["fees"])
        self.assertIsNone(account["principal_delta"])

    def test_zero_missing_and_partial_collect(self):
        logs = example()
        candidate, = find_candidates(logs)
        account = position_account(candidate, logs[:-1], (0, 0, 0), (0, 10, 236))
        self.assertIsNone(account["fees"])
        self.assertEqual(account["collected"], [0, 0])
        partial = replace(logs[-1], amount1=229)
        account = position_account(candidate, [*logs[:-1], partial], (0, 0, 0), (0, 0, 7))
        self.assertEqual(account["collect_less_burn"], [0, -1])
        self.assertIsNone(account["fees"])
        self.assertEqual(account["closing_owed"], [0, 7])
        partial = replace(partial, amount1=230)
        account = position_account(candidate, [*logs[:-1], partial], (0, 0, 0), (0, 0, 6))
        self.assertEqual(account["fees"], [0, 0])


if __name__ == "__main__":
    unittest.main()
