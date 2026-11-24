"""Synthetic merchants and transactions. Everything here is invented test data."""
import calendar
import random
from dataclasses import dataclass, field
from datetime import date

import numpy as np

from .config import MCC_UNAMBIGUOUS, SDD_CREDITORS

MONTHS_IT = ["", "GENNAIO", "FEBBRAIO", "MARZO", "APRILE", "MAGGIO", "GIUGNO", "LUGLIO",
             "AGOSTO", "SETTEMBRE", "OTTOBRE", "NOVEMBRE", "DICEMBRE"]

CITIES = ["BOLZANO", "BZ", "MERANO", "BRESSANONE", "TRENTO", "LAIVES"]

SURNAMES = ["ROSSI", "BIANCHI", "FERRARI", "GRUBER", "PICHLER", "HUBER", "MAIR", "HOFER",
            "KOFLER", "RIZZI", "ROMANO", "COLOMBO", "RICCI", "MARINO", "GRECO", "BRUNO",
            "GALLO", "CONTI", "COSTA", "MANCINI", "LOMBARDI", "MORETTI", "BARBIERI",
            "FONTANA", "SANTORO", "MARIANI", "RINALDI", "CARUSO", "FABBRI", "EGGER",
            "THALER", "WIESER", "OBERHOFER", "KERSCHBAUMER", "PIRCHER", "PLATTNER",
            "GASSER", "MESSNER", "LANZ", "LADURNER", "PRADER", "TSCHURTSCHENTHALER",
            "PERKMANN", "STAFFLER", "WALDNER", "NIEDERMAIR", "ZANON", "DALPIAZ", "VALENTINI"]
WORDS = ["STELLA", "CENTRO", "ALPI", "DOLOMITI", "LAURIN", "WALTHER", "TALVERA", "ROSENGARTEN",
         "ARCADE", "GOLD", "NORD", "PICCOLO", "SOLE", "LUNA", "ZONA", "VIOLA", "AURORA",
         "PORTICI", "DUOMO", "PIAVE", "GRIES", "OLTRISARCO", "RENON", "VIRGOLO", "ISARCO"]
LEGAL = ["SRL", "SNC", "SAS", "KG", "OHG", "& C."]

# kind -> (true category, [(mcc, weight)], hint words that may appear in the name)
LOCAL_KINDS = {
    "panificio": ("Groceries", [("5462", .6), ("5499", .4)],
                  ["PANIFICIO", "PAN", "FORNO", "BAECKEREI"]),
    "alimentari": ("Groceries", [("5411", .5), ("5499", .5)],
                   ["ALIMENTARI", "MARKET", "MINIMARKET", "FRUTTA"]),
    "macelleria": ("Groceries", [("5422", .6), ("5499", .4)],
                   ["MACELLERIA", "METZGEREI"]),
    "ristorante": ("Restaurants and bars", [("5812", .85), ("5813", .15)],
                   ["RISTORANTE", "TRATTORIA", "OSTERIA", "PIZZERIA", "GASTHAUS"]),
    "bar": ("Restaurants and bars", [("5813", .6), ("5812", .2), ("5814", .2)],
            ["BAR", "CAFFE", "CAFE", "GELATERIA", "PASTICCERIA", "KONDITOREI"]),
    "pub": ("Leisure and going out", [("5813", .8), ("7999", .2)],
            ["PUB", "DISCO", "CLUB", "LOUNGE", "BIRRERIA"]),
    "svago": ("Leisure and going out", [("7999", .5), ("7933", .2), ("7922", .3)],
              ["BOWLING", "ESCAPE", "KARTING", "TEATRO", "LASERGAME"]),
    "trasporti": ("Transport", [("5541", .5), ("7523", .3), ("4121", .2)],
                  ["CARBURANTI", "PARCHEGGIO", "PARK", "TAXI", "GARAGE"]),
    "negozio": ("Shopping", [("5651", .3), ("5999", .4), ("5661", .1), ("5941", .1), ("5251", .1)],
                ["ABBIGLIAMENTO", "CALZATURE", "SPORT", "FERRAMENTA", "LIBRERIA", "BOUTIQUE", "MODA"]),
    "servizi": ("Other", [("7299", .6), ("5999", .4)],
                ["PARRUCCHIERE", "LAVANDERIA", "FRISEUR", "COPISTERIA", "TABACCHI"]),
}
KIND_WEIGHTS = {"panificio": 8, "alimentari": 10, "macelleria": 4, "ristorante": 14, "bar": 18,
                "pub": 6, "svago": 4, "trasporti": 6, "negozio": 18, "servizi": 12}

AMOUNTS = {  # (min, max) per transaction, EUR
    "Groceries": (3, 70), "Restaurants and bars": (2, 45), "Leisure and going out": (6, 40),
    "Transport": (2, 60), "Shopping": (8, 90), "Other": (3, 40),
}

# brand pattern (used by the dictionary), POS template, MCC, category, flags
CHAINS = [
    ("DESPAR", "POS DESPAR {n} {city}", "5411", "Groceries", ""),
    ("EUROSPAR", "POS EUROSPAR {n} {city}", "5411", "Groceries", ""),
    ("INTERSPAR", "POS INTERSPAR {n} {city}", "5411", "Groceries", ""),
    ("MPREIS", "POS MPREIS {n} {city}", "5411", "Groceries", ""),
    ("LIDL", "POS LIDL ITALIA {n} {city}", "5411", "Groceries", ""),
    ("ALDI", "POS ALDI {n} {city}", "5411", "Groceries", ""),
    ("PENNY MARKET", "POS PENNY MARKET {n} {city}", "5411", "Groceries", ""),
    ("CONAD", "POS CONAD {n} {city}", "5411", "Groceries", ""),
    ("MCDONALD", "POS MCDONALD'S {n} {city}", "5814", "Restaurants and bars", ""),
    ("BURGER KING", "POS BURGER KING {n} {city}", "5814", "Restaurants and bars", ""),
    ("GLOVO", "GLOVO*{code} MILANO", "5814", "Restaurants and bars", "delivery"),
    ("DELIVEROO", "DELIVEROO*{code}", "5814", "Restaurants and bars", "delivery"),
    ("JUST EAT", "JUST EAT*{code}", "5814", "Restaurants and bars", "delivery"),
    ("SASA", "SASA BOLZANO BIGLIETTI {n}", "4111", "Transport", ""),
    ("TRENITALIA", "TRENITALIA {code}", "4112", "Transport", ""),
    ("ENI", "POS ENI STATION {n} {city}", "5541", "Transport", ""),
    ("TAMOIL", "POS TAMOIL {n} {city}", "5541", "Transport", ""),
    ("ZARA", "POS ZARA {n} {city}", "5651", "Shopping", ""),
    ("BERSHKA", "POS BERSHKA {n} {city}", "5651", "Shopping", ""),
    ("DECATHLON", "POS DECATHLON {n} {city}", "5941", "Shopping", ""),
    ("OBI", "POS OBI {n} {city}", "5251", "Shopping", ""),
    ("MEDIAWORLD", "POS MEDIAWORLD {n} {city}", "5732", "Shopping", ""),
    ("AMZN MKTP", "AMZN MKTP IT*{code}", "5999", "Shopping", ""),
    ("IKEA", "POS IKEA {n} {city}", "5712", "Shopping", ""),
    ("FELTRINELLI", "POS FELTRINELLI {n} {city}", "5942", "Shopping", ""),
    ("CINEPLEXX", "POS CINEPLEXX {n} {city}", "7832", "Leisure and going out", ""),
    ("NETFLIX", "NETFLIX.COM {code}", "4899", "Subscriptions", "sub"),
    ("SPOTIFY", "SPOTIFY {code}", "5815", "Subscriptions", "sub"),
    ("DISNEY PLUS", "DISNEY PLUS {code}", "5815", "Subscriptions", "sub"),
    ("AMAZON PRIME", "AMAZON PRIME*{code}", "5815", "Subscriptions", "sub"),
    ("ILIAD", "ILIAD ITALIA {code}", "4814", "Subscriptions", "sub"),
]
SUB_PRICES = {"NETFLIX": 13.99, "SPOTIFY": 11.99, "DISNEY PLUS": 9.99,
              "AMAZON PRIME": 4.99, "ILIAD": 9.99}


@dataclass
class Merchant:
    acceptor_id: str          # card acceptor ID: stable per shop, known to the bank
    pos: str                  # raw description as printed on the statement
    mcc: str
    truth: str                # real category (never shown to the categorizer)
    brand: str = ""           # chain brand, empty for local shops
    flags: str = ""


@dataclass
class Tx:
    user: str
    day: date
    kind: str                 # card | transfer_out | sdd | transfer_in
    amount: float             # negative = money out
    description: str
    truth: str = ""
    mcc: str = ""
    acceptor_id: str = ""
    counterparty: str = ""    # IBAN, SDD creditor or ordering party
    flags: str = ""
    city: str = ""            # where the shop is, when the data says so
    country: str = ""
    # filled in by the categorizer
    category: str = ""
    level: str = ""


def _code(rng, n=6):
    return "".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ0123456789") for _ in range(n))


def _pick_weighted(rng, pairs):
    r, acc = rng.random(), 0.0
    for value, w in pairs:
        acc += w
        if r <= acc:
            return value
    return pairs[-1][0]


def _local_name(rng, hints):
    if rng.random() < 0.55:  # name carries a hint about the business
        hint = rng.choice(hints)
        style = rng.random()
        if style < 0.4:
            return f"{hint} {rng.choice(SURNAMES)}"
        if style < 0.7:
            return f"{hint} {rng.choice(WORDS)}"
        return f"{hint[:3]}.{rng.choice(SURNAMES)} {rng.choice('ABCDEFGLMNPRS')}."
    # owner name or company name only: no clue about what they sell
    style = rng.random()
    if style < 0.5:
        return f"{rng.choice(SURNAMES)} {rng.choice('ABCDEFGLMNPRS')}."
    return f"{rng.choice(WORDS)} {rng.randint(1, 99)} {rng.choice(LEGAL)}"


def build_universe(n_local=1500, seed=7):
    rng = random.Random(seed)
    locals_, chains = [], []
    kinds = list(KIND_WEIGHTS)
    weights = [KIND_WEIGHTS[k] for k in kinds]
    wrong_mccs = list(MCC_UNAMBIGUOUS.items())
    for i in range(n_local):
        kind = rng.choices(kinds, weights)[0]
        truth, mccs, hints = LOCAL_KINDS[kind]
        mcc = _pick_weighted(rng, mccs)
        if rng.random() < 0.04:  # terminal registered with a misleading MCC
            mcc = rng.choice([m for m, c in wrong_mccs if c != truth])
        pos = f"POS {_local_name(rng, hints)} {rng.randint(1, 9999):04d} {rng.choice(CITIES)}"
        locals_.append(Merchant(f"ACQ{100000000 + i}", pos, mcc, truth))
    k = 0
    for brand, tpl, mcc, cat, flags in CHAINS:
        stores = 1 if flags in ("sub", "delivery") or "{code}" in tpl else rng.randint(2, 6)
        for _ in range(stores):
            pos = tpl.format(n=rng.randint(100, 9999), city=rng.choice(CITIES), code=_code(rng))
            chains.append(Merchant(f"CHN{500000000 + k}", pos, mcc, cat, brand, flags))
            k += 1
    return locals_, chains


def chain_dictionary():
    """The curated brand dictionary: the bank's 'free' first level."""
    return {brand: cat for brand, _, _, cat, _ in CHAINS}


def month_days(year, month):
    return calendar.monthrange(year, month)[1]


@dataclass
class UserProfile:
    uid: str
    locals_: list
    local_w: list
    chains: list
    subs: list
    rent: tuple = None        # (iban, day, amount)
    utility: tuple = None     # (creditor, day, base amount)
    tx_per_month: int = 40
    extra: dict = field(default_factory=dict)


class Population:
    """Generates month after month of transactions for many synthetic users."""

    def __init__(self, n_users, locals_, chains, seed=11):
        self.rng = random.Random(seed)
        self.np_rng = np.random.default_rng(seed)
        self.locals_ = locals_
        ranks = np.arange(1, len(locals_) + 1)
        pop = 1.0 / ranks ** 0.9                     # a few popular shops, a long tail
        self.local_p = pop / pop.sum()
        self.shop_chains = [c for c in chains if c.flags != "sub"]
        self.sub_chains = {c.brand: c for c in chains if c.flags == "sub"}
        self.users = [self._make_user(f"U{i:05d}") for i in range(n_users)]

    def _make_user(self, uid):
        r = self.rng
        idx = self.np_rng.choice(len(self.locals_), size=20, replace=False, p=self.local_p)
        locs = [self.locals_[i] for i in idx]
        w = [r.random() ** 2 + 0.05 for _ in locs]
        chains = r.sample(self.shop_chains, 8)
        subs = r.sample(sorted(self.sub_chains), r.randint(1, 3))
        u = UserProfile(uid, locs, w, chains, [(s, r.randint(1, 28)) for s in subs],
                        tx_per_month=max(10, int(self.np_rng.poisson(40))))
        if r.random() < 0.55:
            u.rent = (f"IT{r.randint(10, 99)}X0{r.randint(10**9, 10**10 - 1)}",
                      r.choice([1, 2, 3, 5, 28, 30]), round(r.uniform(320, 650), 0))
        if r.random() < 0.5:
            u.utility = (r.choice(list(SDD_CREDITORS)), r.randint(5, 25), r.uniform(30, 80))
        return u

    def month(self, year, month):
        r = self.rng
        last = month_days(year, month)
        out = []
        for u in self.users:
            for _ in range(u.tx_per_month):
                p = r.random()
                if p < 0.65:
                    m = r.choices(u.locals_, u.local_w)[0]
                elif p < 0.95:
                    m = r.choice(u.chains)
                else:  # exploring a new shop
                    m = self.locals_[int(self.np_rng.choice(len(self.locals_), p=self.local_p))]
                lo, hi = AMOUNTS.get(m.truth, (3, 40))
                out.append(Tx(u.uid, date(year, month, r.randint(1, last)), "card",
                              -round(r.uniform(lo, hi), 2), m.pos, m.truth, m.mcc,
                              m.acceptor_id, flags=m.flags))
            for brand, day in u.subs:
                m = self.sub_chains[brand]
                out.append(Tx(u.uid, date(year, month, min(day, last)), "card",
                              -SUB_PRICES[brand], m.pos, m.truth, m.mcc, m.acceptor_id, flags="sub"))
            if u.rent:
                iban, day, amount = u.rent
                causale = r.choice(["AFFITTO {m}", "CANONE LOCAZIONE {m}", "AFFITTO STANZA {m}"])
                out.append(Tx(u.uid, date(year, month, min(day, last)), "transfer_out", -amount,
                              causale.format(m=MONTHS_IT[month]), "Home and bills",
                              counterparty=iban))
            if u.utility:
                cred, day, base = u.utility
                out.append(Tx(u.uid, date(year, month, day), "sdd",
                              -round(base * r.uniform(0.85, 1.15), 2), f"SDD {cred}",
                              "Home and bills", counterparty=cred))
            for _ in range(r.choice([0, 0, 1, 2])):  # money sent to friends
                out.append(Tx(u.uid, date(year, month, r.randint(1, last)), "transfer_out",
                              -round(r.uniform(5, 60), 0),
                              r.choice(["CENA", "REGALO MARCO", "QUOTA VACANZA", "BIGLIETTI CONCERTO", ""]),
                              "Other", counterparty=f"IT{r.randint(10, 99)}P0{r.randint(10**9, 10**10 - 1)}"))
        out.sort(key=lambda t: t.day)
        return out
