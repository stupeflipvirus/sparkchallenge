# MCC Confidence Check Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Score how believable each shop's MCC is and, when the score is low, let OpenStreetMap (if it disagrees) or the LLM decide, falling back to the MCC with a new "MCC (unsure)" level.

**Architecture:** A new pure module `real/mcc_check.py` holds the tables and the scoring (no I/O, no LLM). `run_real.py` computes one score per shop before the cascade (`learn_mcc_scores`), and `mcc_hit`, `prepare_llm` and `categorize` consult it. The dashboard shows the new level among cases to review.

**Tech Stack:** Python 3.10+ standard library only (`statistics`, `math`, `unittest`). No new dependency.

**Spec:** `docs/superpowers/specs/2026-11-25-mcc-confidence-design.md`

**Conventions for this repo:**
- Run every command from `spark_prototype/`.
- Tests: `python3 -m unittest discover -s tests -t . -v`
- Commit messages: no `Co-Authored-By` line.
- Privacy: never put real shop names, places or the CSV file name in code, tests, docs or commits. Test data uses invented names (`TENNIS ROSSI`, `LOCALE BRUNI`, `GASTRO BIANCHI`).

---

## File structure

| File | Action | Responsibility |
|---|---|---|
| `real/mcc_check.py` | Create | Tables (`MCC_TRUST`, `FIXED_RANGES`, `HOURS`, `NAME_HINTS`), `learn_ranges`, `score`, `parse_min_score` |
| `tests/__init__.py` | Create | Makes `tests` a package for `unittest discover` |
| `tests/test_mcc_check.py` | Create | Unit tests of the module |
| `tests/test_cascade_mcc.py` | Create | `RealCascade` with fake OSM and fake LLM |
| `real/brands.py` | Modify `:301-304` | Remove `MCC_ASK_LLM` |
| `run_real.py` | Modify | New level, `learn_mcc_scores`, `mcc_unsure`, `osm_overrides`, `osm_decides`, `mcc_context`; wire into `mcc_hit`, `prepare_llm`, `categorize`, report, `main`, `evaluate` |
| `dashboard.py` | Modify `:319` | Sort "MCC (unsure)" shops first, with "to review" |
| `dashboard.html` | Modify `:734` | Orange badge for "MCC (unsure)" |
| `.env.example` | Modify | Document `MCC_MIN_SCORE` |
| `README.md` | Modify (section "MCC code") | Explain the check |

---

### Task 0: Baseline of the real CSV

Records today's result so Task 8 can prove nothing changes on a CSV without MCC.

**Files:** none in the repo (scratch file only).

- [ ] **Step 1: Run the cascade and save the levels**

`output/real/` is in `.gitignore`, so the scratch files never reach git.

```bash
mkdir -p output/real/_check
python3 run_real.py > output/real/_check/before.txt
python3 - <<'EOF' > output/real/_check/before_levels.txt
import openpyxl
from spark import paths
ws = openpyxl.load_workbook(paths.CATEGORIZED, read_only=True).active
for row in ws.iter_rows(values_only=True):
    print(row[:7])
EOF
wc -l output/real/_check/before_levels.txt
```

Expected: the run ends without error, the levels file has one line per transaction plus the header.

---

### Task 1: Module skeleton and `learn_ranges`

**Files:**
- Create: `real/mcc_check.py`
- Create: `tests/__init__.py`
- Create: `tests/test_mcc_check.py`

- [ ] **Step 1: Write the failing tests**

`tests/__init__.py`: empty file.

`tests/test_mcc_check.py`:

```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m unittest discover -s tests -t . -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'real.mcc_check'`

- [ ] **Step 3: Write the module with tables and `learn_ranges`**

`real/mcc_check.py`:

```python
"""Is the MCC believable for this shop? A score from 0 to 1, computed once per shop.

The MCC decides a shop only when the name says nothing. Many codes are generic or set
carelessly by the acquirer, so before trusting one the script checks it against what the
payments look like: typical amount, time of day, words in the name, OpenStreetMap.
A low score sends the shop to OpenStreetMap or the LLM instead (see run_real.py).
Pure logic: no files, no network.
"""
import math
import sys
from collections import defaultdict
from statistics import median

DEFAULT_TRUST = 0.6      # codes in the MCC table without an entry in MCC_TRUST
LOW_TRUST = 0.5          # below this the code alone is a reason for doubt
MIN_SCORE = 0.5          # default of MCC_MIN_SCORE in .env
K = 20                   # payments after which your history weighs as much as the table

# How much a code alone says about the shop.
MCC_TRUST = {
    # one kind of shop per code
    "5411": 0.9, "5912": 0.9, "5541": 0.9, "5542": 0.9, "5993": 0.9, "4111": 0.9,
    "4112": 0.9, "4511": 0.9, "7523": 0.9, "8043": 0.9, "5462": 0.8, "5441": 0.8,
    "5814": 0.7, "5812": 0.7, "5811": 0.6, "5499": 0.6,
    # codes that cover places of different kinds
    "5813": 0.4,     # bars and pubs, but also clubs and associations with a bar
    "7997": 0.4,     # gyms, but also any club with members
    "5964": 0.4,     # direct marketing: any online shop
    "8299": 0.3,     # "educational services": a catch-all
    "7210": 0.5, "7211": 0.5, "7216": 0.5,
}

# Plausible amount of one payment, in EUR, per subcategory of the MCC table.
FIXED_RANGES = {
    "Supermarket": (1.0, 250.0),
    "Grocery and corner shops": (0.5, 80.0),
    "Bakery and pastry": (0.5, 40.0),
    "Butcher and deli": (2.0, 120.0),
    "Restaurants and pizzerias": (8.0, 150.0),
    "Fast food and street food": (3.0, 40.0),
    "Pubs and cocktail bars": (2.0, 80.0),
    "Tobacconist": (1.0, 100.0),
    "Pharmacy": (2.0, 150.0),
    "Drugstore and cosmetics": (1.0, 120.0),
    "Barber and beauty": (10.0, 150.0),
    "Gym and sport": (5.0, 120.0),
    "Public transport": (1.0, 100.0),
    "Trains and coaches": (2.0, 200.0),
    "Taxi and ride sharing": (5.0, 120.0),
    "Fuel": (10.0, 150.0),
    "Parking and tolls": (0.5, 60.0),
    "Flights": (20.0, 1500.0),
    "Travel and accommodation": (30.0, 2000.0),
    "Cinema, museums and shows": (5.0, 80.0),
    "Video streaming": (3.0, 30.0),
}

# Hours of the day (0-23) when payments are plausible. Subcategories not listed: no check.
HOURS = {
    "Supermarket": set(range(7, 22)),
    "Bakery and pastry": set(range(5, 20)),
    "Restaurants and pizzerias": set(range(11, 16)) | set(range(18, 24)) | {0},
    "Fast food and street food": set(range(10, 24)) | set(range(0, 4)),
    "Pubs and cocktail bars": set(range(10, 24)) | set(range(0, 5)),
    "Barber and beauty": set(range(8, 20)),
}

# Weak words in a shop name and the main category they suggest. Only words that are NOT
# keywords (real/brands.py): a keyword decides the shop before the MCC level is reached.
NAME_HINTS = {
    "TENNIS": "Health and personal care", "CALCIO": "Health and personal care",
    "VOLLEY": "Health and personal care", "GOLF": "Health and personal care",
    "VEREIN": "Health and personal care",
    "MEDICO": "Health and personal care", "ARZT": "Health and personal care",
    "PRAXIS": "Health and personal care", "DENTISTA": "Health and personal care",
    "AMBULATORIO": "Health and personal care",
    "OFFICINA": "Transport", "AUTOFFICINA": "Transport", "WERKSTATT": "Transport",
    "GOMMISTA": "Transport",
    "SCUOLA": "Other", "SCHULE": "Other",
}


def _pct(values, q):
    """Nearest-rank percentile of an already sorted list."""
    return values[round(q * (len(values) - 1))]


def learn_ranges(samples, fixed=FIXED_RANGES, k=K):
    """samples: (subcategory, amount) of payments placed by a reliable level (your
    corrections, chain dictionary, keywords). -> {subcategory: (low, high)}.
    Each bound is w * yours + (1 - w) * fixed, with w = n / (n + k)."""
    by_sub = defaultdict(list)
    for sub, amount in samples:
        by_sub[sub].append(abs(amount))
    out = dict(fixed)
    for sub, amounts in by_sub.items():
        amounts.sort()
        n = len(amounts)
        low, high = _pct(amounts, 0.05), _pct(amounts, 0.95)
        if sub in fixed:
            w = n / (n + k)
            f_low, f_high = fixed[sub]
            out[sub] = (w * low + (1 - w) * f_low, w * high + (1 - w) * f_high)
        elif n >= 5:
            out[sub] = (low, high)
    return out
```

(`math`, `sys` and `median` are used in Tasks 2 and 3.)

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m unittest discover -s tests -t . -v`
Expected: 5 tests, OK

- [ ] **Step 5: Commit**

```bash
git add real/mcc_check.py tests/__init__.py tests/test_mcc_check.py
git commit -m "feat: MCC check tables and amount ranges learned from history"
```

---

### Task 2: `score`

**Files:**
- Modify: `real/mcc_check.py` (append)
- Modify: `tests/test_mcc_check.py` (append class)

- [ ] **Step 1: Write the failing tests**

Add to the imports of `tests/test_mcc_check.py`:

```python
from real.brands import keyword
from real.mcc_check import NAME_HINTS, score
```

Append before `if __name__ == "__main__":`:

```python
class ScoreTest(unittest.TestCase):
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
        self.assertAlmostEqual(s, 0.4)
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

    def test_clamped_to_zero(self):
        s, _ = score("5813", "Restaurants and bars", "Pubs and cocktail bars", [500] * 3, [],
                     "TENNIS ROSSI", osm_main="Health and personal care")
        self.assertEqual(s, 0.0)

    def test_hint_words_are_not_keywords(self):
        for word in NAME_HINTS:
            self.assertIsNone(keyword(word)[0], f"{word} is a keyword: remove it from NAME_HINTS")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m unittest discover -s tests -t . -v`
Expected: FAIL with `ImportError: cannot import name 'score' from 'real.mcc_check'`

- [ ] **Step 3: Implement `score`**

Append to `real/mcc_check.py`:

```python
def score(code, main, sub, amounts, hours, name, osm_main=None, ranges=FIXED_RANGES):
    """How believable `code` (-> main, sub in the MCC table) is for one shop.
    amounts: its payments (sign ignored); hours: their hours of the day, empty if unknown;
    name: merchant_name of the shop; osm_main: main category OpenStreetMap found, or None.
    -> (score 0..1, [(kind, text)]) with kind in code, amount, hours, name, osm."""
    s = MCC_TRUST.get(code, DEFAULT_TRUST)
    reasons = []
    if s < LOW_TRUST:
        reasons.append(("code", f"MCC {code} covers different kinds of places"))
    amounts = [abs(a) for a in amounts if a]
    if amounts and sub in ranges:
        low, high = ranges[sub]
        m = median(amounts)
        if m > high or m < low:
            bound = high if m > high else low
            penalty = min(0.4, 0.2 * abs(math.log2(m / bound)))
            if len(amounts) < 3:
                penalty /= 2
            s -= penalty
            sign = ">" if m > high else "<"
            reasons.append(("amount", f"median amount {m:.2f} EUR {sign} {bound:.2f} EUR ({sub})"))
    if hours and sub in HOURS:
        off = sum(h not in HOURS[sub] for h in hours) / len(hours)
        if off:
            s -= 0.3 * off
            reasons.append(("hours", f"{off:.0%} of payments outside usual hours"))
    word = next((w for w in name.split() if NAME_HINTS.get(w, main) != main), None)
    if word:
        s -= 0.4
        reasons.append(("name", f"name contains '{word}' ({NAME_HINTS[word]})"))
    if osm_main:
        if osm_main != main:
            s -= 0.3
            reasons.append(("osm", f"OpenStreetMap says {osm_main}"))
        else:
            s += 0.1
    return round(min(1.0, max(0.0, s)), 3), reasons
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m unittest discover -s tests -t . -v`
Expected: 21 tests, OK

- [ ] **Step 5: Commit**

```bash
git add real/mcc_check.py tests/test_mcc_check.py
git commit -m "feat: score how believable a shop's MCC is"
```

---

### Task 3: `parse_min_score`

**Files:**
- Modify: `real/mcc_check.py` (append)
- Modify: `tests/test_mcc_check.py` (append class)

- [ ] **Step 1: Write the failing tests**

Add `parse_min_score` to the `from real.mcc_check import ...` line, then append:

```python
class ParseMinScoreTest(unittest.TestCase):
    def test_default_when_missing(self):
        self.assertEqual(parse_min_score(None), 0.5)
        self.assertEqual(parse_min_score(""), 0.5)

    def test_value(self):
        self.assertEqual(parse_min_score(" 0.4 "), 0.4)

    def test_bad_values_fall_back(self):
        self.assertEqual(parse_min_score("abc"), 0.5)
        self.assertEqual(parse_min_score("1.5"), 0.5)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m unittest discover -s tests -t . -v`
Expected: FAIL with `ImportError: cannot import name 'parse_min_score'`

- [ ] **Step 3: Implement**

Append to `real/mcc_check.py`:

```python
def parse_min_score(raw):
    """MCC_MIN_SCORE from .env -> float in 0..1; a wrong value warns and uses MIN_SCORE."""
    if raw is None or not str(raw).strip():
        return MIN_SCORE
    try:
        value = float(str(raw).strip())
    except ValueError:
        value = -1.0
    if not 0.0 <= value <= 1.0:
        print(f"MCC_MIN_SCORE={raw!r} is not a number between 0 and 1: using {MIN_SCORE}.",
              file=sys.stderr)
        return MIN_SCORE
    return value
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m unittest discover -s tests -t . -v`
Expected: 24 tests, OK (two warnings printed on stderr are expected)

- [ ] **Step 5: Commit**

```bash
git add real/mcc_check.py tests/test_mcc_check.py
git commit -m "feat: read MCC_MIN_SCORE safely"
```

---

### Task 4: Scores in `RealCascade` and the new order

**Files:**
- Modify: `run_real.py:20-35` (imports, levels), `:47-67` (`__init__`), `:112-119` (after `learn_mcc`), `:155-163` (`mcc_hit`), `:197-218` (`prepare_llm`), `:258-273` (`categorize`)
- Modify: `real/brands.py:301-304`
- Create: `tests/test_cascade_mcc.py`

- [ ] **Step 1: Write the failing tests**

`tests/test_cascade_mcc.py`:

```python
import unittest
from datetime import date

from real.brands import keyword
from run_real import L_LLM, L_MCC, L_MCC_UNSURE, L_OSM, RealCascade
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m unittest discover -s tests -t . -v`
Expected: FAIL with `ImportError: cannot import name 'L_MCC_UNSURE' from 'run_real'`

- [ ] **Step 3: Remove `MCC_ASK_LLM` from `real/brands.py`**

Delete these lines (around `:301-304`):

```python
# Codes the table can't settle alone: the same code covers places of different kinds.
# They go to the LLM together with the name ("DISCO PUB X" + 5813 is a club, "BAR X" + 5813
# a bar); the table answer is used only if the LLM can't tell or there is no LLM.
MCC_ASK_LLM = {"5813"}
```

- [ ] **Step 4: Imports and levels in `run_real.py`**

Replace:

```python
from real.brands import (BRANDS, BUDGET_CATEGORIES, CATEGORIES, NO_SUB, TAXONOMY, find_category,
                         keyword, parse_answer, MCC, MCC_ASK_LLM, mcc_text)
```

with:

```python
from real.brands import (BRANDS, BUDGET_CATEGORIES, CATEGORIES, NO_SUB, TAXONOMY, find_category,
                         keyword, parse_answer, MCC, mcc_text)
from real.mcc_check import MIN_SCORE, learn_ranges, parse_min_score, score as mcc_score
```

Replace:

```python
L_USER, L_BRAND, L_WORD, L_TWIN, L_MCC, L_OSM, L_RULE, L_LLM, L_UNK = LEVELS = [
    "your correction", "chain dictionary", "keywords", "similar name", "MCC",
    "OpenStreetMap", "transfer rules", "LLM (once per shop)", "to review"]
```

with:

```python
L_USER, L_BRAND, L_WORD, L_TWIN, L_MCC, L_MCC_UNSURE, L_OSM, L_RULE, L_LLM, L_UNK = LEVELS = [
    "your correction", "chain dictionary", "keywords", "similar name", "MCC", "MCC (unsure)",
    "OpenStreetMap", "transfer rules", "LLM (once per shop)", "to review"]
```

- [ ] **Step 5: State in `__init__`**

After `self.osm_hits = {}` add:

```python
        self.mcc_scores = {}                # shop -> (score, [(kind, text)]) of its MCC
        self.mcc_min = MIN_SCORE            # MCC_MIN_SCORE: below it the MCC is "unsure"
```

- [ ] **Step 6: New methods, right after `learn_mcc`**

```python
    def reliable_sub(self, name):
        """Subcategory placed by a level that does not depend on the MCC: your correction,
        the chain dictionary or the keywords. These payments teach the normal amounts."""
        if name in self.personal:
            sub = self.personal_sub.get(name)
            return sub if sub and sub != NO_SUB else None
        cat = self.brand(name)[1]
        if cat:
            return cat[1]
        return self.kw(name)[1]

    def learn_mcc_scores(self, txs):
        """One score per shop whose MCC is in the table (real/mcc_check.py). Call after
        learn_mcc, the corrections and OpenStreetMap. -> number of unsure shops."""
        self.mcc_scores = {}
        if not self.use_mcc or not self.mcc_of:
            return 0
        amounts, hours, desc, samples = defaultdict(list), defaultdict(list), {}, []
        for t in txs:
            if t.kind != "card" or t.amount >= 0:
                continue
            n = merchant_name(t.description)
            amounts[n].append(-t.amount)
            desc.setdefault(n, t.description)
            if getattr(t, "hour", None) is not None:
                hours[n].append(t.hour)
            sub = self.reliable_sub(n)
            if sub:
                samples.append((sub, -t.amount))
        ranges = learn_ranges(samples)
        for n, code in self.mcc_of.items():
            if code not in MCC or n not in amounts:
                continue
            main, sub = MCC[code]
            osm = self.osm_hit(n, desc[n])
            self.mcc_scores[n] = mcc_score(code, main, sub, amounts[n], hours[n], n,
                                           osm[0] if osm else None, ranges)
        return sum(1 for n in self.mcc_scores if self.mcc_unsure(n))

    def mcc_unsure(self, key):
        got = self.mcc_scores.get(key)
        return got is not None and got[0] < self.mcc_min

    def osm_overrides(self, key, description):
        """Unsure shop and OpenStreetMap names a different main category: OSM decides.
        An OSM hit that agrees with the MCC does not settle the doubt."""
        if not self.mcc_unsure(key):
            return False
        hit = self.osm_hit(key, description)
        table = MCC.get(self.mcc_of.get(key, ""))
        return bool(hit and table and hit[0] != table[0])

    def osm_decides(self, key, description):
        """OpenStreetMap places the shop: any hit for a normal shop, only a disagreeing
        one for a shop with an unsure MCC."""
        if not self.osm_hit(key, description):
            return False
        return not self.mcc_unsure(key) or self.osm_overrides(key, description)

    def mcc_context(self, name):
        """What the LLM receives next to the name: the code in words and, for an unsure
        code, why. Amount and hours reasons only with --profile (no amount leaves otherwise)."""
        text = mcc_text(self.mcc_of.get(name, "")) if self.use_mcc else ""
        if self.mcc_unsure(name):
            allowed = {"code", "name", "osm"} | ({"amount", "hours"} if self.send_profile else set())
            why = [txt for kind, txt in self.mcc_scores[name][1] if kind in allowed]
            text += "; doubtful" + (": " + ", ".join(why) if why else "")
        return text
```

- [ ] **Step 7: `mcc_hit`**

Replace the whole method:

```python
    def mcc_hit(self, key, mcc="", fallback=False):
        """Category from the MCC table. Ambiguous codes (MCC_ASK_LLM) answer only with
        fallback=True, after the LLM has had its say."""
        if not self.use_mcc:
            return None
        code = mcc or self.mcc_of.get(key, "")
        if code in MCC_ASK_LLM and not fallback:
            return None
        return MCC.get(code)
```

with:

```python
    def mcc_hit(self, key, mcc="", fallback=False):
        """Category from the MCC table. Shops whose code does not fit their payments
        (mcc_unsure) answer only with fallback=True, after OpenStreetMap and the LLM."""
        if not self.use_mcc:
            return None
        if not fallback and self.mcc_unsure(key):
            return None
        return MCC.get(mcc or self.mcc_of.get(key, ""))
```

- [ ] **Step 8: `prepare_llm`**

Replace:

```python
                      and not self.brand(n)[1] and not self.kw(n)[0] and not self.mcc_hit(n)
                      and not self.osm_hit(n, names[n]))
```

with:

```python
                      and not self.brand(n)[1] and not self.kw(n)[0] and not self.mcc_hit(n)
                      and not self.osm_decides(n, names[n]))
```

Replace:

```python
            items = [(n, mcc_text(self.mcc_of.get(n, "")) if self.use_mcc else "",  # generic too
```

with:

```python
            items = [(n, self.mcc_context(n),            # generic codes and doubts too
```

- [ ] **Step 9: `categorize`**

Replace:

```python
            elif self.osm_hit(key, tx.description):
                tx.category, tx.sub, tx.osm = self.osm_hit(key, tx.description)
                tx.level = L_OSM
            else:
                self.asked.add(key)
                main, sub = parse_answer(self.answer(key))
                fallback = self.mcc_hit(key, tx.mcc, fallback=True)
                if main:
                    tx.category, tx.sub, tx.level = main, sub, L_LLM
                elif fallback:                  # ambiguous MCC, LLM silent: table answer
                    (tx.category, tx.sub), tx.level = fallback, L_MCC
```

with:

```python
            elif self.osm_decides(key, tx.description):
                tx.category, tx.sub, tx.osm = self.osm_hit(key, tx.description)
                tx.level = L_OSM
            else:
                self.asked.add(key)
                main, sub = parse_answer(self.answer(key))
                fallback = self.mcc_hit(key, tx.mcc, fallback=True)
                if main:
                    tx.category, tx.sub, tx.level = main, sub, L_LLM
                elif fallback:                  # unsure MCC, nobody better: table answer, flagged
                    (tx.category, tx.sub) = fallback
                    tx.level = L_MCC_UNSURE if self.mcc_unsure(key) else L_MCC
```

- [ ] **Step 10: Run tests to verify they pass**

Run: `python3 -m unittest discover -s tests -t . -v`
Expected: 31 tests, OK

- [ ] **Step 11: Commit**

```bash
git add real/brands.py run_real.py tests/test_cascade_mcc.py
git commit -m "feat: unsure MCC goes to OpenStreetMap or the LLM before the table"
```

---

### Task 5: Wire into `main`, `evaluate` and the report

**Files:**
- Modify: `run_real.py` (`report_cascade` around `:306`, `evaluate` around `:504-534`, `main` around `:603-637`)

- [ ] **Step 1: Report section**

In `report_cascade`, right before the line `unk = Counter(t.description for t in card if t.level == L_UNK)`, add:

```python
    unsure = sorted((s, n, r) for n, (s, r) in cascade.mcc_scores.items() if s < cascade.mcc_min)
    if unsure:
        final = {t.key: t.level for t in card}
        print(f"\nUnsure MCC: {len(unsure)} shops whose code does not fit their payments:")
        for s, n, reasons in unsure[:12]:
            print(f"  {n[:24]:<24} MCC {cascade.mcc_of[n]}  score {s:.2f}  → {final.get(n, '?')}")
            print(f"      {'; '.join(txt for _, txt in reasons)}")
```

- [ ] **Step 2: `evaluate`**

Change the signature:

```python
def evaluate(txs, labels, answers, notes=None, cascade_known=(), osm=None):
```

to:

```python
def evaluate(txs, labels, answers, notes=None, cascade_known=(), osm=None, mcc_min=MIN_SCORE):
```

Replace:

```python
    cas.osm = osm
    cas.learn_mcc(txs)
    cas.learn_places(txs)
```

with:

```python
    cas.osm = osm
    cas.mcc_min = mcc_min
    cas.learn_mcc(txs)
    cas.learn_places(txs)
    cas.learn_mcc_scores(txs)
```

and the call in `main`:

```python
        evaluate(txs, labels, cascade.answers, notes, cascade.known, cascade.osm)
```

with:

```python
        evaluate(txs, labels, cascade.answers, notes, cascade.known, cascade.osm, cascade.mcc_min)
```

- [ ] **Step 3: `main`**

Right after the `if args.osm:` block (after its `sys.exit(f"OpenStreetMap not available: {e}")`), add at the same indentation as `if args.osm:`:

```python
    from spark.env import load_env
    cascade.mcc_min = parse_min_score(load_env().get("MCC_MIN_SCORE"))
    n_unsure = cascade.learn_mcc_scores(txs)
```

Replace:

```python
          + ("used as a level of the cascade.\n" if with_mcc else
```

with:

```python
          + (f"used as a level of the cascade, {n_unsure} shops with an unsure code.\n"
             if with_mcc else
```

- [ ] **Step 4: Run all tests and the script**

Run: `python3 -m unittest discover -s tests -t . -v && python3 run_real.py > output/real/_check/after.txt && echo run-ok`
Expected: 31 tests OK, then `run-ok`

- [ ] **Step 5: Commit**

```bash
git add run_real.py
git commit -m "feat: report unsure MCC shops and read MCC_MIN_SCORE"
```

---

### Task 6: Dashboard

**Files:**
- Modify: `dashboard.py:319`
- Modify: `dashboard.html:734`

- [ ] **Step 1: Sort unsure shops with the ones to review**

In `dashboard.py` replace:

```python
                        key=lambda v: (v["level"] not in ("to review", "da verificare"), -v["n"], -v["total"])),
```

with:

```python
                        key=lambda v: (v["level"] not in ("to review", "da verificare", "MCC (unsure)"),
                                       -v["n"], -v["total"])),
```

- [ ] **Step 2: Orange badge**

In `dashboard.html` replace:

```js
    const mine = C[x.key], lv = tr(x.level) === "to review" ? "unk" : tr(x.level) === "your correction" ? "mine" : "";
```

with:

```js
    const mine = C[x.key], lv = ["to review", "MCC (unsure)"].includes(tr(x.level)) ? "unk" : tr(x.level) === "your correction" ? "mine" : "";
```

- [ ] **Step 3: Check the dashboard still loads**

Run: `python3 -c "import dashboard" && echo import-ok`
Expected: `import-ok`. If a dashboard server is running, restart it and open http://127.0.0.1:8765: the page loads and "Fix categories" lists shops as before.

- [ ] **Step 4: Commit**

```bash
git add dashboard.py dashboard.html
git commit -m "feat: dashboard lists unsure MCC shops among cases to review"
```

---

### Task 7: Docs

**Files:**
- Modify: `.env.example` (after the `OSM_CITIES` block)
- Modify: `README.md` (section `## MCC code (if the CSV has it)`, before `## Shop city`)

- [ ] **Step 1: `.env.example`**

After the line `OSM_CITIES=Alto Adige` add:

```

# MCC check: below this score (0-1) a shop's MCC is "unsure" and OpenStreetMap or the LLM
# decide first. Higher = more shops checked, more LLM requests.
# MCC_MIN_SCORE=0.5
```

- [ ] **Step 2: README**

At the end of the section `## MCC code (if the CSV has it)`, right before `## Shop city (context for the LLM)`, add:

```markdown
### When the MCC does not fit (unsure MCC)

Codes are often generic or set carelessly, so before the MCC decides a shop the script gives
it a score from 0 to 1 (`real/mcc_check.py`):

- how much the code alone says (`5411` supermarket: high; `5813` bars and clubs: low);
- the shop's median amount against the normal range for that subcategory: a fixed table at
  first, then more and more your own history (payments placed by corrections, chains and
  keywords; weight `n / (n + 20)`);
- the hours of the payments, when the CSV has them;
- weak words in the name that point elsewhere (`TENNIS` with a bar code);
- OpenStreetMap, when on: agreeing adds, disagreeing subtracts.

Below `MCC_MIN_SCORE` (default 0.5, in `.env`) the shop is unsure: OpenStreetMap decides if it
finds a different category, otherwise the LLM is asked with the reasons, otherwise the MCC is
used with level **MCC (unsure)**, shown in the dashboard among the cases to review. The report
lists every unsure shop with its score and reasons. Amounts and hours reach the LLM only with
`--profile`.
```

- [ ] **Step 3: Commit**

```bash
git add .env.example README.md
git commit -m "docs: explain the MCC check and MCC_MIN_SCORE"
```

---

### Task 8: Regression on the real CSV

The real Revolut export has no MCC: categories and levels must be identical to Task 0.

- [ ] **Step 1: Compare**

```bash
python3 run_real.py > output/real/_check/after.txt
python3 - <<'EOF' > output/real/_check/after_levels.txt
import openpyxl
from spark import paths
ws = openpyxl.load_workbook(paths.CATEGORIZED, read_only=True).active
for row in ws.iter_rows(values_only=True):
    print(row[:7])
EOF
diff output/real/_check/before_levels.txt output/real/_check/after_levels.txt && echo levels-identical
diff output/real/_check/before.txt output/real/_check/after.txt
```

Expected: `levels-identical`. The report diff shows only one added line in the levels table, `MCC (unsure)` with 0 transactions.

- [ ] **Step 2: Full test suite**

Run: `python3 -m unittest discover -s tests -t . -v`
Expected: 31 tests, OK

- [ ] **Step 3: Scrub before any push**

Run: `git diff origin/main --stat && (git diff origin/main | grep -nE "^\+.*(\.csv\b|@)" || echo clean)`
Expected: `clean`. Then read the diff once by eye for real shop names, places or trips: only the
invented test names may appear. Do not push without the user's go-ahead.
