"""Run the Spark Money cascade on a real Revolut CSV export.

    python run_real.py                  # reads the CSV in input/ (and input/etichette_compilate.xlsx if present)
    python run_real.py altro.csv        # explicit CSV path
    python run_real.py --labels file.xlsx   # explicit labels file
    python run_real.py --llm gemini     # real LLM for unknown shops (or claude, or auto)

Everything runs locally. With the default (no --llm claude) nothing leaves the computer.
Without MCC codes or a bank-wide history the ML level is skipped: it only makes sense
when trained on thousands of customers.
"""
import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from real.brands import (BRANDS, BUDGET_CATEGORIES, CATEGORIES, NO_SUB, TAXONOMY, find_category,
                         keyword, parse_answer, MCC, MCC_ASK_LLM, mcc_text)
from real.revolut import load_revolut
from spark import insights
from spark.llm import LLMError
from spark.normalize import merchant_name

HERE = Path(__file__).parent
IN = HERE / "input"
OUT = HERE / "output" / "reale"
LABELS_DEFAULT = IN / "etichette_compilate.xlsx"
MEMORY = OUT / "negozi_conosciuti.json"   # shop names placed by keywords, kept between runs
LLM_CACHE = OUT / "risposte_llm_cache.json"  # what the real model answered, never asked twice
CORRECTIONS = IN / "correzioni.json"        # your corrections from the dashboard: {"SHOP": "Main > Sub"}
LLM_LABELS = [f"{m} > {s}" for m, subs in TAXONOMY.items()
              if m not in ("Trasferimenti", "Risparmio e investimenti") for s in subs]
L_USER, L_BRAND, L_WORD, L_TWIN, L_MCC, L_OSM, L_RULE, L_LLM, L_UNK = LEVELS = [
    "correzione utente", "dizionario catene", "parole chiave", "nome simile", "MCC",
    "OpenStreetMap", "regole bonifici", "LLM (1 volta per negozio)", "da verificare"]
OSM_DIR = OUT / "osm"                       # public map data, cached for 30 days
INVEST = re.compile(r"\b(SIM|INVEST\w*|BROKER|ETF|DIRECTA|FINECO|DEGIRO|TRADE REPUBLIC|SCALABLE)\b")
RENT = re.compile(r"\b(AFFITTO|LOCAZIONE|CANONE)\b")
DELIVERY = {"DELIVEROO", "GLOVO", "FOODINHO", "JUST EAT", "UBER EATS", "WOLT", "FOODORA"}


def eur(x):
    s = f"{abs(x):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return ("−" if x < 0 else "") + s + " €"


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
        self.send_profile = False           # --profilo: typical amount and hour go to the LLM
        self.profiles = {}
        self.mcc_of = {}                    # shop name -> its most frequent MCC, when the CSV has one
        self.place_of = {}                  # shop name -> "Bolzano, IT", when the data says where
        self.osm = None                     # real.osm.OSMIndex, when --osm is on
        self.osm_hits = {}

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
        LLM only with --profilo, as a hint for names that say nothing."""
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

    def mcc_hit(self, key, mcc="", fallback=False):
        """Category from the MCC table. Ambiguous codes (MCC_ASK_LLM) answer only with
        fallback=True, after the LLM has had its say."""
        if not self.use_mcc:
            return None
        code = mcc or self.mcc_of.get(key, "")
        if code in MCC_ASK_LLM and not fallback:
            return None
        return MCC.get(code)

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
            hit = self.mcc_hit(n) or self.osm_hit(n, t.description)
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
                      and not self.osm_hit(n, names[n]))
        new = {}
        if todo:
            print(f"LLM ({self.llm.model}): {len(todo)} negozi nuovi da classificare, "
                  f"{(len(todo) + 49) // 50} richieste...")
        for i in range(0, len(todo), 50):
            batch = todo[i:i + 50]
            items = [(n, mcc_text(self.mcc_of.get(n, "")) if self.use_mcc else "",  # generic too
                      self.profiles.get(n, "") if self.send_profile else "",
                      self.place_of.get(n, "")) for n in batch]
            for name, cat in zip(batch, self.llm.classify_batch(items)):
                new[self.akey(name)] = cat or "?"   # "?" = the model can't tell: don't re-ask
            self.answers.update(new)
        return new

    def categorize(self, tx):
        """Sets tx.category (main), tx.sub (subcategory) and tx.level (who decided)."""
        tx.sub = NO_SUB
        if tx.amount > 0 or tx.kind == "refund":
            tx.category, tx.sub, tx.level = "Entrate", "Entrate", "entrata"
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
            tx.category, tx.sub, tx.level = "Abbonamenti", "Canone e commissioni", L_RULE
        elif tx.kind == "transfer_out":
            tx.level = L_RULE
            if INVEST.search(key):
                tx.category, tx.sub = "Risparmio e investimenti", "Investimenti"
            elif RENT.search(key):
                tx.category, tx.sub = "Casa e bollette", "Affitto"
            else:
                tx.category, tx.sub = "Trasferimenti", "Bonifici e ricariche"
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
            elif self.mcc_hit(key, tx.mcc):
                (tx.category, tx.sub), tx.level = self.mcc_hit(key, tx.mcc), L_MCC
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
                else:
                    tx.category, tx.level = "Da verificare", L_UNK


# ---------------------------------------------------------------- reporting
def report_cascade(txs, cascade):
    out = [t for t in txs if t.amount < 0]
    card = [t for t in out if t.kind == "card"]
    line("═")
    print(f"PARTE 1 · LA CASCATA SUI TUOI MOVIMENTI ({txs[0].day:%d/%m/%Y} – {txs[-1].day:%d/%m/%Y})")
    line("═")
    print(f"Uscite: {len(out)} (di cui {len(card)} pagamenti con carta in "
          f"{len({t.key for t in card})} negozi diversi)\n")
    by_level = Counter(t.level for t in out)
    print(f"{'Livello':<28}{'transazioni':>12}{'quota':>8}")
    for lv in LEVELS:
        print(f"{lv:<28}{by_level[lv]:>12}{by_level[lv] / len(out):>8.1%}")
    print(f"\nNegozi passati dal livello LLM: {len(cascade.asked)} (una volta sola ciascuno, "
          "poi restano in cache)")
    words = Counter((t.word, t.category, t.sub) for t in card if t.level == L_WORD)
    if words:
        print("\nParole chiave che hanno deciso da sole (la parola basta):")
        for (w, main, sub), n in words.most_common(12):
            print(f"  {w:<26} → {main} › {sub}  ({n} pagamenti)")
    twins = Counter((t.description, t.twin, t.category, t.sub) for t in card if t.level == L_TWIN)
    if twins:
        print("\nRiconosciuti per nome simile (stesso negozio, nome più completo già noto):")
        for (desc, other, main, sub), n in twins.most_common(12):
            print(f"  {desc[:24]:<24} = {other[:26]:<26} → {main} › {sub}  ({n})")
    osm = Counter((t.description, t.osm, t.category, t.sub) for t in card if t.level == L_OSM)
    if osm:
        print("\nTrovati su OpenStreetMap (nome dell'estratto = nome sulla mappa):")
        for (desc, place, main, sub), n in osm.most_common(12):
            print(f"  {desc[:24]:<24} = {place[:24]:<24} → {main} › {sub}  ({n})")
    unk = Counter(t.description for t in card if t.level == L_UNK)
    if unk:
        print(f"\nDa verificare: {sum(unk.values())} pagamenti in {len(unk)} negozi. I più frequenti:")
        for name, n in unk.most_common(8):
            print(f"  {name:<34}{n:>4} volte")
        print("  Sono negozi col solo nome del proprietario o una sigla: dal nome non si capisce.")
        print("  Basta correggerli una volta e il sistema se li ricorda.")


def report_money(txs):
    today = txs[-1].day
    balance = next((t.balance for t in reversed(txs) if t.balance is not None), None)
    line("═")
    print(f"PARTE 2 · LE FUNZIONI DELLA DASHBOARD SUI TUOI DATI (oggi: {today:%d/%m/%Y})")
    line("═")

    rec = insights.detect_recurring(txs)
    print("SPESE FISSE ED ENTRATE RICORRENTI (trovate da sole)")
    if not rec:
        print("  nessuna")
    for r in rec:
        kind = "entrata" if r.direction == "entrata" else "uscita "
        var = " (importo variabile, stima sulla mediana)" if r.variable else ""
        print(f"  {kind}  {r.label[:34]:<34}{eur(r.expected):>11}  prossima {r.next_date:%d/%m}{var}")

    print("\nSALDO")
    if balance is None:                     # e.g. a card-only feed: no running balance
        print("  colonna del saldo assente: «disponibile da spendere» saltato")
    else:
        sts = insights.safe_to_spend(balance, rec, today)
        print(f"  Saldo del conto              {eur(balance):>12}")
        print(f"  Spese fisse da pagare        {eur(-sts['due_total']):>12}  (prima della prossima entrata)")
        print(f"  Disponibile da spendere      {eur(sts['safe']):>12}  fino al "
              f"{sts['income_day'] - date.resolution:%d/%m} ({sts['days']} giorni, circa "
              f"{eur(sts['per_day'])} al giorno)")

    months = sorted({(t.day.year, t.day.month) for t in txs})
    full = [m for m in months if m != (today.year, today.month) and m != months[0]]
    if not full:          # less than a full month of data: average over what there is
        full = months
    spend = defaultdict(lambda: defaultdict(float))
    for t in txs:
        if t.amount < 0 and t.category not in ("Trasferimenti", "Risparmio e investimenti"):
            spend[(t.day.year, t.day.month)][t.category] += -t.amount
    print(f"\nSPESA MEDIA AL MESE PER CATEGORIA (su {len(full)} mesi completi)")
    cats = BUDGET_CATEGORIES + ["Abbonamenti", "Casa e bollette", "Da verificare"]
    avg = {c: sum(spend[m][c] for m in full) / len(full) for c in cats}
    for c in sorted(cats, key=lambda c: -avg[c]):
        if avg[c] > 0:
            print(f"  {c:<22}{eur(avg[c]):>11}   questo mese finora {eur(spend[(today.year, today.month)][c]):>10}")
    print(f"  {'Totale':<22}{eur(sum(avg.values())):>11}")
    print("  Un budget di partenza sensato: queste medie, da limare dove vuoi risparmiare.")

    tree = defaultdict(lambda: defaultdict(float))
    for t in txs:
        if t.amount < 0:
            tree[t.category][t.sub] += -t.amount
    print("\nSPESA TOTALE PER CATEGORIA E SOTTOCATEGORIA (tutto il periodo)")
    for main in sorted(tree, key=lambda m: -sum(tree[m].values())):
        print(f"  {main:<36}{eur(sum(tree[main].values())):>12}")
        for sub, v in sorted(tree[main].items(), key=lambda kv: -kv[1]):
            if sub != main and list(tree[main]) != [NO_SUB]:
                print(f"     › {sub:<32}{eur(v):>12}")

    print("\nRISPARMIO E REGOLE")
    inv = sum(-t.amount for t in txs if t.category == "Risparmio e investimenti")
    print(f"  Messi da parte negli investimenti nel periodo: {eur(inv)}")
    orders = [t for t in txs if t.kind == "card" and getattr(t, "brand", None) in DELIVERY]
    per_month = len(orders) / max(1, len(months))
    pm = f"{per_month:.1f}".replace(".", ",")
    print(f"  Ordini a domicilio: {len(orders)} in {len(months)} mesi (circa {pm} al mese, "
          f"{eur(sum(-t.amount for t in orders))} in totale)")
    print(f"  Con la regola «2 € nel salvadanaio per ogni consegna» avresti messo da parte "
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
    ws.title = "Etichette"
    head = ["Negozio", "Pagamenti", "Totale €", "Prima volta", "Ultima volta", "Categoria giusta"]
    ws.append(head)
    for c in ws[1]:
        c.font = Font(bold=True)
    for name, items in sorted(shops.items(), key=lambda kv: -len(kv[1])):
        ws.append([name, len(items), round(sum(-t.amount for t in items), 2),
                   min(t.day for t in items).isoformat(), max(t.day for t in items).isoformat(), None])
    n = ws.max_row
    lists = wb.create_sheet("Categorie")
    for i, c in enumerate(CATEGORIES, 1):
        lists.cell(i, 1, c)
    dv = DataValidation(type="list", formula1=f"=Categorie!$A$1:$A${len(CATEGORIES)}", allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"F2:F{n}")
    fill = PatternFill("solid", fgColor="FFF3E3")
    for r in range(2, n + 1):
        ws.cell(r, 6).fill = fill
    for col, w in zip("ABCDEF", [40, 11, 11, 13, 13, 26]):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A2"
    guide = wb.create_sheet("Istruzioni", 0)
    for row in [
        ["Come compilare"],
        ["Nel foglio 'Etichette', colonna F, scegli dal menu la categoria GIUSTA di ogni negozio."],
        ["Bastano i negozi con 2 o più pagamenti (sono in cima): coprono quasi tutte le spese."],
        ["Non serve essere perfetti: metti quella che useresti tu nella tua app."],
        [""],
        ["Linee guida"],
        ["Bar, pub, locali dove bevi o mangi -> Ristoranti e bar. Discoteche, eventi, biglietti -> Svago e uscite."],
        ["Tabaccherie, lotterie, scommesse -> Tabacchi e giochi. Autoscuola -> Altro."],
        ["Palestra, drogheria (dm, Rossmann), barbiere, farmacia, integratori -> Benessere personale."],
        ["Voli, bus, treni, monopattini, taxi -> Trasporti. Hotel e Booking -> Svago e uscite."],
        [""],
        ["La sottocategoria la deduce il sistema: qui basta la categoria principale."],
        ["Poi salvalo come input/etichette_compilate.xlsx e rilancia: python run_real.py"],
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
    ws.title = "Transazioni"
    ws.append(["Data", "Tipo", "Descrizione", "Importo €", "Categoria del sistema", "Sottocategoria",
               "Livello", "Tua etichetta", "Giusto?", "Negozio"])
    for c in ws[1]:
        c.font = Font(bold=True)
    red = PatternFill("solid", fgColor="FDECEE")
    for t in txs:
        mine = labels.get(getattr(t, "key", None))
        verdict = "" if not mine else ("sì" if t.category in mine else "NO")
        ws.append([t.day, t.kind, t.description, t.amount, t.category, t.sub, t.level,
                   " o ".join(mine) if mine else "", verdict, getattr(t, "key", "") or ""])
        if verdict == "NO" or t.level == "da verificare":
            for c in ws[ws.max_row]:
                c.fill = red
    for col, w in zip("ABCDEFGHIJ", [12, 13, 38, 11, 24, 30, 26, 24, 9, 28]):
        ws.column_dimensions[col].width = w
    ws.auto_filter.ref = ws.dimensions
    ws.freeze_panes = "A2"
    wb.save(path)


def load_corrections(cascade):
    """Your corrections from the dashboard become level 1 of the cascade (correzione utente)."""
    if not CORRECTIONS.exists():
        return 0
    try:
        data = json.loads(CORRECTIONS.read_text(encoding="utf-8"))
    except ValueError:
        print(f"Attenzione: input/{CORRECTIONS.name} non è un JSON valido, correzioni ignorate.")
        return 0
    for key, answer in data.items():
        main, sub = parse_answer(answer)
        if main:
            cascade.personal[key] = main
            cascade.personal_sub[key] = sub or NO_SUB
    return len(cascade.personal)


def read_labels(path):
    from openpyxl import load_workbook
    ws = load_workbook(path)["Etichette"]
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


def evaluate(txs, labels, answers, notes=None, cascade_known=(), osm=None):
    all_card = [t for t in txs if t.kind == "card" and t.amount < 0]
    card = [t for t in all_card if t.key in labels]
    line("═")
    print(f"PARTE 3 · QUANTO CI AZZECCA (su {len(card)} pagamenti di {len(labels)} negozi etichettati da te)")
    line("═")
    print(f"I negozi etichettati coprono {len(card)} pagamenti su {len(all_card)} "
          f"({len(card) / len(all_card):.0%}).\n")
    print("Il primo giorno, senza nessuna tua correzione:")
    resolved = [t for t in card if t.level != L_UNK]
    ok = [t for t in resolved if t.category in labels[t.key]]
    print(f"  categorizzati da soli    {len(resolved) / len(card):>7.1%} dei pagamenti")
    print(f"  di questi, giusti        {len(ok) / max(1, len(resolved)):>7.1%}")
    print(f"  giusti sul totale        {len(ok) / len(card):>7.1%}")
    for lv in LEVELS[1:]:
        sub = [t for t in card if t.level == lv]
        if sub and lv != L_UNK:
            good = sum(t.category in labels[t.key] for t in sub)
            print(f"    {lv:<28}{good}/{len(sub)} giusti ({good / len(sub):.0%})")
    wrong = Counter((t.description, t.category, " o ".join(labels[t.key])) for t in resolved
                    if t.category not in labels[t.key])
    if wrong:
        print("\n  Errori (negozio: sistema → tu):")
        for (name, got, want), n in wrong.most_common(10):
            print(f"    {name[:30]:<30} {got} → {want}  ({n} pagamenti)")

    print("\nSe correggi ogni errore la prima volta che lo vedi, mese per mese:")
    cas = RealCascade(answers)
    cas.osm = osm
    cas.learn_mcc(txs)
    cas.learn_places(txs)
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
    print(f"  {'mese':<10}{'giusti':>9}{'correzioni':>12}")
    for (y, mo), (tot, right, corr) in sorted(per_month.items()):
        print(f"  {mo:02d}/{y:<7}{right / tot:>9.0%}{corr:>12}")
    total_corr = sum(v[2] for v in per_month.values())
    print(f"  In tutto {total_corr} correzioni in tutto il periodo.")
    if notes:
        print("\nCategorie che hai aggiunto a mano (idee per categorie personalizzabili):")
        for name, note in notes.items():
            print(f"  {name}: {note}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv", nargs="?", help="export Revolut; default: l'unico .csv in input/")
    ap.add_argument("--labels", help="default: input/etichette_compilate.xlsx se esiste")
    ap.add_argument("--osm", action="store_true",
                    help="cerca i negozi sconosciuti nei dati di OpenStreetMap (città in OSM_CITIES)")
    ap.add_argument("--profilo", action="store_true",
                    help="manda all'LLM anche importo tipico e orario dei negozi sconosciuti")
    ap.add_argument("--llm", choices=["risposte", "gemini", "claude", "aperto", "auto"], default="risposte",
                    help="auto = il provider scelto nel .env (LLM_PROVIDER) o quello con la chiave")
    args = ap.parse_args()
    if not args.csv:
        found = sorted(IN.glob("*.csv"))
        if len(found) != 1:
            ap.error(f"metti UN solo export Revolut .csv in {IN}/ (trovati: {len(found)}) "
                     "oppure passa il percorso: python run_real.py file.csv")
        args.csv = found[0]
    if not args.labels and LABELS_DEFAULT.exists():
        args.labels = LABELS_DEFAULT
    print(f"Estratto: {args.csv}" + (f"\nEtichette: {args.labels}" if args.labels else ""))

    txs, skipped = load_revolut(args.csv)
    answers_file = IN / "llm_answers.json"        # personal: names of the shops you visit
    cached = json.loads(LLM_CACHE.read_text(encoding="utf-8")) if LLM_CACHE.exists() else {}
    answers = {**cached, **(json.loads(answers_file.read_text(encoding="utf-8"))["answers"]
                            if answers_file.exists() else {})}   # your own answers win
    llm = None
    if args.llm != "risposte":
        from spark.llm import make_llm
        try:
            llm = make_llm(None if args.llm == "auto" else args.llm, labels=LLM_LABELS, unknown=None)
        except LLMError as e:
            sys.exit(f"LLM non disponibile: {e}")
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
            sys.exit(f"OpenStreetMap non disponibile: {e}")
    remembered = (json.loads(MEMORY.read_text(encoding="utf-8")) if MEMORY.exists() else [])
    cascade.learn_twins(txs, remembered, cascade.resolved_names(txs))
    try:
        new = cascade.prepare_llm(txs)
    except LLMError as e:
        sys.exit(f"LLM non disponibile: {e}")
    if new:
        OUT.mkdir(parents=True, exist_ok=True)
        LLM_CACHE.write_text(json.dumps({**cached, **new}, ensure_ascii=False, indent=1),
                             encoding="utf-8")
        print(f"Risposte salvate in {LLM_CACHE.name}: la prossima volta non si richiedono.\n")
    # second pass: short names can now follow full names the LLM has just recognized
    cascade.learn_twins(txs, remembered, cascade.resolved_names(txs))
    for t in txs:
        cascade.categorize(t)

    print(f"Letti {len(txs)} movimenti ({skipped} annullati scartati).")
    if n_corr:
        print(f"Correzioni tue applicate: {n_corr} negozi (input/{CORRECTIONS.name}).")
    n_card = sum(1 for t in txs if t.kind == "card" and t.amount < 0)
    print(f"Codice MCC presente in {with_mcc} pagamenti con carta su {n_card}: "
          + ("lo uso come livello della cascata.\n" if with_mcc else
             "colonna assente, livello MCC saltato.\n"))
    print(f"Città del negozio nota per {with_city} pagamenti con carta su {n_card}"
          + (": la passo all'LLM come contesto.\n" if with_city else ".\n"))
    report_cascade(txs, cascade)
    print()
    report_money(txs)
    OUT.mkdir(parents=True, exist_ok=True)
    MEMORY.write_text(json.dumps(cascade.known, ensure_ascii=False, indent=1), encoding="utf-8")
    labels, notes = read_labels(args.labels) if args.labels else ({}, {})
    export_transactions(txs, labels, OUT / "transazioni_categorizzate.xlsx")
    print(f"\nOgni transazione, con categoria e livello, è in {OUT / 'transazioni_categorizzate.xlsx'}")
    if args.labels:
        print()
        evaluate(txs, labels, cascade.answers, notes, cascade.known, cascade.osm)
    else:
        n = write_label_sheet(txs, OUT / "etichette.xlsx")
        print(f"\nPer misurare l'accuratezza: compila {OUT / 'etichette.xlsx'} ({n} negozi), "
              f"salvalo come {LABELS_DEFAULT} e rilancia.")


if __name__ == "__main__":
    main()
