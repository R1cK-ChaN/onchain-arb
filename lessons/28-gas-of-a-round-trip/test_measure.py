import unittest

from measure import gas_savings


class GasSavingsTest(unittest.TestCase):
    def test_packed_step_costs_more_than_abi(self):
        savings = gas_savings(previous=145_029, gas=145_195, baseline=152_974, base_fee=90_906_079)
        self.assertEqual(savings, {
            "saved_step": -166,
            "saved_total": 7_779,
            "step_value_wei": -15_090_409_114,
            "step_value_10x_wei": -150_904_091_140,
        })


if __name__ == "__main__":
    unittest.main()
