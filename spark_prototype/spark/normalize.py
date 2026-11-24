"""Turn raw POS descriptions into clean merchant names."""
import re

CITIES = ["BOLZANO", "BOZEN", "MERANO", "MERAN", "BRESSANONE", "BRIXEN",
          "TRENTO", "LAIVES", "LEIFERS", "MILANO", "BZ", "TN", "MI"]
# city token -> full name, used as context for the LLM before merchant_name drops it
CITY_NAME = {"BOLZANO": "Bolzano", "BOZEN": "Bolzano", "BZ": "Bolzano", "MERANO": "Merano",
             "MERAN": "Merano", "BRESSANONE": "Bressanone", "BRIXEN": "Bressanone",
             "TRENTO": "Trento", "LAIVES": "Laives", "LEIFERS": "Laives", "MILANO": "Milano"}
# ("MI" and "TN" are left out: too often part of a name, and a wrong city misleads the LLM)
LEGAL_FORMS = ["SRL", "SNC", "SAS", "SPA", "KG", "GMBH", "OHG", "SSD", "DI", "COM", "IT"]

_PREFIX = re.compile(r"^(PAGAMENTO POS|PAG POS|POS|CARTA)\s+")
_DIGITS = re.compile(r"\d+")
_PUNCT = re.compile(r"[^A-Z ]")
_DROP = re.compile(r"\b(" + "|".join(CITIES + LEGAL_FORMS) + r")\b")
_INITIALS = re.compile(r"\b[A-Z]\b")
_SPACES = re.compile(r"\s+")


def merchant_name(description: str) -> str:
    """'POS PAN.ROSSI M. 0291 BZ' -> 'PAN ROSSI'."""
    s = description.upper()
    s = _PREFIX.sub("", s)
    s = _DIGITS.sub(" ", s)
    s = _PUNCT.sub(" ", s)
    s = _DROP.sub(" ", s)
    s = _INITIALS.sub(" ", s)
    s = _SPACES.sub(" ", s).strip()
    return s or description.upper().strip()


def city_in(description: str) -> str:
    """'Palestra Sole Bolzano' -> 'Bolzano', 'Bar Roma Bz' -> 'Bolzano', else ''."""
    for w in _PUNCT.sub(" ", description.upper()).split():
        if w in CITY_NAME:
            return CITY_NAME[w]
    return ""
