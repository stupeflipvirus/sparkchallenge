import contextlib
import io
import unittest
from datetime import date

from real.brands import keyword
from run_real import L_LLM, L_MCC, L_MCC_UNSURE, L_OSM, L_UNK, RealCascade, report_cascade
from spark.synthetic import Tx

PUB = ("Restaurants and bars", "Pubs and cocktail bars")


def card(desc, amount, mcc, hour=12):
    t = Tx("io", date(2026, 11, 1), "card", -amount, desc, mcc=mcc)
    t.hour = hour
    return t


class FakeOSM:
    def __init__(self, hits):
        self.hits = hits                     # description -> (main, sub, name on the map)

    def lookup(self, description):
        return self.hits.get(description)


class FakeLLM:
    model = "fake"

    def __init__(self):
        self.items = []

    def classify_batch(self, items):
        self.items.extend(items)
        return [None] * len(items)


def cascade(txs, answers=None, osm=None, llm=None):
    c = RealCascade(answers or {}, llm)
    c.osm = osm
    c.learn_mcc(txs)
    c.learn_places(txs)
    c.learn_profiles(txs)
    c.learn_mcc_scores(txs)
    return c


def categorized(c, txs):
    for t in txs:
        c.categorize(t)
    return txs[0]


class CascadeMccTest(unittest.TestCase):
    def setUp(self):
        for name in ("TENNIS ROSSI", "LOCALE BRUNI", "GASTRO BIANCHI"):
            self.assertIsNone(keyword(name)[0], f"{name} must reach the MCC level")
            self.assertIsNone(RealCascade({}).brand(name)[1], f"{name} must not be a chain")
        self.confident = [card("GASTRO BIANCHI", 25, "5812", hour=13)] * 3
        self.tennis = [card("TENNIS ROSSI", 20, "5813", hour=18)] * 3
        self.pricey = [card("LOCALE BRUNI", 300, "5813", hour=22)] * 3
        self.osm_other = FakeOSM({"TENNIS ROSSI": ("Health and personal care", "Gym and sport", "Tennis Rossi")})
        self.osm_same = FakeOSM({"LOCALE BRUNI": PUB + ("Locale Bruni",)})

    def test_confident_mcc_decides(self):
        c = cascade(self.confident)
        self.assertFalse(c.mcc_unsure("GASTRO BIANCHI"))
        t = categorized(c, self.confident)
        self.assertEqual((t.category, t.level), ("Restaurants and bars", L_MCC))

    def test_unsure_without_osm_or_llm_is_flagged(self):
        c = cascade(self.tennis)
        self.assertTrue(c.mcc_unsure("TENNIS ROSSI"))
        t = categorized(c, self.tennis)
        self.assertEqual(((t.category, t.sub), t.level), (PUB, L_MCC_UNSURE))

    def test_osm_with_other_category_decides(self):
        c = cascade(self.tennis, osm=self.osm_other)
        t = categorized(c, self.tennis)
        self.assertEqual((t.category, t.level), ("Health and personal care", L_OSM))

    def test_osm_agreeing_does_not_settle_unsure_shop(self):
        answers = {"LOCALE BRUNI | MCC 5813": "Leisure and going out > Clubs and nights out"}
        c = cascade(self.pricey, answers=answers, osm=self.osm_same)
        self.assertTrue(c.mcc_unsure("LOCALE BRUNI"))
        t = categorized(c, self.pricey)
        self.assertEqual((t.category, t.level), ("Leisure and going out", L_LLM))

    def test_osm_agreeing_and_no_llm_answer(self):
        c = cascade(self.pricey, osm=self.osm_same)
        t = categorized(c, self.pricey)
        self.assertEqual(t.level, L_MCC_UNSURE)

    def test_agreeing_osm_does_not_resolve_unsure_shop_for_twins(self):
        c = cascade(self.pricey, osm=self.osm_same)
        self.assertNotIn("LOCALE BRUNI", c.resolved_names(self.pricey))

    def test_disagreeing_osm_resolves_unsure_shop(self):
        c = cascade(self.tennis, osm=self.osm_other)
        self.assertEqual(c.resolved_names(self.tennis)["TENNIS ROSSI"][0], "Health and personal care")

    def test_shop_decided_by_name_is_not_scored(self):
        self.assertIsNotNone(keyword("PIZZERIA ROSA")[0])
        txs = [card("PIZZERIA ROSA", 300, "5813", hour=22)] * 3
        c = cascade(txs)
        self.assertNotIn("PIZZERIA ROSA", c.mcc_scores)

    def test_one_code_per_shop(self):
        txs = [card("CIRCOLO NERI", 20, "9999", hour=18)] * 3 + [card("CIRCOLO NERI", 20, "5813", hour=18)]
        c = cascade(txs)
        categorized(c, txs)
        self.assertEqual({t.level for t in txs}, {L_UNK})

    def test_mcc_off_is_never_unsure(self):
        c = cascade(self.tennis)
        c.use_mcc = False
        self.assertFalse(c.mcc_unsure("TENNIS ROSSI"))

    def test_report_lists_unsure_shops(self):
        c = cascade(self.tennis)
        categorized(c, self.tennis)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            report_cascade(self.tennis, c)
        self.assertIn("Unsure MCC", buf.getvalue())
        self.assertIn("TENNIS ROSSI", buf.getvalue())

    def test_prepare_llm_asks_only_shops_osm_cannot_settle(self):
        txs = self.confident + self.tennis + self.pricey
        osm = FakeOSM({**self.osm_other.hits, **self.osm_same.hits})
        llm = FakeLLM()
        c = cascade(txs, osm=osm, llm=llm)
        c.prepare_llm(txs)
        self.assertEqual([it[0] for it in llm.items], ["LOCALE BRUNI"])
        context = llm.items[0][1]
        self.assertIn("doubtful", context)
        self.assertNotIn("EUR", context)          # no amount leaves without --profile

    def test_profile_sends_amount_reasons(self):
        llm = FakeLLM()
        c = cascade(self.pricey, llm=llm)
        c.send_profile = True
        c.prepare_llm(self.pricey)
        self.assertIn("EUR", llm.items[0][1])


if __name__ == "__main__":
    unittest.main()
