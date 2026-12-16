"""Run the SparkLens cascade on a real Revolut CSV export.

    python run_real.py                  # reads the CSV in input/ (and input/labels_filled.xlsx if present)
    python run_real.py other.csv        # a CSV somewhere else
    python run_real.py --labels file.xlsx   # a labels file somewhere else
    python run_real.py --llm open       # ask an LLM about unknown shops (also gemini, claude, auto)

Without --llm and --osm the whole run stays on this computer.
There is no ML level here: a classifier needs MCC codes and thousands of customers to learn
from, and a single statement has neither.
"""
import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from real.brands import (BRANDS, BUDGET_CATEGORIES, CATEGORIES, NO_SUB, TAXONOMY, find_category,
                         keyword, parse_answer, MCC, mcc_text)
from real.mcc_check import MIN_SCORE, learn_ranges, parse_min_score, score as mcc_score
from real.revolut import load_revolut
from spark import insights
from spark.llm import LLMError
from spark.normalize import merchant_name

from spark import paths
from spark.paths import CORRECTIONS, IN, LLM_CACHE, OSM_DIR
from spark.paths import KNOWN_SHOPS as MEMORY, LABELS_FILLED as LABELS_DEFAULT, REAL as OUT
LLM_LABELS = [f"{m} > {s}" for m, subs in TAXONOMY.items()
              if m not in ("Transfers", "Savings and investments") for s in subs]
L_USER, L_BRAND, L_WORD, L_TWIN, L_MCC, L_MCC_UNSURE, L_OSM, L_RULE, L_LLM, L_UNK = LEVELS = [
    "your correction", "chain dictionary", "keywords", "similar name", "MCC", "MCC (unsure)",
    "OpenStreetMap", "transfer rules", "LLM (once per shop)", "to review"]
INVEST = re.compile(r"\b(SIM|INVEST\w*|BROKER|ETF|DIRECTA|FINECO|DEGIRO|TRADE REPUBLIC|SCALABLE)\b")
RENT = re.compile(r"\b(AFFITTO|LOCAZIONE|CANONE)\b")
DELIVERY = {"DELIVEROO", "GLOVO", "FOODINHO", "JUST EAT", "UBER EATS", "WOLT", "FOODORA"}


def eur(x):
    return ("−" if x < 0 else "") + f"€{abs(x):,.2f}"


def line(c="─", n=78):
    print(c * n)


class RealCascade:
    def __init__(self, answers, llm=None):
        self.brand_re = [(re.compile(r"\b" + re.escape(b) + r"\b"), b, c)
                         for b, c in sorted(BRANDS.items(), key=lambda kv: -len(kv[0]))]
        self.answers = {self.norm_key(k): v for k, v in answers.items()}
        self.llm = llm
        self.personal = {}                  # shop -> main category you chose (level 1)
        self.personal_sub = {}              # shop -> subcategory you chose, when you chose one
        self.asked = set()
        self.twins = {}
        self.use_words = True               # switches for the "what each level adds" table
        self.use_twins = True
        self.use_mcc = True
        self.user_keys = set()
        self.send_profile = False           # --profile: typical amount and hour go to the LLM
        self.profiles = {}
        self.mcc_of = {}                    # shop name -> its most frequent MCC, when the CSV has one
        self.place_of = {}                  # shop name -> "Bolzano, IT", when the data says where
        self.osm = None                     # real.osm.OSMIndex, when --osm is on
        self.osm_hits = {}
        self.mcc_scores = {}                # shop -> (score, [(kind, text)]) of its MCC
        self.mcc_min = MIN_SCORE            # MCC_MIN_SCORE: below it the MCC is "unsure"

    @staticmethod
    def norm_key(key):
        """Clean only the name part of a cache key: 'Bar Roma | MCC 5813 | Bolzano, IT' must keep
        its code and city (merchant_name would drop both)."""
        name, *context = key.split(" | ")
        return " | ".join([merchant_name(name)] + context)

    def osm_hit(self, key, description):
        if not self.osm:
            return None
        if key not in self.osm_hits:
            self.osm_hits[key] = self.osm.lookup(description)
        return self.osm_hits[key]

    def kw(self, name):
        return keyword(name) if self.use_words else (None, None, None)

    def learn_twins(self, txs, remembered=(), resolved=None):
        """Same shop, two names: 'ROSSI MARIO' and 'ROSSI MARIO TABACCHI', 'DA GINO' and
        'PIZZERIA DA GINO'. A name nobody could place inherits the category of a longer
        name, seen in the same statement, that contains all its words and was placed by
        the keywords, OpenStreetMap or the LLM (`resolved`: name -> (main, sub)).
        The shared words must include a distinctive one: 'BAR' or 'TABACCHI' alone is not
        enough, 'ROSSI' or 'GINO' is."""
        self.twins = {}
        names = {merchant_name(t.description) for t in txs if t.kind == "card"}
        by_words = {n: self.kw(n)[:2] for n in names | set(remembered)
                    if not self.brand(n)[1] and self.kw(n)[0]}
        self.known = sorted(by_words)
        if not self.use_twins:
            return
        placed = {**(resolved or {}), **by_words}
        for n in names:
            if n in placed or self.brand(n)[1] or self.kw(n)[0] or len(n.replace(" ", "")) < 5:
                continue
            words = set(n.split())
            if not any(len(w) >= 4 and not keyword(w)[0] for w in words):
                continue                       # only generic words: not enough to say "same shop"
            hits = {cat: other for other, cat in placed.items() if words < set(other.split())}
            if len(hits) == 1:                 # only when all the twins agree
                (main, sub), other = next(iter(hits.items()))
                self.twins[n] = (main, sub, other)

    def learn_mcc(self, txs):
        """Most frequent MCC of each shop (a shop can show different codes now and then)."""
        seen = defaultdict(Counter)
        for t in txs:
            if t.kind == "card" and t.mcc:
                seen[merchant_name(t.description)][t.mcc] += 1
        self.mcc_of = {n: c.most_common(1)[0][0] for n, c in seen.items()}
        return sum(1 for t in txs if t.kind == "card" and t.amount < 0 and t.mcc)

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
            if n in self.personal or self.brand(n)[1] or self.kw(n)[0]:
                continue                    # placed by name: the MCC does not decide it
            main, sub = MCC[code]
            osm = self.osm_hit(n, desc[n])
            self.mcc_scores[n] = mcc_score(code, main, sub, amounts[n], hours[n], n,
                                           osm[0] if osm else None, ranges)
        return sum(1 for n in self.mcc_scores if self.mcc_unsure(n))

    def mcc_unsure(self, key):
        if not self.use_mcc:
            return False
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

    def learn_places(self, txs):
        """Most frequent city (and country) of each shop: context for the LLM, which can then
        tell a pub in Bolzano from one abroad, or recognize a well-known local place."""
        seen = defaultdict(Counter)
        for t in txs:
            place = ", ".join(p for p in (getattr(t, "city", ""), getattr(t, "country", "")) if p)
            if t.kind == "card" and place:
                seen[merchant_name(t.description)][place] += 1
        self.place_of = {n: c.most_common(1)[0][0] for n, c in seen.items()}
        return sum(1 for t in txs if t.kind == "card" and t.amount < 0 and getattr(t, "city", ""))

    def learn_profiles(self, txs):
        """How payments at each shop look: count, typical amount, usual hours. Sent to the
        LLM only with --profile, as a hint for names that say nothing."""
        amounts, hours = defaultdict(list), defaultdict(list)
        for t in txs:
            if t.kind == "card" and t.amount < 0:
                n = merchant_name(t.description)
                amounts[n].append(round(-t.amount, 2))
                if getattr(t, "hour", None) is not None:
                    hours[n].append(t.hour)
        for n, am in amounts.items():
            common, k = Counter(am).most_common(1)[0]
            if k >= 2 and k >= 0.3 * len(am):
                money = f"usually {common:.2f} EUR ({k} of {len(am)})"
            else:
                money = f"median {sorted(am)[len(am) // 2]:.2f} EUR"
            text = f"{len(am)} payment{'s' if len(am) > 1 else ''}, {money}"
            h = sorted(hours.get(n, []))
            if h:
                lo, hi = h[len(h) // 4], h[(3 * len(h)) // 4]
                text += f", mostly {lo:02d}-{hi + 1:02d}h" if lo != hi else f", around {lo:02d}h"
            self.profiles[n] = text

    def mcc_hit(self, key, fallback=False):
        """Category from the MCC table. Shops whose code does not fit their payments
        (mcc_unsure) answer only with fallback=True, after OpenStreetMap and the LLM."""
        if not self.use_mcc:
            return None
        if not fallback and self.mcc_unsure(key):
            return None
        return MCC.get(self.mcc_of.get(key, ""))

    def akey(self, name):
        """Cache key of an LLM answer: the name, plus the MCC and the city when known, so that
        a shop asked once without them is asked again when they become known."""
        code = self.mcc_of.get(name, "") if self.use_mcc else ""
        place = self.place_of.get(name, "")
        return " | ".join([name] + ([f"MCC {code}"] if code else []) + ([place] if place else []))

    def answer(self, name):
        if name in self.user_keys:                        # your own llm_answers.json wins
            return self.answers.get(name)
        return self.answers.get(self.akey(name), self.answers.get(name))

    def resolved_names(self, txs):
        """Names already placed by your corrections, MCC, OpenStreetMap or the LLM: twins can
        inherit from them (correct 'ROSSI MARIO TABACCHI' once and 'ROSSI MARIO' follows)."""
        out = {}
        for t in txs:
            if t.kind != "card":
                continue
            n = merchant_name(t.description)
            if n in self.personal:
                out[n] = (self.personal[n], self.personal_sub.get(n, NO_SUB))
                continue
            hit = self.mcc_hit(n) or (self.osm_hit(n, t.description)
                                      if self.osm_decides(n, t.description) else None)
            main, sub = (hit[0], hit[1]) if hit else parse_answer(self.answer(n))
            if main:
                out[n] = (main, sub)
        return out

    def brand(self, name):
        return next(((b, c) for rx, b, c in self.brand_re if rx.search(name)), (None, None))

    def prepare_llm(self, txs):
        """Nightly batch: shops not in the dictionary are sent once to the real model."""
        if not self.llm:
            return {}
        names = {merchant_name(t.description): t.description for t in txs
                 if t.kind == "card" and t.amount < 0}
        todo = sorted(n for n in set(names) - set(self.personal) - set(self.twins)
                      if self.akey(n) not in self.answers and n not in self.user_keys
                      and not self.brand(n)[1] and not self.kw(n)[0] and not self.mcc_hit(n)
                      and not self.osm_decides(n, names[n]))
        new = {}
        if todo:
            print(f"LLM ({self.llm.model}): {len(todo)} new shops to classify, "
                  f"{(len(todo) + 49) // 50} requests...")
        for i in range(0, len(todo), 50):
            batch = todo[i:i + 50]
            items = [(n, self.mcc_context(n),            # generic codes and doubts too
                      self.profiles.get(n, "") if self.send_profile else "",
                      self.place_of.get(n, "")) for n in batch]
            cats = self.llm.classify_batch(items)
            if getattr(self.llm, "failed", False):
                print(f"  request {i // 50 + 1} failed (cut off or invalid reply): "
                      f"{len(batch)} shops left out, asked again next run.", flush=True)
                continue
            for name, cat in zip(batch, cats):
                new[self.akey(name)] = cat or "?"   # "?" = the model can't tell: don't re-ask
            self.answers.update(new)
        return new

    def categorize(self, tx):
        """Sets tx.category (main), tx.sub (subcategory) and tx.level (who decided)."""
        tx.sub = NO_SUB
        if tx.amount > 0 or tx.kind == "refund":
            tx.category, tx.sub, tx.level = "Income", "Income", "income"
            return
        key = merchant_name(tx.description) if tx.kind == "card" else tx.counterparty
        tx.key = key
        if key in self.personal:
            tx.category, tx.level = self.personal[key], L_USER
            # your subcategory, or the automatic one when the main category agrees with yours
            auto = self.brand(key)[1] or self.kw(key)[:2]
            if self.personal_sub.get(key, NO_SUB) != NO_SUB:
                tx.sub = self.personal_sub[key]
            elif auto and auto[0] == tx.category and auto[1]:
                tx.sub = auto[1]
        elif tx.kind == "fee":
            tx.category, tx.sub, tx.level = "Subscriptions", "Account fees", L_RULE
        elif tx.kind == "transfer_out":
            tx.level = L_RULE
            if INVEST.search(key):
                tx.category, tx.sub = "Savings and investments", "Investments"
            elif RENT.search(key):
                tx.category, tx.sub = "Home and bills", "Rent"
            else:
                tx.category, tx.sub = "Transfers", "Transfers and top-ups"
        else:
            brand, cat = self.brand(key)
            tx.brand = brand
            main, sub, word = self.kw(key)
            if cat:
                (tx.category, tx.sub), tx.level = cat, L_BRAND
            elif main:
                tx.category, tx.sub, tx.level = main, sub, L_WORD
                tx.word = word
            elif key in self.twins:
                tx.category, tx.sub, tx.twin = self.twins[key]
                tx.level = L_TWIN
            elif self.mcc_hit(key):
                (tx.category, tx.sub), tx.level = self.mcc_hit(key), L_MCC
            elif self.osm_decides(key, tx.description):
                tx.category, tx.sub, tx.osm = self.osm_hit(key, tx.description)
                tx.level = L_OSM
            else:
                self.asked.add(key)
                main, sub = parse_answer(self.answer(key))
                fallback = self.mcc_hit(key, fallback=True)
                if main:
                    tx.category, tx.sub, tx.level = main, sub, L_LLM
                elif fallback:                  # unsure MCC, nobody better: table answer, flagged
                    (tx.category, tx.sub) = fallback
                    tx.level = L_MCC_UNSURE
                else:
                    tx.category, tx.level = "To review", L_UNK


# ---------------------------------------------------------------- reporting
def report_cascade(txs, cascade):
    out = [t for t in txs if t.amount < 0]
    card = [t for t in out if t.kind == "card"]
    line("═")
    print(f"PART 1 · THE CASCADE ON YOUR TRANSACTIONS ({txs[0].day:%d/%m/%Y} – {txs[-1].day:%d/%m/%Y})")
    line("═")
    print(f"Outgoing: {len(out)} (of which {len(card)} card payments at "
          f"{len({t.key for t in card})} different shops)\n")
    by_level = Counter(t.level for t in out)
    print(f"{'Level':<28}{'transactions':>12}{'share':>8}")
    for lv in LEVELS:
        print(f"{lv:<28}{by_level[lv]:>12}{by_level[lv] / len(out):>8.1%}")
    print(f"\nShops that reached the LLM level: {len(cascade.asked)} (once each, "
          "then cached)")
    words = Counter((t.word, t.category, t.sub) for t in card if t.level == L_WORD)
    if words:
        print("\nKeywords that decided on their own (the word is enough):")
        for (w, main, sub), n in words.most_common(12):
            print(f"  {w:<26} → {main} › {sub}  ({n} payments)")
    twins = Counter((t.description, t.twin, t.category, t.sub) for t in card if t.level == L_TWIN)
    if twins:
        print("\nRecognised by similar name (same shop, longer name already known):")
        for (desc, other, main, sub), n in twins.most_common(12):
            print(f"  {desc[:24]:<24} = {other[:26]:<26} → {main} › {sub}  ({n})")
    osm = Counter((t.description, t.osm, t.category, t.sub) for t in card if t.level == L_OSM)
    if osm:
        print("\nFound on OpenStreetMap (name on the statement = name on the map):")
        for (desc, place, main, sub), n in osm.most_common(12):
            print(f"  {desc[:24]:<24} = {place[:24]:<24} → {main} › {sub}  ({n})")
    unsure = sorted((s, n, r) for n, (s, r) in cascade.mcc_scores.items()
                    if s < cascade.mcc_min and n not in cascade.twins)
    if unsure:
        final = {t.key: t.level for t in card}
        print(f"\nUnsure MCC: {len(unsure)} shops whose code does not fit their payments:")
        for s, n, reasons in unsure[:12]:
            print(f"  {n[:24]:<24} MCC {cascade.mcc_of[n]}  score {s:.2f}  → {final.get(n, '?')}")
            print(f"      {'; '.join(txt for _, txt in reasons)}")
    unk = Counter(t.description for t in card if t.level == L_UNK)
    if unk:
        print(f"\nTo review: {sum(unk.values())} payments at {len(unk)} shops. Most frequent:")
        for name, n in unk.most_common(8):
            print(f"  {name:<34}{n:>4} times")
        print("  These shops only show the owner's name or a code: the name says nothing.")
        print("  Correct them once and the system remembers.")


def report_money(txs):
    today = txs[-1].day
    balance = next((t.balance for t in reversed(txs) if t.balance is not None), None)
    line("═")
    print(f"PART 2 · THE DASHBOARD FEATURES ON YOUR DATA (today: {today:%d/%m/%Y})")
    line("═")

    rec = insights.detect_recurring(txs)
    print("FIXED COSTS AND RECURRING INCOME (found automatically)")
    if not rec:
        print("  none")
    for r in rec:
        kind = "income " if r.direction == "income" else "expense"
        var = " (variable amount, median estimate)" if r.variable else ""
        print(f"  {kind}  {r.label[:34]:<34}{eur(r.expected):>11}  next {r.next_date:%d/%m}{var}")

    print("\nBALANCE")
    if balance is None:                     # e.g. a card-only feed: no running balance
        print("  no balance column: \"safe to spend\" skipped")
    else:
        sts = insights.safe_to_spend(balance, rec, today)
        print(f"  Account balance              {eur(balance):>12}")
        print(f"  Fixed costs still due        {eur(-sts['due_total']):>12}  (before the next income)")
        print(f"  Safe to spend                {eur(sts['safe']):>12}  until "
              f"{sts['income_day'] - date.resolution:%d/%m} ({sts['days']} days, about "
              f"{eur(sts['per_day'])} a day)")

    months = sorted({(t.day.year, t.day.month) for t in txs})
    full = [m for m in months if m != (today.year, today.month) and m != months[0]]
    if not full:          # less than a full month of data: average over what there is
        full = months
    spend = defaultdict(lambda: defaultdict(float))
    for t in txs:
        if t.amount < 0 and t.category not in ("Transfers", "Savings and investments"):
            spend[(t.day.year, t.day.month)][t.category] += -t.amount
    print(f"\nAVERAGE MONTHLY SPENDING BY CATEGORY (over {len(full)} full months)")
    cats = BUDGET_CATEGORIES + ["Subscriptions", "Home and bills", "To review"]
    avg = {c: sum(spend[m][c] for m in full) / len(full) for c in cats}
    for c in sorted(cats, key=lambda c: -avg[c]):
        if avg[c] > 0:
            print(f"  {c:<26}{eur(avg[c]):>11}   this month so far {eur(spend[(today.year, today.month)][c]):>10}")
    print(f"  {'Total':<26}{eur(sum(avg.values())):>11}")
    print("  A sensible starting budget: these averages, trimmed where you want to save.")

    tree = defaultdict(lambda: defaultdict(float))
    for t in txs:
        if t.amount < 0:
            tree[t.category][t.sub] += -t.amount
    print("\nTOTAL SPENDING BY CATEGORY AND SUBCATEGORY (whole period)")
    for main in sorted(tree, key=lambda m: -sum(tree[m].values())):
        print(f"  {main:<36}{eur(sum(tree[main].values())):>12}")
        for sub, v in sorted(tree[main].items(), key=lambda kv: -kv[1]):
            if sub != main and list(tree[main]) != [NO_SUB]:
                print(f"     › {sub:<32}{eur(v):>12}")

    print("\nSAVINGS AND RULES")
    inv = sum(-t.amount for t in txs if t.category == "Savings and investments")
    print(f"  Put aside in investments over the period: {eur(inv)}")
    orders = [t for t in txs if t.kind == "card" and getattr(t, "brand", None) in DELIVERY]
    per_month = len(orders) / max(1, len(months))
    pm = f"{per_month:.1f}"
    print(f"  Food delivery orders: {len(orders)} in {len(months)} months (about {pm} a month, "
          f"{eur(sum(-t.amount for t in orders))} in total)")
    print(f"  With the rule \"€2 into the piggy bank for every delivery\" you would have saved "
          f"{eur(2 * len(orders))}.")


# ---------------------------------------------------------------- labeling
def write_label_sheet(txs, path):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    card = [t for t in txs if t.kind == "card" and t.amount < 0]
    shops = defaultdict(list)
    for t in card:
        shops[t.description].append(t)
    wb = Workbook()
    ws = wb.active
    ws.title = "Labels"
    head = ["Shop", "Payments", "Total €", "First seen", "Last seen", "Right category"]
    ws.append(head)
    for c in ws[1]:
        c.font = Font(bold=True)
    for name, items in sorted(shops.items(), key=lambda kv: -len(kv[1])):
        ws.append([name, len(items), round(sum(-t.amount for t in items), 2),
                   min(t.day for t in items).isoformat(), max(t.day for t in items).isoformat(), None])
    n = ws.max_row
    lists = wb.create_sheet("Categories")
    for i, c in enumerate(CATEGORIES, 1):
        lists.cell(i, 1, c)
    dv = DataValidation(type="list", formula1=f"=Categories!$A$1:$A${len(CATEGORIES)}", allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"F2:F{n}")
    fill = PatternFill("solid", fgColor="FFF3E3")
    for r in range(2, n + 1):
        ws.cell(r, 6).fill = fill
    for col, w in zip("ABCDEF", [40, 11, 11, 13, 13, 26]):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A2"
    guide = wb.create_sheet("Instructions", 0)
    for row in [
        ["How to fill it in"],
        ["In the 'Labels' sheet, column F, pick from the menu the RIGHT category for each shop."],
        ["Shops with 2 or more payments are enough (they are at the top): they cover almost all spending."],
        ["No need to be perfect: put the one you would use in your own app."],
        [""],
        ["Guidelines"],
        ["Bars, pubs, places where you eat or drink -> Restaurants and bars. Clubs, events, tickets -> Leisure and going out."],
        ["Tobacconists, lotteries, betting -> Tobacco and gambling. Driving school -> Other."],
        ["Gym, drugstore (dm, Rossmann), barber, pharmacy, supplements -> Health and personal care."],
        ["Flights, buses, trains, scooters, taxis -> Transport. Hotels and Booking -> Leisure and going out."],
        [""],
        ["The system works out the subcategory: the main category is enough here."],
        ["Then save it as input/labels_filled.xlsx and run again: python run_real.py"],
    ]:
        guide.append(row)
    guide["A1"].font = Font(bold=True, size=13)
    guide["A6"].font = Font(bold=True)
    guide.column_dimensions["A"].width = 110
    wb.save(path)
    return len(shops)


def export_transactions(txs, labels, path):
    """One row per movement: what the system decided and why, to check by hand."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "Transactions"
    ws.append(["Date", "Type", "Description", "Amount €", "System category", "Subcategory",
               "Level", "Your label", "Right?", "Shop"])
    for c in ws[1]:
        c.font = Font(bold=True)
    red = PatternFill("solid", fgColor="FDECEE")
    for t in txs:
        mine = labels.get(getattr(t, "key", None))
        verdict = "" if not mine else ("yes" if t.category in mine else "NO")
        ws.append([t.day, t.kind, t.description, t.amount, t.category, t.sub, t.level,
                   " or ".join(mine) if mine else "", verdict, getattr(t, "key", "") or ""])
        if verdict == "NO" or t.level == "to review":
            for c in ws[ws.max_row]:
                c.fill = red
    for col, w in zip("ABCDEFGHIJ", [12, 13, 38, 11, 24, 30, 26, 24, 9, 28]):
        ws.column_dimensions[col].width = w
    ws.auto_filter.ref = ws.dimensions
    ws.freeze_panes = "A2"
    wb.save(path)


def load_corrections(cascade):
    """Your corrections from the dashboard become level 1 of the cascade ("your correction")."""
    if not CORRECTIONS.exists():
        return 0
    try:
        data = json.loads(CORRECTIONS.read_text(encoding="utf-8"))
    except ValueError:
        print(f"Warning: input/{CORRECTIONS.name} is not valid JSON, corrections ignored.")
        return 0
    for key, answer in data.items():
        main, sub = parse_answer(answer)
        if main:
            cascade.personal[key] = main
            cascade.personal_sub[key] = sub or NO_SUB
    return len(cascade.personal)


def read_labels(path):
    from openpyxl import load_workbook
    wb = load_workbook(path)
    ws = wb["Labels"] if "Labels" in wb.sheetnames else wb["Etichette"]   # older sheets were Italian
    labels, notes = {}, {}
    for name, *_rest, cat in ws.iter_rows(min_row=2, values_only=True):
        if not name or not cat:
            continue
        # Accept free text too: "Ristoranti e bar - Svago e uscite" means either is fine,
        # "Altro - Benessere personale" means Altro (plus a wish for a new category).
        parts = [p.strip() for p in str(cat).split(" - ")]
        valid = tuple(dict.fromkeys(c for c in (find_category(p, contains=True) for p in parts) if c))
        if valid:
            labels[merchant_name(str(name))] = valid
            extra = [p for p in parts if p and not find_category(p)]
            if extra:
                notes[str(name)] = extra[0]
    return labels, notes


def evaluate(txs, labels, answers, notes=None, cascade_known=(), osm=None, mcc_min=MIN_SCORE):
    all_card = [t for t in txs if t.kind == "card" and t.amount < 0]
    card = [t for t in all_card if t.key in labels]
    line("═")
    print(f"PART 3 · HOW ACCURATE IT IS (on {len(card)} payments at {len(labels)} shops you labelled)")
    line("═")
    print(f"The labelled shops cover {len(card)} of {len(all_card)} payments "
          f"({len(card) / len(all_card):.0%}).\n")
    print("On day one, without any correction from you:")
    resolved = [t for t in card if t.level != L_UNK]
    ok = [t for t in resolved if t.category in labels[t.key]]
    print(f"  categorized automatically {len(resolved) / len(card):>7.1%} of payments")
    print(f"  of these, right           {len(ok) / max(1, len(resolved)):>7.1%}")
    print(f"  right out of all          {len(ok) / len(card):>7.1%}")
    for lv in LEVELS[1:]:
        sub = [t for t in card if t.level == lv]
        if sub and lv != L_UNK:
            good = sum(t.category in labels[t.key] for t in sub)
            print(f"    {lv:<28}{good}/{len(sub)} right ({good / len(sub):.0%})")
    wrong = Counter((t.description, t.category, " or ".join(labels[t.key])) for t in resolved
                    if t.category not in labels[t.key])
    if wrong:
        print("\n  Errors (shop: system → you):")
        for (name, got, want), n in wrong.most_common(10):
            print(f"    {name[:30]:<30} {got} → {want}  ({n} payments)")

    print("\nIf you correct each error the first time you see it, month by month:")
    cas = RealCascade(answers)
    cas.osm = osm
    cas.mcc_min = mcc_min
    cas.learn_mcc(txs)
    cas.learn_places(txs)
    cas.learn_mcc_scores(txs)
    cas.learn_twins(txs, cascade_known, cas.resolved_names(txs))
    per_month = defaultdict(lambda: [0, 0, 0])   # total, right, corrections
    for t in txs:
        if t.kind != "card" or t.amount >= 0:
            continue
        cas.categorize(t)
        if t.key not in labels:
            continue
        m = per_month[(t.day.year, t.day.month)]
        m[0] += 1
        if t.category in labels[t.key]:
            m[1] += 1
        else:
            m[2] += 1
            cas.personal[t.key] = labels[t.key][0]
    print(f"  {'month':<10}{'right':>9}{'corrections':>13}")
    for (y, mo), (tot, right, corr) in sorted(per_month.items()):
        print(f"  {mo:02d}/{y:<7}{right / tot:>9.0%}{corr:>13}")
    total_corr = sum(v[2] for v in per_month.values())
    print(f"  {total_corr} corrections over the whole period.")
    if notes:
        print("\nCategories you added by hand (ideas for customisable categories):")
        for name, note in notes.items():
            print(f"  {name}: {note}")


def main():
    for m in paths.migrate():
        print(f"Renamed {m}")
    ap = argparse.ArgumentParser()
    ap.add_argument("csv", nargs="?", help="Revolut export; default: the only .csv in input/")
    ap.add_argument("--labels", help="default: input/labels_filled.xlsx if it exists")
    ap.add_argument("--osm", action="store_true",
                    help="look up unknown shops in OpenStreetMap data (cities in OSM_CITIES)")
    ap.add_argument("--profile", "--profilo", dest="profilo", action="store_true",
                    help="also send the LLM the typical amount and time of day of unknown shops")
    ap.add_argument("--llm", choices=["none", "gemini", "claude", "open", "auto", "risposte", "aperto"],
                    default="none",
                    help="none = only your hand-written answers; open = open model (Groq, vLLM, Ollama...); "
                         "auto = the provider set in .env (LLM_PROVIDER) or the one with a key")
    args = ap.parse_args()
    args.llm = {"risposte": "none", "open": "aperto"}.get(args.llm, args.llm)
    if not args.csv:
        found = sorted(IN.glob("*.csv"))
        if len(found) != 1:
            ap.error(f"put ONE Revolut .csv export in {IN}/ (found: {len(found)}) "
                     "or pass the path: python run_real.py file.csv")
        args.csv = found[0]
    if not args.labels and LABELS_DEFAULT.exists():
        args.labels = LABELS_DEFAULT
    print(f"Statement: {args.csv}" + (f"\nLabels: {args.labels}" if args.labels else ""))

    txs, skipped = load_revolut(args.csv)
    answers_file = paths.LLM_ANSWERS             # personal: names of the shops you visit
    cached = json.loads(LLM_CACHE.read_text(encoding="utf-8")) if LLM_CACHE.exists() else {}
    answers = {**cached, **(json.loads(answers_file.read_text(encoding="utf-8"))["answers"]
                            if answers_file.exists() else {})}   # your own answers win
    llm = None
    if args.llm != "none":
        from spark.llm import make_llm
        try:
            llm = make_llm(None if args.llm == "auto" else args.llm, labels=LLM_LABELS, unknown=None)
        except LLMError as e:
            sys.exit(f"LLM not available: {e}")
    cascade = RealCascade(answers, llm)
    cascade.user_keys = {merchant_name(k) for k in (
        json.loads(answers_file.read_text(encoding="utf-8"))["answers"] if answers_file.exists() else {})}
    n_corr = load_corrections(cascade)
    with_mcc = cascade.learn_mcc(txs)
    with_city = cascade.learn_places(txs)
    cascade.learn_profiles(txs)
    cascade.send_profile = args.profilo
    if args.osm:
        from real.osm import OSMError, OSMIndex
        from spark.env import load_env
        cities = [c.strip() for c in load_env().get("OSM_CITIES", "Alto Adige").split(",") if c.strip()]
        try:
            cascade.osm = OSMIndex.for_cities(cities, OSM_DIR)
        except OSMError as e:
            sys.exit(f"OpenStreetMap not available: {e}")
    from spark.env import load_env
    cascade.mcc_min = parse_min_score(load_env().get("MCC_MIN_SCORE"))
    cascade.learn_mcc_scores(txs)
    remembered = (json.loads(MEMORY.read_text(encoding="utf-8")) if MEMORY.exists() else [])
    cascade.learn_twins(txs, remembered, cascade.resolved_names(txs))
    try:
        new = cascade.prepare_llm(txs)
    except LLMError as e:
        sys.exit(f"LLM not available: {e}")
    if new:
        OUT.mkdir(parents=True, exist_ok=True)
        LLM_CACHE.write_text(json.dumps({**cached, **new}, ensure_ascii=False, indent=1),
                             encoding="utf-8")
        print(f"Answers saved to {LLM_CACHE.name}: they will not be asked again.\n")
    # second pass: short names can now follow full names the LLM has just recognized
    cascade.learn_twins(txs, remembered, cascade.resolved_names(txs))
    for t in txs:
        cascade.categorize(t)

    print(f"Read {len(txs)} transactions ({skipped} cancelled ones skipped).")
    if n_corr:
        print(f"Your corrections applied: {n_corr} shops (input/{CORRECTIONS.name}).")
    n_card = sum(1 for t in txs if t.kind == "card" and t.amount < 0)
    n_unsure = sum(1 for n in cascade.mcc_scores
                   if cascade.mcc_unsure(n) and n not in cascade.twins)
    print(f"MCC code present in {with_mcc} of {n_card} card payments: "
          + (f"used as a level of the cascade, {n_unsure} shops with an unsure code.\n"
             if with_mcc else
             "no column, MCC level skipped.\n"))
    print(f"Shop city known for {with_city} of {n_card} card payments"
          + (": passed to the LLM as context.\n" if with_city else ".\n"))
    report_cascade(txs, cascade)
    print()
    report_money(txs)
    OUT.mkdir(parents=True, exist_ok=True)
    MEMORY.write_text(json.dumps(cascade.known, ensure_ascii=False, indent=1), encoding="utf-8")
    labels, notes = read_labels(args.labels) if args.labels else ({}, {})
    export_transactions(txs, labels, paths.CATEGORIZED)
    print(f"\nEvery transaction, with category and level, is in {paths.CATEGORIZED}")
    if args.labels:
        print()
        evaluate(txs, labels, cascade.answers, notes, cascade.known, cascade.osm, cascade.mcc_min)
    else:
        n = write_label_sheet(txs, paths.LABELS_SHEET)
        print(f"\nTo measure accuracy: fill in {paths.LABELS_SHEET} ({n} shops), "
              f"save it as {LABELS_DEFAULT} and run again.")


if __name__ == "__main__":
    main()
