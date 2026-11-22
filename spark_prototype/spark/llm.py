"""Last level of the cascade: an LLM, called in nightly batches, once per merchant.

Only the merchant name and the MCC leave the bank: no customer, no IBAN, no amount.
"""
import json
import os

from .config import CATEGORIES, MCC_UNAMBIGUOUS


class MockLLM:
    """Offline stand-in used by default so the prototype runs with no API key.

    It imitates what a language model adds over the ML model: general knowledge of
    shop words in Italian and German, plus a sensible guess from the MCC when the
    name says nothing. It is NOT a measure of real LLM accuracy.
    """

    KNOWLEDGE = {
        "Spesa alimentare": ["PANIFICIO", "PAN", "FORNO", "BAECKEREI", "BACKEREI", "ALIMENTARI",
                             "MARKET", "FRUTTA", "MACELLERIA", "METZGEREI", "SALUMERIA", "DROGHERIA"],
        "Ristoranti e bar": ["RISTORANTE", "TRATTORIA", "OSTERIA", "PIZZERIA", "PIZZ", "GASTHAUS",
                             "BAR", "CAFFE", "CAFE", "GELATERIA", "PASTICCERIA", "KONDITOREI", "SUSHI"],
        "Svago e uscite": ["PUB", "DISCO", "CLUB", "LOUNGE", "BIRRERIA", "BOWLING", "ESCAPE",
                           "KARTING", "TEATRO", "LASERGAME", "CINEMA"],
        "Trasporti": ["CARBURANTI", "PARCHEGGIO", "PARK", "TAXI", "GARAGE", "BIKE"],
        "Shopping": ["ABBIGLIAMENTO", "CALZATURE", "SPORT", "FERRAMENTA", "LIBRERIA", "BOUTIQUE",
                     "MODA", "ELETTRONICA"],
        "Altro": ["PARRUCCHIERE", "LAVANDERIA", "FRISEUR", "COPISTERIA", "TABACCHI"],
    }
    MCC_GUESS = {"5499": "Spesa alimentare", "5813": "Ristoranti e bar", "5999": "Shopping",
                 "5311": "Shopping", "5712": "Shopping", "7299": "Altro", "7999": "Svago e uscite"}

    def classify_batch(self, items):
        """items: list of (merchant_name, mcc) -> list of categories."""
        out = []
        for name, mcc in items:
            tokens = name.split()
            found = None
            for cat, words in self.KNOWLEDGE.items():
                if any(t in words for t in tokens):
                    found = cat
                    break
            out.append(found or MCC_UNAMBIGUOUS.get(mcc) or self.MCC_GUESS.get(mcc, "Altro"))
        return out


class ClaudeLLM:
    """Real model, optional. Needs `pip install anthropic` and ANTHROPIC_API_KEY.

    One request classifies a whole batch of merchants. Not exercised in the
    included run (no key in the build environment): test it before relying on it.
    """

    def __init__(self, model=None):
        import anthropic  # imported here so the mock path has no dependency
        self.client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
        self.model = model or os.environ.get("SPARK_LLM_MODEL", "claude-haiku-5-5")

    def classify_batch(self, items):
        lines = "\n".join(f"{i}\t{name}\tMCC {mcc}" for i, (name, mcc) in enumerate(items))
        prompt = (
            "You categorize shops from Italian bank card statements (South Tyrol, so names may be "
            "Italian or German). For each line (index, merchant name, MCC code) choose exactly one "
            f"category from this list: {', '.join(CATEGORIES)}. If unsure, use 'Altro'. "
            "Answer with only a JSON array of category strings, in the same order.\n\n" + lines
        )
        msg = self.client.messages.create(
            model=self.model, max_tokens=2000,
            messages=[{"role": "user", "content": prompt}],
        )
        text = msg.content[0].text
        cats = json.loads(text[text.index("["): text.rindex("]") + 1])
        return [c if c in CATEGORIES else "Altro" for c in cats][: len(items)] + \
               ["Altro"] * max(0, len(items) - len(cats))
