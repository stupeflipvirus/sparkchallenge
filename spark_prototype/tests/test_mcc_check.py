import unittest

from real.brands import keyword
from real.mcc_check import NAME_HINTS, learn_ranges, parse_min_score, score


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

    def test_zero_amounts_are_ignored(self):
        self.assertNotIn("X", learn_ranges([("X", 0.0)] * 6, {}))

    def test_negative_amounts_count_as_spent(self):
        got = learn_ranges([("A", -30.0)] * 20, self.FIXED)
        self.assertAlmostEqual(got["A"][0], 20.0)

    def test_unknown_sub_needs_five_payments(self):
        self.assertNotIn("B", learn_ranges([("B", 5.0)] * 4, self.FIXED))
        got = learn_ranges([("B", float(v)) for v in range(1, 21)], self.FIXED)
        self.assertEqual(got["B"], (2.0, 19.0))


class ScoreTest(unittest.TestCase):
    def test_zero_high_bound_does_not_crash(self):
        s, _ = score("9999", "Other", "X", [5], [], "PUNTO GIALLI", ranges={"X": (0.0, 0.0)})
        self.assertAlmostEqual(s, 0.6)

    def test_zero_amounts_do_not_count_as_payments(self):
        s, _ = score("5814", "Restaurants and bars", "Fast food and street food",
                     [0, 0, 80], [], "PUNTO GIALLI")
        self.assertAlmostEqual(s, 0.6)

    def test_bad_hours_ignored(self):
        s, r = score("5411", "Groceries", "Supermarket", [], [None, 24, 10], "PUNTO GIALLI")
        self.assertAlmostEqual(s, 0.9)
        self.assertEqual(r, [])

    def kinds(self, reasons):
        return [k for k, _ in reasons]

    def test_specific_code_normal_payments(self):
        s, r = score("5411", "Groceries", "Supermarket", [30, 40, 50], [10, 11, 12], "PUNTO GIALLI")
        self.assertAlmostEqual(s, 0.9)
        self.assertEqual(r, [])

    def test_code_without_trust_entry(self):
        s, r = score("9999", "Other", "Services", [], [], "PUNTO GIALLI")
        self.assertAlmostEqual(s, 0.6)

    def test_low_trust_code_is_a_reason(self):
        s, r = score("5813", "Restaurants and bars", "Pubs and cocktail bars", [], [], "LOCALE BRUNI")
        self.assertAlmostEqual(s, 0.35)
        self.assertEqual(self.kinds(r), ["code"])
        self.assertIn("5813", r[0][1])

    def test_amount_four_times_the_max(self):
        s, r = score("5814", "Restaurants and bars", "Fast food and street food",
                     [160, 160, 160], [], "PUNTO GIALLI")
        self.assertAlmostEqual(s, 0.3)
        self.assertEqual(self.kinds(r), ["amount"])
        self.assertIn("160.00 EUR > 40.00 EUR", r[0][1])

    def test_amount_below_the_min(self):
        s, r = score("5812", "Restaurants and bars", "Restaurants and pizzerias",
                     [2, 2, 2], [], "PUNTO GIALLI")
        self.assertAlmostEqual(s, 0.3)
        self.assertIn("< 8.00 EUR", r[0][1])

    def test_amount_penalty_halved_under_three_payments(self):
        s, _ = score("5814", "Restaurants and bars", "Fast food and street food", [80], [], "PUNTO GIALLI")
        self.assertAlmostEqual(s, 0.6)

    def test_amount_in_range_no_penalty(self):
        s, r = score("5814", "Restaurants and bars", "Fast food and street food", [12, 15], [], "PUNTO GIALLI")
        self.assertAlmostEqual(s, 0.7)
        self.assertEqual(r, [])

    def test_learned_ranges_are_used(self):
        s, _ = score("5814", "Restaurants and bars", "Fast food and street food", [160] * 3, [],
                     "PUNTO GIALLI", ranges={"Fast food and street food": (3.0, 200.0)})
        self.assertAlmostEqual(s, 0.7)

    def test_hours_outside(self):
        s, r = score("5411", "Groceries", "Supermarket", [], [2, 3, 10, 11], "PUNTO GIALLI")
        self.assertAlmostEqual(s, 0.75)
        self.assertEqual(r, [("hours", "50% of payments outside usual hours")])

    def test_no_hours_no_penalty(self):
        s, _ = score("5411", "Groceries", "Supermarket", [], [], "PUNTO GIALLI")
        self.assertAlmostEqual(s, 0.9)

    def test_name_hint_conflict(self):
        s, r = score("5813", "Restaurants and bars", "Pubs and cocktail bars", [], [], "TENNIS ROSSI")
        self.assertAlmostEqual(s, 0.0)
        self.assertIn(("name", "name contains 'TENNIS' (Health and personal care)"), r)

    def test_name_hint_same_main_category(self):
        s, _ = score("7997", "Health and personal care", "Gym and sport", [], [], "TENNIS ROSSI")
        self.assertAlmostEqual(s, 0.4)

    def test_osm_disagrees(self):
        s, r = score("5812", "Restaurants and bars", "Restaurants and pizzerias", [], [],
                     "PUNTO GIALLI", osm_main="Shopping")
        self.assertAlmostEqual(s, 0.4)
        self.assertEqual(r, [("osm", "OpenStreetMap says Shopping")])

    def test_osm_agrees(self):
        s, _ = score("5812", "Restaurants and bars", "Restaurants and pizzerias", [], [],
                     "PUNTO GIALLI", osm_main="Restaurants and bars")
        self.assertAlmostEqual(s, 0.8)

    def test_bar_code_stays_unsure_when_osm_agrees(self):
        s, _ = score("5813", "Restaurants and bars", "Pubs and cocktail bars", [], [],
                     "LOCALE BRUNI", osm_main="Restaurants and bars")
        self.assertLess(s, 0.5)

    def test_clamped_to_zero(self):
        s, _ = score("5813", "Restaurants and bars", "Pubs and cocktail bars", [500] * 3, [],
                     "TENNIS ROSSI", osm_main="Health and personal care")
        self.assertEqual(s, 0.0)

    def test_hint_words_are_not_keywords(self):
        for word in NAME_HINTS:
            self.assertIsNone(keyword(word)[0], f"{word} is a keyword: remove it from NAME_HINTS")


class ParseMinScoreTest(unittest.TestCase):
    def test_default_when_missing(self):
        self.assertEqual(parse_min_score(None), 0.5)
        self.assertEqual(parse_min_score(""), 0.5)

    def test_value(self):
        self.assertEqual(parse_min_score(" 0.4 "), 0.4)

    def test_bad_values_fall_back(self):
        self.assertEqual(parse_min_score("abc"), 0.5)
        self.assertEqual(parse_min_score("1.5"), 0.5)


if __name__ == "__main__":
    unittest.main()
