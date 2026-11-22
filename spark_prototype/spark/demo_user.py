"""Giulia: the user shown on the dashboard, rebuilt from transactions."""
import random
from datetime import date

from .synthetic import MONTHS_IT, Tx, month_days

TODAY = date(2026, 11, 18)
BALANCE_TODAY = 942.30
BUDGETS = {"Spesa alimentare": 180, "Ristoranti e bar": 90, "Svago e uscite": 80,
           "Trasporti": 40, "Shopping": 60, "Altro": 40}
PROFILE = {"moments_opt_in": True, "student": True, "goal": "Erasmus Valencia"}

# name -> (POS description, MCC, acceptor id, true category, flags)
SHOPS = {
    "despar": ("POS DESPAR 2231 BOLZANO", "5411", "CHN900001", "Spesa alimentare", ""),
    "mpreis": ("POS MPREIS 418 BOLZANO", "5411", "CHN900002", "Spesa alimentare", ""),
    "panrossi": ("POS PAN.ROSSI M. 0291 BZ", "5499", "ACQ900001", "Spesa alimentare", ""),
    "zona12": ("POS ZONA 12 SRL BOLZANO", "5812", "ACQ900002", "Ristoranti e bar", ""),
    "caffe": ("POS CAFFE WALTHER 0045 BZ", "5813", "ACQ900003", "Ristoranti e bar", ""),
    "glovo": ("GLOVO*7KQ2MX MILANO", "5814", "CHN900003", "Ristoranti e bar", "delivery"),
    "cineplexx": ("POS CINEPLEXX 1102 BOLZANO", "7832", "CHN900004", "Svago e uscite", ""),
    "lounge": ("POS LOUNGE NORD SNC 4410 BZ", "5813", "ACQ900004", "Svago e uscite", ""),
    "sasa": ("SASA BOLZANO BIGLIETTI 7781", "4111", "CHN900005", "Trasporti", ""),
    # hardware store registered with a generic 'services' MCC: the system gets it wrong
    "unterhofer": ("POS UNTERHOFER KG 7731 BZ", "7299", "ACQ900005", "Shopping", ""),
    "decathlon": ("POS DECATHLON 330 BOLZANO", "5941", "CHN900006", "Shopping", ""),
    "copisteria": ("POS COPISTERIA UNI 2201 BZ", "7299", "ACQ900006", "Altro", ""),
    "netflix": ("NETFLIX.COM 4JX81Q", "4899", "CHN900007", "Abbonamenti", "sub"),
    "spotify": ("SPOTIFY P2B7HK", "5815", "CHN900008", "Abbonamenti", "sub"),
    "iliad": ("ILIAD ITALIA 88213", "4814", "CHN900009", "Abbonamenti", "sub"),
    "gym": ("POS GYM DOLOMITI SSD 0310 BZ", "7997", "ACQ900007", "Abbonamenti", ""),
}

# Exact month plans so the numbers match the dashboard mockup.
# category -> (target total, [(shop, count, fixed amounts)])
OCTOBER = {
    "Spesa alimentare": (165.30, [("despar", 6, []), ("panrossi", 4, []), ("mpreis", 2, [])]),
    "Ristoranti e bar": (88.40, [("glovo", 3, []), ("zona12", 1, []), ("caffe", 5, [])]),
    "Svago e uscite": (71.50, [("cineplexx", 2, []), ("lounge", 2, [])]),
    "Trasporti": (35.00, [("sasa", 1, [35.00])]),
    "Shopping": (55.80, [("decathlon", 1, []), ("unterhofer", 1, [])]),
    "Altro": (27.00, [("copisteria", 3, [])]),
}
NOVEMBER = {
    "Spesa alimentare": (124.60, [("despar", 4, []), ("panrossi", 3, [6.40]), ("mpreis", 1, [])]),
    "Ristoranti e bar": (71.20, [("glovo", 7, []), ("zona12", 1, [14.50])]),
    "Svago e uscite": (92.40, [("cineplexx", 1, []), ("lounge", 3, [])]),
    "Trasporti": (35.00, [("sasa", 1, [35.00])]),
    "Shopping": (18.90, [("unterhofer", 1, [18.90])]),
    "Altro": (12.00, [("copisteria", 2, [])]),
}
GENERIC = {  # July to September: ordinary months, amounts not pinned
    "Spesa alimentare": [("despar", 6), ("panrossi", 3), ("mpreis", 2)],
    "Ristoranti e bar": [("glovo", 3), ("zona12", 1), ("caffe", 4)],
    "Svago e uscite": [("cineplexx", 1), ("lounge", 2)],
    "Trasporti": [("sasa", 1)],
    "Shopping": [("decathlon", 1)],
    "Altro": [("copisteria", 2)],
}
PASS_DAY = {7: 3, 8: 14, 9: 9, 10: 6, 11: 12}   # bus pass bought on irregular days


def _card(day, shop, amount):
    pos, mcc, acq, truth, flags = SHOPS[shop]
    return Tx("giulia", day, "card", -round(amount, 2), pos, truth, mcc, acq, flags=flags)


def _plan_month(rng, year, month, plan, last_day):
    out = []
    for cat, (target, items) in plan.items():
        fixed_total = sum(a for _, _, fixed in items for a in fixed)
        free = [(shop, n - len(fixed)) for shop, n, fixed in items]
        weights = [rng.uniform(0.6, 1.4) for shop, n in free for _ in range(n)]
        scale = (target - fixed_total) / sum(weights) if weights else 0
        amounts = [round(w * scale, 2) for w in weights]
        if amounts:
            amounts[-1] = round(target - fixed_total - sum(amounts[:-1]), 2)
        it = iter(amounts)
        for shop, n, fixed in items:
            for a in fixed + [next(it) for _ in range(n - len(fixed))]:
                day = PASS_DAY[month] if shop == "sasa" else rng.randint(1, last_day)
                out.append(_card(date(year, month, day), shop, a))
    return out


def _generic_month(rng, year, month):
    out = []
    lo_hi = {"Spesa alimentare": (5, 25), "Ristoranti e bar": (3, 18), "Svago e uscite": (8, 30),
             "Shopping": (15, 45), "Altro": (3, 9)}
    for cat, items in GENERIC.items():
        for shop, n in items:
            for _ in range(n):
                if shop == "sasa":
                    out.append(_card(date(year, month, PASS_DAY[month]), shop, 35.00))
                else:
                    out.append(_card(date(year, month, rng.randint(1, 28)), shop,
                                     rng.uniform(*lo_hi[cat])))
    return out


def build_transactions(seed=3):
    rng = random.Random(seed)
    txs = []
    netflix = {7: 12.99, 8: 12.99, 9: 12.99, 10: 13.99}
    utility = {7: 40.10, 8: 38.50, 9: 45.20, 10: 42.00}
    for m in range(7, 12):
        txs.append(Tx("giulia", date(2026, m, 1), "transfer_in", 700.00,
                      "BONIFICO DA BIANCHI MARCO MANTENIMENTO", counterparty="BIANCHI MARCO"))
        if m <= 10:  # fixed costs already paid (November's are still ahead)
            txs.append(_card(date(2026, m, 22), "netflix", netflix[m]))
            txs.append(_card(date(2026, m, 26), "spotify", 11.99))
            txs.append(_card(date(2026, m, 28), "iliad", 9.99))
            txs.append(_card(date(2026, m, 30), "gym", 39.00))
            txs.append(Tx("giulia", date(2026, m, 30), "transfer_out", -480.00,
                          f"AFFITTO {MONTHS_IT[m]} VIA PIAVE 12", "Casa e bollette",
                          counterparty="IT60X0542811101000000123456"))
            txs.append(Tx("giulia", date(2026, m, 24), "sdd", -utility[m],
                          "SDD ALPENERGIE SPA", "Casa e bollette",
                          counterparty="IT45ZZZ0000ALPENERGIE"))
    txs.append(Tx("giulia", date(2026, 11, 10), "transfer_in", 412.00,
                  "STIPENDIO OTTOBRE 2026", counterparty="ALPINE TECH SRL"))
    for m in (7, 8, 9):
        txs += _generic_month(rng, 2026, m)
    txs += _plan_month(rng, 2026, 10, OCTOBER, month_days(2026, 10))
    txs += _plan_month(rng, 2026, 11, NOVEMBER, TODAY.day)
    txs.sort(key=lambda t: t.day)
    return txs


def opening_balance(txs):
    """Pick the July 1 balance so that today's balance matches the dashboard."""
    return round(BALANCE_TODAY - sum(t.amount for t in txs if t.day <= TODAY), 2)
