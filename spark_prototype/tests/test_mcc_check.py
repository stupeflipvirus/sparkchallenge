import unittest

from real.mcc_check import learn_ranges


class LearnRangesTest(unittest.TestCase):
    FIXED = {"A": (10.0, 50.0)}

    def test_no_history_keeps_fixed_range(self):
        self.assertEqual(learn_ranges([], self.FIXED), {"A": (10.0, 50.0)})

    def test_twenty_payments_weigh_half(self):
        got = learn_ranges([("A", 30.0)] * 20, self.FIXED)
        self.assertAlmostEqual(got["A"][0], 20.0)
        self.assertAlmostEqual(got["A"][1], 40.0)

    def test_eighty_payments_weigh_eighty_percent(self):
        got = learn_ranges([("A", 30.0)] * 80, self.FIXED)
        self.assertAlmostEqual(got["A"][0], 26.0)
        self.assertAlmostEqual(got["A"][1], 34.0)

    def test_negative_amounts_count_as_spent(self):
        got = learn_ranges([("A", -30.0)] * 20, self.FIXED)
        self.assertAlmostEqual(got["A"][0], 20.0)

    def test_unknown_sub_needs_five_payments(self):
        self.assertNotIn("B", learn_ranges([("B", 5.0)] * 4, self.FIXED))
        got = learn_ranges([("B", float(v)) for v in range(1, 21)], self.FIXED)
        self.assertEqual(got["B"], (2.0, 19.0))


if __name__ == "__main__":
    unittest.main()
