"""Read a Revolut CSV export into the prototype's Tx objects.

Works with English and Italian exports, comma or semicolon separated, and with files
re-saved by Numbers or Excel (decimal comma, day/month/year dates).
"""
import csv
import re
import sys
from datetime import datetime

from spark.normalize import city_in
from spark.synthetic import Tx

_PREFIX = re.compile(r"^(Transfer to|Transfer from|To|Payment from|Top-up by|Top up by|"
                     r"Trasferimento a|Trasferimento da|A|Da|Pagamento da|Ricarica da)\s+", re.I)

# our field -> names it may have in the export (lower case)
COLUMNS = {
    "type": ["type", "tipo"],
    "state": ["state", "stato"],
    "started": ["started date", "data di inizio", "data inizio", "date", "data"],
    "description": ["description", "descrizione"],
    "amount": ["amount", "importo"],
    "fee": ["fee", "costo", "commissione", "commissioni"],
    "balance": ["balance", "saldo"],
    # optional: Revolut's own export has no MCC, other banks or tools may add it
    "mcc": ["mcc", "mcc code", "codice mcc", "merchant category code", "merchant_category_code",
            "category code", "codice categoria esercente"],
    # optional too: where the shop is (bank feeds have it, ISO 8583 field 43)
    "city": ["city", "città", "citta", "merchant city", "località", "localita", "comune"],
    "country": ["country", "paese", "nazione", "merchant country", "country code"],
}
DONE = {"completed", "completato", "completata", "completo", "eseguito"}


def _counterparty(description):
    return _PREFIX.sub("", description).strip().upper()


def _number(s):
    s = (s or "0").strip().replace("€", "").replace(" ", "")
    if "," in s and "." in s:            # 1.234,56 -> 1234.56
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    return float(s or 0)


def _when(s):
    """-> (date, hour or None when the export has no time of day)."""
    s = s.strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%d/%m/%Y %H:%M:%S",
                "%d/%m/%Y %H:%M", "%d/%m/%Y", "%d/%m/%y %H:%M", "%d/%m/%y", "%d.%m.%Y"):
        try:
            dt = datetime.strptime(s, fmt)
        except ValueError:
            continue
        return dt.date(), (dt.hour if "%H" in fmt else None)
    raise ValueError(f"Data non riconosciuta: {s!r}")


def _date(s):
    return _when(s)[0]


def _kind(type_raw, amount):
    t = type_raw.lower()
    if "refund" in t or "rimborso" in t or t == "card_credit":
        return "refund"
    if ("card" in t or "carta" in t) and ("payment" in t or "pagamento" in t):
        return "card"
    if t in ("rev payment", "pagamento rev"):
        return "card"
    if t in ("charge", "commissione", "addebito commissione", "fee"):
        return "fee"
    return "transfer_out" if amount < 0 else "transfer_in"


def load_revolut(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        text = f.read()
    first = text.splitlines()[0] if text else ""
    delimiter = ";" if first.count(";") > first.count(",") else ","
    reader = csv.DictReader(text.splitlines(), delimiter=delimiter)
    found = {h.strip().lower(): h for h in (reader.fieldnames or [])}
    col = {}
    for ours, names in COLUMNS.items():
        col[ours] = next((found[n] for n in names if n in found), None)
    missing = [k for k in ("type", "started", "description", "amount") if not col[k]]
    if missing:
        sys.exit("Non riconosco il formato del CSV.\n"
                 f"Colonne trovate: {list(reader.fieldnames or [])}\n"
                 f"Mancano: {missing}. Manda questa riga a chi ti ha dato lo script.")

    txs, skipped = [], 0
    for row in reader:
        if col["state"] and row[col["state"]].strip().lower() not in DONE:
            skipped += 1
            continue
        amount = _number(row[col["amount"]]) - (_number(row[col["fee"]]) if col["fee"] else 0)
        if amount == 0:
            continue                       # e.g. free plan fee
        day, hour = _when(row[col["started"]])
        desc = row[col["description"]].strip()
        kind = _kind(row[col["type"]], amount)
        if kind == "card":
            cp = ""
        elif kind == "fee":
            cp = "REVOLUT"
        elif kind == "refund":
            cp = desc.upper()
        else:
            cp = _counterparty(desc)
        mcc = re.sub(r"\D", "", row[col["mcc"]] or "") if col["mcc"] else ""
        mcc = mcc.zfill(4) if 1 <= len(mcc) <= 4 and kind == "card" else ""
        tx = Tx("io", day, kind, round(amount, 2), desc, counterparty=cp, mcc=mcc)
        if kind == "card":
            city = (row[col["city"]] or "").strip().title() if col["city"] else ""
            tx.city = city or city_in(desc)       # else a city written in the name ("... Bz")
            tx.country = (row[col["country"]] or "").strip().upper() if col["country"] else ""
        tx.balance = _number(row[col["balance"]]) if col["balance"] and row[col["balance"]] else None
        tx.hour = hour
        txs.append(tx)
    txs.sort(key=lambda t: t.day)
    return txs, skipped
