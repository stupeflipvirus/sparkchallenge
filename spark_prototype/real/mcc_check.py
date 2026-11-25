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
    return values[int(q * (len(values) - 1) + 0.5)]


def learn_ranges(samples, fixed=FIXED_RANGES, k=K):
    """samples: (subcategory, amount) of payments placed by a reliable level (your
    corrections, chain dictionary, keywords). -> {subcategory: (low, high)}.
    Each bound is w * yours + (1 - w) * fixed, with w = n / (n + k)."""
    by_sub = defaultdict(list)
    for sub, amount in samples:
        if amount:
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
    if amounts and sub in ranges and ranges[sub][1] > 0:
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
    hours = [h for h in hours if h is not None and 0 <= h <= 23]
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
