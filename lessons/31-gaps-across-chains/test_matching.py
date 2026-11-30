import unittest

from gaps import DENIM, Header, decode_header, last_block, utc_second


def chain(times):
    return [Header(i, ms, f"hash-{i}", f"hash-{i - 1}", 1) for i, ms in enumerate(times)]


class MatchingTests(unittest.TestCase):
    def test_custom_targets_require_a_whole_second_clock_and_offset(self):
        for stamp in ("2026-11-30T05:00:00+01:00:00.500",
                      "2026-11-30T05:00:00+00:00:00.500",
                      "2026-11-30T05:00:00.1Z",
                      "2026-11-30T05:00:00.0000001Z"):
            with self.subTest(stamp=stamp), self.assertRaisesRegex(ValueError, "whole second"):
                utc_second(stamp)
        self.assertEqual(utc_second("2026-11-30T05:00:00.000+01:00:01"),
                         utc_second("2026-11-30T03:59:59Z"))

    def test_last_block_at_or_before_every_target(self):
        blocks = chain([1000, 1000, 1000, 1200, 1800, 4000, 4000, 4000, 12000])
        for target in range(1000, 12000):
            selected, child = last_block(target, blocks[0], blocks[-1], blocks.__getitem__)
            expected = max(b.number for b in blocks if b.ms <= target)
            self.assertEqual((selected.number, child.number), (expected, expected + 1))

    def test_target_needs_an_earlier_block_and_a_later_witness(self):
        blocks = chain([1000, 1200])
        for target in (999, 1200, 1201):
            with self.assertRaises(ValueError):
                last_block(target, *blocks, blocks.__getitem__)

    def test_rejects_mismatched_parent(self):
        left, right = chain([1000, 2000])
        with self.assertRaisesRegex(ValueError, "different branches"):
            last_block(1000, left, right._replace(parent="other hash"), None)

    def test_post_denim_subsecond_times(self):
        raw = dict(number="0x2", hash="0xaa", parentHash="0xbb", baseFeePerGas="0x1",
                   timestamp=hex(DENIM), timestampMs=hex(DENIM * 1000 + 200))
        self.assertEqual(decode_header("base", raw).ms, DENIM * 1000 + 200)
        raw["timestampMs"] = hex((DENIM + 1) * 1000)
        with self.assertRaisesRegex(ValueError, "disagree"):
            decode_header("base", raw)
        del raw["timestampMs"]
        with self.assertRaisesRegex(ValueError, "millisecond"):
            decode_header("base", raw)
        raw["timestamp"] = hex(DENIM - 1)
        self.assertEqual(decode_header("base", raw).ms, (DENIM - 1) * 1000)

    def test_long_timestamp_tie(self):
        blocks = chain([0] + [1000] * 2000 + [2000])
        selected, _ = last_block(1000, blocks[0], blocks[-1], blocks.__getitem__)
        self.assertEqual(selected.number, 2000)


if __name__ == "__main__":
    unittest.main()
