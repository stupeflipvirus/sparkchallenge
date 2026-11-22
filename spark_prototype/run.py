"""Spark Money: prototype of the categorization cascade and of the dashboard numbers.

    python run.py                    # 1,000 synthetic users, offline mock LLM
    python run.py --users 3000       # bigger simulation
    python run.py --llm claude       # real model (needs ANTHROPIC_API_KEY, untested here)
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

OUT = Path(__file__).parent / "output" / "simulazione"
MONTH_NAMES = {7: "Luglio", 8: "Agosto", 9: "Settembre", 10: "Ottobre", 11: "Novembre"}


def eur(x):
    s = f"{abs(x):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return ("−" if x < 0 else "") + s + " €"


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
    print(f"PARTE 1 · LA CASCATA SU {n_users:,} UTENTI SINTETICI".replace(",", "."))
    line("═")
    print("Quota di transazioni risolte a ogni livello (dal più economico al più costoso):\n")
    header = f"{'Livello':<24}" + "".join(f"{r['mese']:>12}" for r in rows)
    print(header)
    line()
    for lv in LEVELS:
        print(f"{lv:<24}" + "".join(f"{r[lv] / r['transazioni']:>11.1%} " for r in rows))
    line()
    print(f"{'Transazioni':<24}" + "".join(f"{r['transazioni']:>12,}".replace(",", ".") for r in rows))
    print(f"{'Accuratezza':<24}" + "".join(f"{r['accuratezza']:>11.1%} " for r in rows))
    print(f"{'Esercenti mandati a LLM':<24}" + "".join(f"{r['esercenti_a_LLM']:>12}" for r in rows))
    print(f"{'Richieste LLM':<24}" + "".join(f"{r['richieste_LLM']:>12}" for r in rows))
    tps = sum(r["transazioni"] for r in rows) / sum(r["secondi"] for r in rows)
    tps_txt = f"{tps:,.0f}".replace(",", ".")
    print(f"\nVelocità: circa {tps_txt} transazioni al secondo su un normale processore, senza GPU.")
    first, last = rows[0], rows[-1]
    print(f"Il costo LLM è per esercente, non per transazione: da {first['esercenti_a_LLM']} esercenti "
          f"nel primo mese a {last['esercenti_a_LLM']} nell'ultimo, a parità di utenti.")
    tok_in = sum(r["richieste_LLM"] for r in rows) * TOKENS_IN_PER_REQUEST
    tok_out = sum(r["richieste_LLM"] for r in rows) * TOKENS_OUT_PER_REQUEST
    print(f"Volume LLM stimato nei {len(rows)} mesi: ~{tok_in:,} token in ingresso e ~{tok_out:,} in "
          f"uscita ({LLM_BATCH_SIZE} esercenti per richiesta).".replace(",", "."))
    print("Per il costo: moltiplica per il prezzo del modello scelto.")
    print("\nAccuratezza per livello nell'ultimo mese:")
    for lv, acc in last["acc_per_livello"].items():
        print(f"  {lv:<24}{acc:>7.1%}")
    print("\nAttenzione: dati sintetici. Le percentuali mostrano come funziona il meccanismo,")
    print("non quanto renderebbe sui clienti veri: quelle vanno misurate nel pilota.")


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
    print("PARTE 2 · GIULIA, L'UTENTE DELLA DASHBOARD (oggi è il 18 novembre 2026)")
    line("═")
    if corrections:
        print("Correzioni fatte da Giulia a ottobre:")
        for name, wrong, right in corrections:
            print(f"  {name.title()}: da «{wrong}» a «{right}»")
        print()

    print("01 · SALDO")
    recurring = insights.detect_recurring([t for t in txs if t.day <= demo_user.TODAY])
    sts = insights.safe_to_spend(demo_user.BALANCE_TODAY, recurring, demo_user.TODAY)
    print(f"  Saldo del conto              {eur(sts['balance']):>14}")
    print(f"  Spese fisse ancora da pagare {eur(-sts['due_total']):>14}")
    print(f"  Disponibile da spendere      {eur(sts['safe']):>14}  "
          f"(fino al {sts['income_day'] - date.resolution:%d/%m}, circa {eur(sts['per_day'])} al giorno)")

    print("\n02 · BUDGET DI NOVEMBRE (fino a oggi)")
    spent = insights.month_spending(txs, 2026, 11, until=demo_user.TODAY)
    for c, b in demo_user.BUDGETS.items():
        flag = "  ← sforato" if spent[c] > b else ""
        print(f"  {c:<20}{eur(spent[c]):>12} / {eur(b)}{flag}")
    print(f"  {'Totale':<20}{eur(sum(spent.values())):>12} / {eur(sum(demo_user.BUDGETS.values()))}")
    print("\n  Un esempio per esercente a novembre, con il livello che l'ha categorizzato:")
    seen = set()
    for t in [t for t in nov if t.amount < 0 and t.kind == "card"]:
        if t.acceptor_id in seen:
            continue
        seen.add(t.acceptor_id)
        print(f"  {t.day:%d/%m} {t.description[:30]:<30} {eur(t.amount):>10}  {t.category:<17} [{t.level}]")

    print("\n03 · SPESE FISSE E ABBONAMENTI (trovate da sole)")
    for r in recurring:
        if r.direction == "uscita":
            extra = f"  ↑ +{eur(r.price_change)} al mese" if r.price_change else ""
            var = " (importo variabile)" if r.variable else ""
            print(f"  {r.label:<30}{eur(r.expected):>11}  prossimo {r.next_date:%d/%m}{var}{extra}")
    for r in recurring:
        if r.direction == "entrata":
            print(f"  Entrata ricorrente: {r.label} {eur(r.expected)}, prossima {r.next_date:%d/%m}")

    print("\n04 · RISPARMIO DI FINE MESE (chiusura di ottobre)")
    oct_spent = insights.month_spending(txs, 2026, 10)
    bal_oct = round(opening + sum(t.amount for t in txs if t.day <= date(2026, 10, 31)), 2)
    rec_oct = insights.detect_recurring(upto_oct)
    income = insights.next_income(rec_oct, date(2026, 10, 31))
    due = sum(r.expected for r in rec_oct
              if r.direction == "uscita" and date(2026, 10, 31) < r.next_date < income)
    close = insights.month_close(oct_spent, demo_user.BUDGETS, bal_oct, due)
    print(f"  Budget {eur(sum(demo_user.BUDGETS.values()))}, speso {eur(sum(oct_spent.values()))}, "
          f"avanzato {eur(close['leftover'])}")
    print(f"  Controllo di sicurezza: saldo {eur(bal_oct)}, spese fisse prima della prossima entrata "
          f"{eur(due)}, margine {eur(close['room'])}")
    print(f"  → {eur(close['to_save'])} spostati nel salvadanaio «{demo_user.PROFILE['goal']}» "
          "(scelta predefinita, l'utente può dire no)")
    n, euro = insights.delivery_rule(txs, 2026, 11)
    print(f"  Regola «2 € per ogni consegna a domicilio»: {n} ordini a novembre → +{eur(euro)}")

    print("\n05 · MOMENTI (solo con consenso, ultimi 60 giorni)")
    for day, title, text in insights.detect_moments(txs, recurring, demo_user.PROFILE):
        if (demo_user.TODAY - day).days <= 60:
            print(f"  {day:%d/%m}  {title}\n         {text}")
    return txs


def save_outputs(rows, giulia):
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "simulazione_mensile.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["mese", "transazioni", *LEVELS, "accuratezza", "esercenti_a_LLM", "richieste_LLM"])
        for r in rows:
            w.writerow([r["mese"], r["transazioni"], *[r[lv] for lv in LEVELS],
                        round(r["accuratezza"], 4), r["esercenti_a_LLM"], r["richieste_LLM"]])
    with open(OUT / "giulia_transazioni.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["data", "tipo", "descrizione", "importo", "mcc", "categoria", "livello"])
        for t in giulia:
            w.writerow([t.day.isoformat(), t.kind, t.description, f"{t.amount:.2f}", t.mcc,
                        t.category, t.level])
    try:
        from spark.chart import draw
        draw(rows, OUT / "cascata.png")
    except ImportError:
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--users", type=int, default=1000)
    ap.add_argument("--merchants", type=int, default=1500)
    ap.add_argument("--llm", choices=["mock", "gemini", "claude", "aperto"], default="mock")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    rng = random.Random(args.seed)
    locals_, chains = build_universe(args.merchants)
    # What the bank already knows: about 30% of local shops categorized in the past.
    seed = {m.acceptor_id: (merchant_name(m.pos), m.mcc, m.truth)
            for m in random.Random(1).sample(locals_, int(len(locals_) * 0.3))}
    if args.llm != "mock":
        try:
            llm = make_llm(args.llm)
        except LLMError as e:
            raise SystemExit(f"LLM non disponibile: {e}")
    else:
        llm = MockLLM()
    cat = Categorizer(chain_dictionary(), llm, seed)
    pop = Population(args.users, locals_, chains)

    rows = simulate(cat, pop, [(2026, m) for m in (7, 8, 9, 10)], rng)
    print_simulation(rows, args.users)
    print()
    giulia = run_giulia(cat)
    save_outputs(rows, giulia)
    print(f"\nFile salvati in {OUT}/")


if __name__ == "__main__":
    main()
