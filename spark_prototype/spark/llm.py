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


DEFAULT_MODEL = "claude-opus-5-5"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
NO_IDEA = "NON SO"


class LLMError(RuntimeError):
    """A readable reason the real model could not answer (no key, wrong key, no network...)."""


class _RealLLM:
    """Shared part of the real models: one request classifies a batch of up to 50 shop names.

    The answer is forced by a JSON schema whose only allowed values are the given labels,
    so the model can't invent a category. Only the shop name (and the MCC, when there is
    one) is sent: no customer, IBAN or amount.
    """
    provider = ""
    key_name = ""
    install = ""

    def __init__(self, model=None, labels=None, unknown="Altro", context=None):
        from .env import load_env
        load_env()
        if not os.environ.get(self.key_name):
            raise LLMError(f"Manca la chiave API: mettila in spark_prototype/.env "
                           f"({self.key_name}=...) o dalla dashboard.")
        self.labels = list(labels or CATEGORIES)
        self.unknown = unknown              # returned when the model says it can't tell
        self.context = context or (
            "Shops from Italian bank card statements (South Tyrol, so names may be Italian or "
            "German; some are from trips abroad).")
        self.model = model

    def _schema(self, strict_objects=True):
        item = {"type": "object",
                "properties": {"index": {"type": "integer"},
                               "category": {"type": "string", "enum": self.labels + [NO_IDEA]}},
                "required": ["index", "category"]}
        root = {"type": "object",
                "properties": {"answers": {"type": "array", "items": item}},
                "required": ["answers"]}
        if strict_objects:
            item["additionalProperties"] = False
            root["additionalProperties"] = False
        return root

    def _system(self):
        return (
            f"You categorize shops. {self.context} For each input line (index, shop name"
            "[, MCC code]) return one category from the allowed list. Use what the name tells "
            "you and general knowledge of chains and brands. If the name is only a person's name "
            f"or an opaque code and you cannot tell what kind of shop it is, answer '{NO_IDEA}': "
            "a wrong guess is worse than no answer. Return one entry per input line."
        )

    def _call(self, system, lines):
        """Returns the JSON text, or None when the model declined or was cut off."""
        raise NotImplementedError

    def classify_batch(self, items):
        """items: list of (merchant_name, mcc) -> list of labels (or self.unknown)."""
        out = [self.unknown] * len(items)
        if not items:
            return out
        lines = "\n".join(f"{i}\t{name}" + (f"\tMCC {mcc}" if mcc else "")
                           for i, (name, mcc) in enumerate(items))
        text = self._call(self._system(), lines)
        if not text:
            return out
        try:
            answers = json.loads(text).get("answers", [])
        except (ValueError, AttributeError):
            return out
        for a in answers:
            i, cat = a.get("index"), a.get("category")
            if isinstance(i, int) and 0 <= i < len(items) and cat in self.labels:
                out[i] = cat
        return out


class GeminiLLM(_RealLLM):
    """Google Gemini. Needs `pip install google-genai` and GEMINI_API_KEY.

    Default model gemini-3.5-flash-lite: the cheapest stable model good enough to tell a
    pizzeria from a tobacconist, with thinking kept low.
    """
    provider, key_name = "gemini", "GEMINI_API_KEY"

    def __init__(self, model=None, **kw):
        super().__init__(model, **kw)
        try:
            from google import genai
            from google.genai import errors, types
        except ImportError:
            raise LLMError("Manca la libreria: esegui  pip install google-genai")
        self.types, self.errors = types, errors
        self.client = genai.Client(api_key=os.environ[self.key_name])
        self.model = model or os.environ.get("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)

    def _call(self, system, lines):
        t = self.types
        try:
            resp = self.client.models.generate_content(
                model=self.model,
                contents=lines,
                config=t.GenerateContentConfig(
                    system_instruction=system,
                    response_mime_type="application/json",
                    response_json_schema=self._schema(strict_objects=False),
                    thinking_config=t.ThinkingConfig(thinking_level=t.ThinkingLevel.LOW),
                ),
            )
        except self.errors.ClientError as e:
            if e.code in (400, 401, 403) and "API key" in str(e):
                raise LLMError("La chiave Gemini non è valida. Controllala nel file .env.")
            if e.code == 404:
                raise LLMError(f"Modello '{self.model}' non trovato. Controlla GEMINI_MODEL.")
            if e.code == 429:
                raise LLMError("Troppe richieste o limite gratuito superato (429). Riprova più tardi.")
            raise LLMError(f"Errore dell'API Gemini ({e.code}): {e.message}")
        except self.errors.ServerError as e:
            raise LLMError(f"Gemini non risponde ({e.code}). Riprova più tardi.")
        except OSError:
            raise LLMError("Nessuna connessione con l'API. Controlla internet.")
        return resp.text


class ClaudeLLM(_RealLLM):
    """Anthropic Claude. Needs `pip install anthropic` and ANTHROPIC_API_KEY."""
    provider, key_name = "claude", "ANTHROPIC_API_KEY"

    def __init__(self, model=None, **kw):
        super().__init__(model, **kw)
        try:
            import anthropic  # imported here so the mock path has no dependency
        except ImportError:
            raise LLMError("Manca la libreria: esegui  pip install anthropic")
        self.anthropic = anthropic
        self.client = anthropic.Anthropic()
        self.model = model or os.environ.get("SPARK_LLM_MODEL", DEFAULT_MODEL)

    def _call(self, system, lines):
        try:
            msg = self.client.beta.messages.create(
                model=self.model,
                max_tokens=16000,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",            # a declined request is retried on another model
                output_config={"effort": "low",
                               "format": {"type": "json_schema", "schema": self._schema()}},
                system=system,
                messages=[{"role": "user", "content": lines}],
            )
        except self.anthropic.AuthenticationError:
            raise LLMError("La chiave API non è valida (401). Controllala nel file .env.")
        except self.anthropic.PermissionDeniedError:
            raise LLMError("La chiave non ha accesso a questo modello (403).")
        except self.anthropic.NotFoundError:
            raise LLMError(f"Modello '{self.model}' non trovato. Controlla SPARK_LLM_MODEL.")
        except self.anthropic.RateLimitError:
            raise LLMError("Troppe richieste o credito esaurito (429). Riprova più tardi.")
        except self.anthropic.APIStatusError as e:
            raise LLMError(f"Errore dell'API ({e.status_code}): {e.message}")
        except self.anthropic.APIConnectionError:
            raise LLMError("Nessuna connessione con l'API. Controlla internet.")
        if msg.stop_reason != "end_turn":       # refusal or cut off: leave the batch unknown
            return None
        return next((b.text for b in msg.content if b.type == "text"), None)


def make_llm(provider=None, **kw):
    """The real model chosen in .env (LLM_PROVIDER) or by which key is present."""
    from .env import load_env, provider as chosen
    load_env()
    return {"gemini": GeminiLLM, "claude": ClaudeLLM}[provider or chosen()](**kw)
