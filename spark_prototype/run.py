"""SparkLens: prototype of the categorization cascade and of the dashboard numbers.

    python run.py                    # 1,000 synthetic users, offline mock LLM
    python run.py --users 3000       # bigger simulation
    python run.py --llm open         # real model instead of the mock (sends many requests)
"""
import argparse
import csv
import random
import time
from collections import Counter, defaultdict
from datetime import date
from itertools import groupby
from pathlib import Path

from spark import demo_user, insights
from spark.categorizer import LEVELS, Categorizer
from spark.config import (LLM_BATCH_SIZE, TOKENS_IN_PER_REQUEST, TOKENS_OUT_PER_REQUEST,
                          USER_NOTICE_PROB)
from spark.llm import LLMError, MockLLM, make_llm
from spark.normalize import merchant_name
from spark.synthetic import Population, build_universe, chain_dictionary

from spark import paths

OUT = paths.SIM
MONTH_NAMES = {7: "July", 8: "August", 9: "September", 10: "October", 11: "November"}


def eur(x):
    return ("−" if x < 0 else "") + f"€{abs(x):,.2f}"


def line(char="─", n=78):
    print(char * n)


def simulate(cat, pop, months, rng):
    rows = []
    for year, month in months:
        txs = pop.month(year, month)
        before_req, before_merch = cat.llm_requests, cat.llm_merchants
        t0 = time.perf_counter()
        for _, day_txs in groupby(txs, key=lambda t: t.day):
            day_txs = list(day_txs)
            cat.categorize_day(day_txs)
            for tx in day_txs:   # some users notice a wrong category and fix it
                if tx.amount < 0 and tx.category != tx.truth and rng.random() < USER_NOTICE_PROB:
                    cat.correct(tx.user, tx, tx.truth)
        cat.retrain()            # monthly retraining on everything learned
        secs = time.perf_counter() - t0
        out = [t for t in txs if t.amount < 0]
        by_level = Counter(t.level for t in out)
        ok_level = Counter(t.level for t in out if t.category == t.truth)
        rows.append({
            "mese": MONTH_NAMES[month], "transazioni": len(out),
            **{lv: by_level[lv] for lv in LEVELS},
            "accuratezza": sum(ok_level.values()) / len(out),
            "acc_per_livello": {lv: ok_level[lv] / by_level[lv] for lv in LEVELS if by_level[lv]},
            "esercenti_a_LLM": cat.llm_merchants - before_merch,
            "richieste_LLM": cat.llm_requests - before_req,
            "secondi": secs,
        })
    return rows


def print_simulation(rows, n_users):
    line("═")
    print(f"PART 1 · THE CASCADE ON {n_users:,} SYNTHETIC USERS")
    line("═")
    print("Share of transactions resolved at each level (cheapest to most expensive):\n")
    header = f"{'Level':<28}" + "".join(f"{r['mese']:>12}" for r in rows)
    print(header)
    line()
    for lv in LEVELS:
        print(f"{lv:<28}" + "".join(f"{r[lv] / r['transazioni']:>11.1%} " for r in rows))
    line()
    print(f"{'Transactions':<28}" + "".join(f"{r['transazioni']:>12,}" for r in rows))
    print(f"{'Accuracy':<28}" + "".join(f"{r['accuratezza']:>11.1%} " for r in rows))
    print(f"{'Shops sent to the LLM':<28}" + "".join(f"{r['esercenti_a_LLM']:>12}" for r in rows))
    print(f"{'LLM requests':<28}" + "".join(f"{r['richieste_LLM']:>12}" for r in rows))
    tps = sum(r["transazioni"] for r in rows) / sum(r["secondi"] for r in rows)
    tps_txt = f"{tps:,.0f}"
    print(f"\nSpeed: about {tps_txt} transactions per second on an ordinary CPU, no GPU.")
    first, last = rows[0], rows[-1]
    print(f"The LLM cost is per shop, not per transaction: from {first['esercenti_a_LLM']} shops "
          f"in the first month to {last['esercenti_a_LLM']} in the last, with the same users.")
    tok_in = sum(r["richieste_LLM"] for r in rows) * TOKENS_IN_PER_REQUEST
    tok_out = sum(r["richieste_LLM"] for r in rows) * TOKENS_OUT_PER_REQUEST
    print(f"Estimated LLM volume over {len(rows)} months: ~{tok_in:,} input tokens and ~{tok_out:,} "
          f"output tokens ({LLM_BATCH_SIZE} shops per request).")
    print("For the cost: multiply by the price of the chosen model.")
    print("\nAccuracy by level in the last month:")
    for lv, acc in last["acc_per_livello"].items():
        print(f"  {lv:<28}{acc:>7.1%}")
    print("\nWarning: synthetic data. The percentages show how the mechanism works,")
    print("not how it would perform on real customers: that must be measured in a pilot.")


def run_giulia(cat):
    txs = demo_user.build_transactions()
    opening = demo_user.opening_balance(txs)
    upto_oct = [t for t in txs if t.day <= date(2026, 10, 31)]
    nov = [t for t in txs if t.day > date(2026, 10, 31)]

    for _, day in groupby(upto_oct, key=lambda t: t.day):
        cat.categorize_day(list(day))
    # In October Giulia fixed the hardware store, which the system had got wrong.
    corrections = []
    for tx in reversed(upto_oct):
        if tx.amount < 0 and tx.category != tx.truth and \
                (tx.user, cat.cache_key(tx)) not in cat.personal:
            corrections.append((merchant_name(tx.description), tx.category, tx.truth))
            cat.correct(tx.user, tx, tx.truth)
    for _, day in groupby(nov, key=lambda t: t.day):
        cat.categorize_day(list(day))

    line("═")
    print("PART 2 · GIULIA, THE DASHBOARD USER (today is 18 November 2026)")
    line("═")
    if corrections:
        print("Corrections Giulia made in October:")
        for name, wrong, right in corrections:
            print(f"  {name.title()}: from \"{wrong}\" to \"{right}\"")
        print()

    print("01 · BALANCE")
    recurring = insights.detect_recurring([t for t in txs if t.day <= demo_user.TODAY])
    sts = insights.safe_to_spend(demo_user.BALANCE_TODAY, recurring, demo_user.TODAY)
    print(f"  Account balance              {eur(sts['balance']):>14}")
    print(f"  Fixed costs still due        {eur(-sts['due_total']):>14}")
    print(f"  Safe to spend                {eur(sts['safe']):>14}  "
          f"(until {sts['income_day'] - date.resolution:%d/%m}, about {eur(sts['per_day'])} a day)")

    print("\n02 · NOVEMBER BUDGET (so far)")
    spent = insights.month_spending(txs, 2026, 11, until=demo_user.TODAY)
    for c, b in demo_user.BUDGETS.items():
        flag = "  ← over budget" if spent[c] > b else ""
        print(f"  {c:<24}{eur(spent[c]):>12} / {eur(b)}{flag}")
    print(f"  {'Total':<24}{eur(sum(spent.values())):>12} / {eur(sum(demo_user.BUDGETS.values()))}")
    print("\n  One example per shop in November, with the level that categorized it:")
    seen = set()
    for t in [t for t in nov if t.amount < 0 and t.kind == "card"]:
        if t.acceptor_id in seen:
            continue
        seen.add(t.acceptor_id)
        print(f"  {t.day:%d/%m} {t.description[:30]:<30} {eur(t.amount):>10}  {t.category:<22} [{t.level}]")

    print("\n03 · FIXED COSTS AND SUBSCRIPTIONS (found automatically)")
    for r in recurring:
        if r.direction == "uscita":
            extra = f"  ↑ +{eur(r.price_change)} a month" if r.price_change else ""
            var = " (variable amount)" if r.variable else ""
            print(f"  {r.label:<30}{eur(r.expected):>11}  next {r.next_date:%d/%m}{var}{extra}")
    for r in recurring:
        if r.direction == "income":
            print(f"  Recurring income: {r.label} {eur(r.expected)}, next {r.next_date:%d/%m}")

    print("\n04 · END-OF-MONTH SAVINGS (October close)")
    oct_spent = insights.month_spending(txs, 2026, 10)
    bal_oct = round(opening + sum(t.amount for t in txs if t.day <= date(2026, 10, 31)), 2)
    rec_oct = insights.detect_recurring(upto_oct)
    income = insights.next_income(rec_oct, date(2026, 10, 31))
    due = sum(r.expected for r in rec_oct
              if r.direction == "uscita" and date(2026, 10, 31) < r.next_date < income)
    close = insights.month_close(oct_spent, demo_user.BUDGETS, bal_oct, due)
    print(f"  Budget {eur(sum(demo_user.BUDGETS.values()))}, spent {eur(sum(oct_spent.values()))}, "
          f"left over {eur(close['leftover'])}")
    print(f"  Safety check: balance {eur(bal_oct)}, fixed costs before the next income "
          f"{eur(due)}, margin {eur(close['room'])}")
    print(f"  → {eur(close['to_save'])} moved to the savings pot \"{demo_user.PROFILE['goal']}\" "
          "(default choice, the user can say no)")
    n, euro = insights.delivery_rule(txs, 2026, 11)
    print(f"  Rule \"€2 for every food delivery\": {n} orders in November → +{eur(euro)}")

    print("\n05 · MOMENTS (only with consent, last 60 days)")
    for day, title, text in insights.detect_moments(txs, recurring, demo_user.PROFILE):
        if (demo_user.TODAY - day).days <= 60:
            print(f"  {day:%d/%m}  {title}\n         {text}")
    return txs


def save_outputs(rows, giulia):
    OUT.mkdir(parents=True, exist_ok=True)
    with open(paths.SIM_MONTHLY, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["month", "transactions", *LEVELS, "accuracy", "shops_sent_to_LLM", "LLM_requests"])
        for r in rows:
            w.writerow([r["mese"], r["transazioni"], *[r[lv] for lv in LEVELS],
                        round(r["accuratezza"], 4), r["esercenti_a_LLM"], r["richieste_LLM"]])
    with open(paths.SIM_GIULIA, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date", "type", "description", "amount", "mcc", "category", "level"])
        for t in giulia:
            w.writerow([t.day.isoformat(), t.kind, t.description, f"{t.amount:.2f}", t.mcc,
                        t.category, t.level])
    try:
        from spark.chart import draw
        draw(rows, paths.SIM_CHART)
    except ImportError:
        pass


def main():
    for m in paths.migrate():
        print(f"Renamed {m}")
    ap = argparse.ArgumentParser()
    ap.add_argument("--users", type=int, default=1000)
    ap.add_argument("--merchants", type=int, default=1500)
    ap.add_argument("--llm", choices=["mock", "gemini", "claude", "open", "aperto"], default="mock",
                    help="mock = offline stand-in; open = open model (Groq, vLLM, Ollama...)")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    rng = random.Random(args.seed)
    locals_, chains = build_universe(args.merchants)
    # What the bank already knows: about 30% of local shops categorized in the past.
    seed = {m.acceptor_id: (merchant_name(m.pos), m.mcc, m.truth)
            for m in random.Random(1).sample(locals_, int(len(locals_) * 0.3))}
    if args.llm != "mock":
        try:
            llm = make_llm("aperto" if args.llm == "open" else args.llm)
        except LLMError as e:
            raise SystemExit(f"LLM not available: {e}")
    else:
        llm = MockLLM()
    cat = Categorizer(chain_dictionary(), llm, seed)
    pop = Population(args.users, locals_, chains)

    rows = simulate(cat, pop, [(2026, m) for m in (7, 8, 9, 10)], rng)
    print_simulation(rows, args.users)
    print()
    giulia = run_giulia(cat)
    save_outputs(rows, giulia)
    print(f"\nFiles saved in {OUT}/")


if __name__ == "__main__":
    main()
