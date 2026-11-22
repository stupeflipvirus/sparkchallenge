"""Everything after categorization: plain rules, no ML needed."""
import calendar
import re
import statistics
from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from .config import BUDGET_CATEGORIES
from .normalize import merchant_name


def eur(x):
    return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") + " €"


def add_month(d, day=None):
    y, m = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
    day = day or d.day
    return date(y, m, min(day, calendar.monthrange(y, m)[1]))


@dataclass
class Recurring:
    label: str
    direction: str          # "uscita" or "entrata"
    category: str
    dates: list
    amounts: list
    next_date: date
    expected: float
    variable: bool
    price_change: float     # monthly increase vs before (0 if none)


def _group_key(tx):
    if tx.kind == "card":
        return "card:" + merchant_name(tx.description)
    return f"{tx.kind}:{tx.counterparty}"


_MONTHS = re.compile(r"\b(GENNAIO|FEBBRAIO|MARZO|APRILE|MAGGIO|GIUGNO|LUGLIO|AGOSTO|"
                     r"SETTEMBRE|OTTOBRE|NOVEMBRE|DICEMBRE|\d+)\b")


def _label(tx):
    if tx.kind == "card":
        words = [w for w in merchant_name(tx.description).split() if len(w) > 2]
        return " ".join(words).title()
    if tx.kind == "sdd":
        return "Addebito diretto " + tx.counterparty[-10:].title()
    return " ".join(_MONTHS.sub(" ", tx.description).split()).title()


def detect_recurring(txs, min_occurrences=3, interval=(25, 35), max_ratio=1.25,
                     max_ratio_income=1.6):
    """Same counterpart, about once a month, similar amount, at least 3 times.
    Salaries may vary more, and an occasional extra payment in the same month
    (bonus, tredicesima) is ignored instead of breaking the pattern."""
    groups = defaultdict(list)
    for tx in txs:
        if tx.kind in ("card", "transfer_out", "transfer_in", "sdd"):
            groups[_group_key(tx)].append(tx)
    found = []
    for items in groups.values():
        items.sort(key=lambda t: t.day)
        raw = items
        monthly = []
        for t in items:   # keep one payment per monthly cycle
            if not monthly or (t.day - monthly[-1].day).days >= 20:
                monthly.append(t)
        items = monthly
        if len(items) < min_occurrences:
            continue
        recent = items[-4:]
        gaps = [(b.day - a.day).days for a, b in zip(recent, recent[1:])]
        if not all(interval[0] <= g <= interval[1] for g in gaps):
            continue
        if recent[-1].amount < 0:
            # A real fixed cost is charged once a month, on about the same day.
            # A shop you simply visit often (same coffee, same cigarettes) is not.
            extra = sum(1 for t in raw if t.day >= recent[0].day) - len(recent)
            days = [t.day.day for t in recent]
            if extra > 0 or max(days) - min(days) > 4:
                continue
        amounts = [abs(t.amount) for t in recent]
        limit = max_ratio_income if recent[-1].amount > 0 else max_ratio
        if max(amounts) / min(amounts) > limit:
            continue
        variable = len(set(amounts)) > 2           # e.g. utility bills
        last = items[-1]
        expected = statistics.median(amounts[-3:]) if variable else amounts[-1]
        before = statistics.median(amounts[:-1])
        change = round(amounts[-1] - before, 2) if not variable and amounts[-1] > before * 1.01 else 0.0
        found.append(Recurring(
            label=_label(last), direction="uscita" if last.amount < 0 else "entrata",
            category=last.category, dates=[t.day for t in items], amounts=amounts,
            next_date=add_month(last.day, last.day.day), expected=round(expected, 2),
            variable=variable, price_change=change))
    return sorted(found, key=lambda r: r.next_date)


def next_income(recurring, today):
    dates = [r.next_date for r in recurring if r.direction == "entrata" and r.next_date > today]
    return min(dates) if dates else add_month(today)


def safe_to_spend(balance, recurring, today):
    """Balance minus fixed costs still due before the next income."""
    income_day = next_income(recurring, today)
    due = [r for r in recurring
           if r.direction == "uscita" and today < r.next_date < income_day]
    due_total = round(sum(r.expected for r in due), 2)
    safe = round(balance - due_total, 2)
    days = (income_day - today).days
    return {"balance": balance, "due": due, "due_total": due_total, "safe": safe,
            "income_day": income_day, "days": days, "per_day": round(safe / days, 2)}


def month_spending(txs, year, month, until=None):
    """Spending per budget category (rent, bills, subscriptions are outside the budget)."""
    totals = defaultdict(float)
    for tx in txs:
        if tx.day.year == year and tx.day.month == month and tx.amount < 0 \
                and tx.category in BUDGET_CATEGORIES and (until is None or tx.day <= until):
            totals[tx.category] += -tx.amount
    return {c: round(totals.get(c, 0.0), 2) for c in BUDGET_CATEGORIES}


def month_close(spent, budgets, balance_end, fixed_due_before_income, buffer=50.0):
    """Leftover budget goes to savings by default, never more than is safe to move."""
    leftover = round(sum(budgets.values()) - sum(spent.values()), 2)
    room = round(balance_end - fixed_due_before_income - buffer, 2)
    to_save = round(max(0.0, min(leftover, room)), 2)
    return {"leftover": leftover, "room": room, "to_save": to_save,
            "safety_ok": to_save == max(0.0, leftover)}


def delivery_rule(txs, year, month, euro_per_order=2.0):
    n = sum(1 for t in txs if t.day.year == year and t.day.month == month and t.flags == "delivery")
    return n, n * euro_per_order


SALARY = re.compile(r"\b(STIPENDIO|EMOLUMENT\w*|RETRIBUZION\w*|SALARIO|COMPETENZE)\b")


def detect_moments(txs, recurring, profile):
    """Opt-in educational 'moments' triggered by what happens on the account."""
    if not profile.get("moments_opt_in"):
        return []
    moments = []
    payers = set()
    for tx in sorted(txs, key=lambda t: t.day):
        if tx.kind == "transfer_in" and SALARY.search(tx.description):
            if tx.counterparty not in payers:
                moments.append((tx.day, "Nuovo datore di lavoro / primo stipendio",
                                f"Accredito da {tx.counterparty}. Se sei stato assunto da poco hai "
                                "60 giorni dall'assunzione per decidere sul fondo pensione "
                                "(adesione automatica dal 1/7/2026): guida in 2 minuti."))
            payers.add(tx.counterparty)
        if tx.kind == "card" and tx.mcc == "4111" and abs(tx.amount) >= 20:
            moments.append((tx.day, "Spesa potenzialmente detraibile",
                            f"{merchant_name(tx.description).title()} {eur(abs(tx.amount))}: "
                            "abbonamento al trasporto pubblico? Conserva la ricevuta per il 730."))
    if profile.get("student"):
        rent = [r for r in recurring if r.category == "Casa e bollette" and "Affitto" in r.label]
        if rent:
            moments.append((rent[0].dates[-1], "Affitto da studente fuorisede",
                            "Potrebbe essere detraibile se rispetti i requisiti: verifica con un CAF."))
    for r in recurring:
        if r.price_change > 0:
            moments.append((r.dates[-1], f"{r.label}: prezzo aumentato",
                            f"+{eur(r.price_change)} al mese, {eur(r.price_change * 12)} in più "
                            f"all'anno ({eur(r.expected * 12)} l'anno in totale). Come cambiare piano o disdire."))
    return sorted(moments, key=lambda m: m[0])
