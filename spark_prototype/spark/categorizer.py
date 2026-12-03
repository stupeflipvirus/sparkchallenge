"""The categorization cascade.

Levels, cheapest first. A transaction stops at the first level that answers:
  1. your correction     - this user already fixed this merchant
  2. chain dictionary    - curated brand list (Despar, Netflix, Glovo...)
  3. shop memory         - merchants already resolved once (history, LLM, shared corrections)
  4. transfer/SDD rules  - transfers and direct debits (payment reference, creditor)
  5. MCC                 - the card network's merchant code, when it is unambiguous
  6. ML model            - small classifier on the merchant name + MCC
  7. LLM, at night       - only merchants nobody could resolve, once each, in batches
"""
import re
from collections import Counter, defaultdict

import numpy as np
from scipy.sparse import hstack
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

from .config import (CROWD_VOTES_TO_LEARN, LLM_BATCH_SIZE, MCC_UNAMBIGUOUS,
                     ML_CONFIDENCE_THRESHOLD, SDD_CREDITORS)
from .normalize import merchant_name

LEVELS = ["your correction", "chain dictionary", "shop memory", "transfer/direct debit rules",
          "MCC", "ML model", "LLM (nightly batch)"]

RENT = re.compile(r"\b(AFFITTO|LOCAZIONE|CANONE)\b")


class MerchantModel:
    """Char n-grams of the merchant name + the MCC as a token -> logistic regression."""

    def __init__(self):
        self.name_vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), min_df=1,
                                        sublinear_tf=True)
        self.mcc_vec = TfidfVectorizer(analyzer=lambda s: [s])
        self.clf = LogisticRegression(max_iter=2000, C=4.0)

    def fit(self, names, mccs, labels):
        X = hstack([self.name_vec.fit_transform(names), self.mcc_vec.fit_transform(mccs)])
        self.clf.fit(X, labels)
        return self

    def predict(self, names, mccs):
        X = hstack([self.name_vec.transform(names), self.mcc_vec.transform(mccs)])
        proba = self.clf.predict_proba(X)
        best = proba.argmax(axis=1)
        return [(self.clf.classes_[i], float(proba[r, i])) for r, i in enumerate(best)]


class Categorizer:
    def __init__(self, brand_dict, llm, seed_examples):
        """seed_examples: {cache_key: (name, mcc, category)} already categorized in the past."""
        self.brands = sorted(brand_dict.items(), key=lambda kv: -len(kv[0]))
        self.brand_re = [(re.compile(r"\b" + re.escape(b) + r"\b"), c) for b, c in self.brands]
        self.llm = llm
        self.meta = {}                      # cache_key -> (name, mcc)
        self.cache = {}                     # cache_key -> (category, source)
        self.personal = {}                  # (user, cache_key) -> category
        self.votes = defaultdict(Counter)   # cache_key -> Counter(category)
        self.ml_cache = {}                  # cache_key -> (category, confidence)
        self.brand_memo = {}
        self.pending = defaultdict(list)    # cache_key -> [tx waiting for the LLM]
        self.llm_merchants = 0
        self.llm_requests = 0
        for key, (name, mcc, cat) in seed_examples.items():
            self.meta[key] = (name, mcc)
            self.cache[key] = (cat, "storico")
        self.retrain()

    # ---- helpers -------------------------------------------------------
    def _brand(self, name):
        if name not in self.brand_memo:
            self.brand_memo[name] = next((c for rx, c in self.brand_re if rx.search(name)), None)
        return self.brand_memo[name]

    @staticmethod
    def cache_key(tx):
        return tx.acceptor_id if tx.kind == "card" else tx.counterparty

    def retrain(self):
        """Monthly: learn from everything resolved so far (history, LLM, corrections)."""
        keys = list(self.cache)
        names = [self.meta[k][0] for k in keys]
        mccs = [self.meta[k][1] for k in keys]
        labels = [self.cache[k][0] for k in keys]
        self.model = MerchantModel().fit(names, mccs, labels)
        self.ml_cache.clear()

    # ---- the cascade ---------------------------------------------------
    def categorize_day(self, txs):
        """Categorize one day of transactions, then run the nightly LLM batch."""
        to_ml = []
        for tx in txs:
            if tx.amount >= 0:          # income is not a spending category
                tx.category, tx.level = "Income", "income"
                continue
            key = self.cache_key(tx)
            if (tx.user, key) in self.personal:
                tx.category, tx.level = self.personal[(tx.user, key)], LEVELS[0]
                continue
            if tx.kind == "card":
                name = merchant_name(tx.description)
                self.meta.setdefault(key, (name, tx.mcc))
                brand_cat = self._brand(name)
                if brand_cat:
                    tx.category, tx.level = brand_cat, LEVELS[1]
                    continue
            if key in self.cache:
                tx.category, tx.level = self.cache[key][0], LEVELS[2]
                continue
            if tx.kind == "transfer_out":
                tx.category = "Home and bills" if RENT.search(tx.description) else "Other"
                tx.level = LEVELS[3]
                continue
            if tx.kind == "sdd":
                tx.category, tx.level = SDD_CREDITORS.get(tx.counterparty, "Other"), LEVELS[3]
                continue
            if tx.mcc in MCC_UNAMBIGUOUS:
                tx.category, tx.level = MCC_UNAMBIGUOUS[tx.mcc], LEVELS[4]
                continue
            to_ml.append((tx, key))

        # Level 6: ML, once per merchant, in one vectorized call.
        new_keys = list({k for _, k in to_ml if k not in self.ml_cache})
        if new_keys:
            preds = self.model.predict([self.meta[k][0] for k in new_keys],
                                       [self.meta[k][1] for k in new_keys])
            self.ml_cache.update(zip(new_keys, preds))
        for tx, key in to_ml:
            cat, conf = self.ml_cache[key]
            if conf >= ML_CONFIDENCE_THRESHOLD:
                tx.category, tx.level = cat, LEVELS[5]
            else:
                tx.category, tx.level = "Other", LEVELS[6]   # provisional until tonight
                self.pending[key].append(tx)
        self.nightly_llm()

    def nightly_llm(self):
        """Level 7: unresolved merchants, deduplicated, sent in batches. Result is cached
        for every customer, so the same shop never reaches the LLM twice."""
        keys = list(self.pending)
        for i in range(0, len(keys), LLM_BATCH_SIZE):
            chunk = keys[i:i + LLM_BATCH_SIZE]
            cats = self.llm.classify_batch([self.meta[k] for k in chunk])
            self.llm_requests += 1
            self.llm_merchants += len(chunk)
            for k, cat in zip(chunk, cats):
                self.cache[k] = (cat, "llm")
                for tx in self.pending[k]:
                    tx.category = cat
        self.pending.clear()

    # ---- feedback ------------------------------------------------------
    def correct(self, user, tx, category):
        """A user moves a transaction to another category."""
        key = self.cache_key(tx)
        self.personal[(user, key)] = category
        if tx.kind == "card":
            self.meta.setdefault(key, (merchant_name(tx.description), tx.mcc))
        self.votes[key][category] += 1
        top, n = self.votes[key].most_common(1)[0]
        if n >= CROWD_VOTES_TO_LEARN and top == category and key in self.meta:
            self.cache[key] = (category, "corrections")
