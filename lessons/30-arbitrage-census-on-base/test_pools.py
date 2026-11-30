import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pools


def address(number):
    return f"0x{number:040x}"


def word(number):
    return f"{number % (1 << 256):064x}"


TOKEN_A, TOKEN_B, TOKEN_C = map(address, [1, 2, 3])
PAIR_AB, CL_AB, PAIR_BC, CL_AC = map(address, [101, 102, 103, 104])
PANCAKE_AB = address(106)
SOLIDLY_AB = address(107)
POOLS = {
    PAIR_AB: pools.Pool(pools.UNISWAP_V2, TOKEN_A, TOKEN_B),
    CL_AB: pools.Pool(pools.UNISWAP_V3, TOKEN_A, TOKEN_B),
    PAIR_BC: pools.Pool(pools.AERODROME, TOKEN_B, TOKEN_C),
    CL_AC: pools.Pool(pools.SLIPSTREAM[0], TOKEN_A, TOKEN_C),
    PANCAKE_AB: pools.Pool(pools.PANCAKE_V3, TOKEN_A, TOKEN_B),
    SOLIDLY_AB: pools.Pool(pools.SOLIDLY_V3, TOKEN_A, TOKEN_B),
}


def event(pool, *amounts):
    topic = pools.SWAP_BY_FACTORY[POOLS[pool].factory]
    values = amounts
    if topic in (pools.V3_SWAP, pools.PANCAKE_SWAP):
        values += (100, 500, -1)
    if topic == pools.PANCAKE_SWAP:
        values += (7, 0)
    return {
        "address": pool,
        "topics": [topic, "0x" + word(77), "0x" + word(88)],
        "data": "0x" + "".join(map(word, values)),
    }


class FactoryChecks(unittest.TestCase):
    def test_each_factory_must_independently_confirm_the_emitter(self):
        impostor = address(105)
        proposed = {**POOLS, impostor: POOLS[PAIR_AB]}
        responses = {}
        for addr, pool in proposed.items():
            for selector, value in (
                (pools.FACTORY, pool.factory),
                (pools.TOKEN0, pool.token0),
                (pools.TOKEN1, pool.token1),
            ):
                responses[addr, selector] = "0x" + word(int(value, 16))
            responses[addr, pools.FEE] = "0x" + word(3000)
        responses[pools.UNISWAP_V2, pools.GET_PAIR + word(1) + word(2)] = "0x" + word(101)
        responses[pools.UNISWAP_V3, pools.GET_POOL + word(1) + word(2) + word(3000)] = (
            "0x" + word(102)
        )
        responses[pools.AERODROME, pools.IS_POOL + word(103)] = "0x" + word(1)
        responses[pools.SLIPSTREAM[0], pools.IS_POOL + word(104)] = "0x" + word(1)
        responses[pools.PANCAKE_V3, pools.GET_POOL + word(1) + word(2) + word(3000)] = (
            "0x" + word(106)
        )
        responses[SOLIDLY_AB, pools.TICK_SPACING] = "0x" + word(100)
        responses[pools.SOLIDLY_V3, pools.GET_POOL_BY_SPACING + word(1) + word(2) + word(100)] = (
            "0x" + word(107)
        )
        batches = []

        def eth_calls(calls):
            batches.append(calls)
            return [responses.get(call) for call in calls]

        self.assertEqual(pools.verified_pools(proposed, eth_calls), POOLS)
        self.assertEqual(len(batches), 3)
        self.assertIn((SOLIDLY_AB, pools.TICK_SPACING), batches[1])
        self.assertNotIn((SOLIDLY_AB, pools.FEE), batches[1])

    def test_missing_metadata(self):
        self.assertEqual(pools.verified_pools([PAIR_AB], lambda calls: [None] * len(calls)), {})
        with self.assertRaises(ValueError):
            pools.verified_pools([PAIR_AB], lambda _: [])


class V4Cycles(unittest.TestCase):
    target = address(201)

    def transfer(self, token, sender, recipient, amount):
        return {
            "address": token,
            "topics": [pools.TRANSFER, "0x" + word(int(sender, 16)), "0x" + word(int(recipient, 16))],
            "data": "0x" + word(amount),
        }

    def manager_swap(self, amount0, amount1):
        return {
            "address": pools.V4_MANAGER,
            "topics": [pools.V4_SWAP, "0x" + word(321), "0x" + word(int(self.target, 16))],
            "data": "0x" + "".join(map(word, (amount0, amount1, 111, 222, -1, 500))),
        }

    def setUp(self):
        manager = pools.V4_MANAGER
        self.logs = [
            self.manager_swap(13, -50),
            self.transfer(TOKEN_A, manager, self.target, 13),
            self.transfer(TOKEN_B, PANCAKE_AB, manager, 50),
            self.transfer(TOKEN_A, self.target, PANCAKE_AB, 10),
            event(PANCAKE_AB, 10, -50),
        ]

    def resolve(self, logs):
        return pools.v4_legs(logs, logs[0], logs[-1], POOLS, self.target)

    def test_pool_id_and_currencies_confirmed_against_settlement(self):
        expected = (
            pools.Leg(PANCAKE_AB, TOKEN_A, TOKEN_B, 10, 50),
            pools.Leg("0x" + word(321), TOKEN_B, TOKEN_A, 50, 13),
        )
        self.assertEqual(self.resolve(self.logs), expected)
        self.assertEqual(pools.swap_emitters(self.logs), {PANCAKE_AB})

    def test_manager_can_receive_the_first_payment(self):
        manager = pools.V4_MANAGER
        logs = [
            self.manager_swap(-10, 50),
            self.transfer(TOKEN_B, manager, PANCAKE_AB, 50),
            self.transfer(TOKEN_A, self.target, manager, 10),
            self.transfer(TOKEN_A, PANCAKE_AB, self.target, 13),
            event(PANCAKE_AB, -13, 50),
        ]
        first, second = self.resolve(logs)
        self.assertEqual(first.pool, "0x" + word(321))
        self.assertEqual(second.amount_out - first.amount_in, 3)

    def test_ambiguous_or_inconsistent_manager_settlement(self):
        original = self.logs
        for logs in (
            [dict(original[0], address=PAIR_AB), *original[1:]],
            [self.manager_swap(12, -50), *original[1:]],
            [dict(original[0], topics=[pools.V4_SWAP, "0x" + "z" * 64, original[0]["topics"][2]]),
             *original[1:]],
            [*original[:1], *original[2:]],
            [*original[:2], original[1], *original[2:]],
            [original[0], dict(original[1], address=TOKEN_C), *original[2:]],
            [self.manager_swap(1 << 127, -50), *original[1:]],
            [self.manager_swap(13, 50), *original[1:]],
        ):
            self.assertEqual(self.resolve(logs), ())


class EventAmounts(unittest.TestCase):
    def test_directions_follow_each_pool_type(self):
        for address_, pool in POOLS.items():
            topic = pools.SWAP_BY_FACTORY[pool.factory]
            if topic in (pools.V2_SWAP, pools.AERO_SWAP):
                inputs = (7, 0, 0, 11), (0, 7, 11, 0)
            else:
                inputs = (7, -11), (-11, 7)
            for args, (src, dst) in zip(inputs, ((pool.token0, pool.token1), (pool.token1, pool.token0))):
                self.assertEqual(pools.decode_swap(event(address_, *args), pool),
                                 pools.Leg(address_, src, dst, 7, 11))

    def test_rejects_mismatched_signature_ambiguous_amounts_and_bad_abi(self):
        log = event(PANCAKE_AB, 11, -13)
        for bad in (
            dict(log, topics=[pools.V3_SWAP, *log["topics"][1:]]),
            dict(log, topics=[pools.PANCAKE_SWAP, TOKEN_A, log["topics"][2]]),
            dict(log, data=log["data"][:-64]),
            dict(log, data=log["data"][:-64] + word(1 << 128)),
            dict(log, data=log["data"][:2 + 128] + word(1 << 160) + log["data"][2 + 192:]),
            event(PANCAKE_AB, -1, -2),
        ):
            self.assertIsNone(pools.decode_swap(bad, POOLS[PANCAKE_AB]))
        self.assertIsNone(pools.decode_swap(event(PAIR_AB, 10, 1, 0, 12), POOLS[PAIR_AB]))


class StateReads(unittest.TestCase):
    def test_multicall_decodes_failure_and_checks_count_offsets_and_length(self):
        # First getter reverts. Second succeeds with one 32-byte word.
        encoded = "0x" + "".join(map(word, [32, 2, 64, 160, 0, 64, 0, 1, 64, 32, 17]))
        self.assertEqual(pools.decode_aggregate3(encoded, 2), [None, "0x" + word(17)])
        for broken in (encoded[:-64], encoded.replace(word(160), word(64), 1)):
            with self.assertRaises(ValueError):
                pools.decode_aggregate3(broken, 2)
        with self.assertRaises(ValueError):
            pools.decode_aggregate3(encoded, 1)

    def test_reads_by_canonical_hash_and_replays_positive_and_negative_checks(self):
        block = {"number": 123, "hash": "0x" + word(777)}
        other = {"number": 123, "hash": "0x" + word(888)}
        # One positive emitter at the Aerodrome factory, one unknown emitter.
        # Each getter tuple occupies 160 bytes, including its padded selector.
        getter_words = [32, 6, 192, 352, 512, 672, 832, 992]
        for emitter in (103, 999):
            for selector in (0xc45a0155, 0x0dfe1681, 0xd21220a7):  # factory, token0, token1
                getter_words.extend((emitter, 1, 96, 4, selector << 224))
        getters = "0x82ad56cb" + "".join(map(word, getter_words))
        # isPool(address) takes a selector followed by the 32-byte emitter.
        membership_words = (32, 1, 32, int(pools.AERODROME, 16), 1, 96, 36)
        membership = ("0x82ad56cb" + "".join(map(word, membership_words))
                      + ("5b16ebb7" + word(103)).ljust(128, "0"))
        expected = iter((
            (getters, [pools.AERODROME, TOKEN_B, TOKEN_C, None, None, None]),
            (membership, [address(1)]),
        ))

        def reply(calls):
            (method, (call, state)), = calls
            self.assertEqual(method, "eth_call")
            self.assertEqual(state, {"blockHash": block["hash"], "requireCanonical": True})
            calldata, answers = next(expected)
            self.assertEqual(call, {"to": pools.MULTICALL3, "data": calldata})
            count = len(answers)
            offsets, items = [], []
            offset = 32 * count
            for answer in answers:
                item = word(int(bool(answer))) + word(64) + word(32 if answer else 0)
                if answer:
                    item += word(int(answer, 16))
                offsets.append(word(offset))
                items.append(item)
                offset += len(item) // 2
            return ["0x" + word(32) + word(count) + "".join(offsets + items)]

        emitters = [PAIR_BC, address(999)]
        with tempfile.TemporaryDirectory() as tmp, patch.object(pools.chain, "DATA", Path(tmp)):
            with patch.object(pools.chain, "rpc_batch", side_effect=reply) as rpc:
                observed = pools.get_pools(block, emitters)
            self.assertEqual(observed, {PAIR_BC: POOLS[PAIR_BC]})
            self.assertEqual(rpc.call_count, 2)
            self.assertEqual(pools.get_pools(block, emitters, offline=True), observed)
            with self.assertRaises(FileNotFoundError):
                pools.get_pools(other, emitters, offline=True)


if __name__ == "__main__":
    unittest.main()
