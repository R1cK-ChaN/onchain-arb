import unittest

from abi import calldata, decode_reserves, reserve_calldata


def words(*numbers):
    return "".join(f"{number:064x}" for number in numbers)


class BenchmarkAbiTest(unittest.TestCase):
    uni = "0x" + "Ab" * 20
    sushi = "0x" + "CD" * 20

    def test_swap_with_empty_callback(self):
        self.assertEqual(
            calldata("swap(uint256,uint256,address,bytes)", 123, 0, self.uni, "0x"),
            "0x022c0d9f" + words(123, 0, int(self.uni, 16), 128, 0),
        )

    def test_quote_width(self):
        signature = "roundTrip(uint112,uint112,uint112,uint112,uint112,uint112,uint112)"
        args = [0, 1, 2, 3, 4, 5, (1 << 112) - 1]
        self.assertEqual(calldata(signature, *args), "0x6e7eaf6e" + words(*args))
        with self.assertRaises(ValueError):
            calldata(signature, *args[:-1], 1 << 112)

    def test_two_reserve_calls_disallow_failure(self):
        get_reserves = 0x0902F1AC << 224
        self.assertEqual(
            reserve_calldata(self.uni, self.sushi),
            "0x82ad56cb" + words(32, 2, 64, 224, int(self.uni, 16), 0, 96, 4, get_reserves,
                                 int(self.sushi, 16), 0, 96, 4, get_reserves),
        )

    def test_decode_pair_reserve_triples(self):
        reply = [32, 2, 64, 256, 1, 64, 96, 11, 12, 13, 1, 64, 96, 21, 22, 23]
        self.assertEqual(decode_reserves("0x" + words(*reply)), [11, 12, 21, 22])
        for index, value in [(1, 1), (3, 64), (4, 0), (5, 128), (6, 64), (9, 1 << 32), (14, 1 << 112)]:
            with self.subTest(index=index):
                invalid = reply.copy()
                invalid[index] = value
                with self.assertRaises(ValueError):
                    decode_reserves("0x" + words(*invalid))
        with self.assertRaises(ValueError):
            decode_reserves("0x" + words(*reply[:-1]))


if __name__ == "__main__":
    unittest.main()
