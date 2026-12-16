"""Last level of the cascade: an LLM, called in nightly batches, once per merchant.

Only facts about the shop leave the bank (name, MCC, city): no customer, no IBAN, no amount.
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
        "Groceries": ["PANIFICIO", "PAN", "FORNO", "BAECKEREI", "BACKEREI", "ALIMENTARI",
                             "MARKET", "FRUTTA", "MACELLERIA", "METZGEREI", "SALUMERIA", "DROGHERIA"],
        "Restaurants and bars": ["RISTORANTE", "TRATTORIA", "OSTERIA", "PIZZERIA", "PIZZ", "GASTHAUS",
                             "BAR", "CAFFE", "CAFE", "GELATERIA", "PASTICCERIA", "KONDITOREI", "SUSHI"],
        "Leisure and going out": ["PUB", "DISCO", "CLUB", "LOUNGE", "BIRRERIA", "BOWLING", "ESCAPE",
                           "KARTING", "TEATRO", "LASERGAME", "CINEMA"],
        "Transport": ["CARBURANTI", "PARCHEGGIO", "PARK", "TAXI", "GARAGE", "BIKE"],
        "Shopping": ["ABBIGLIAMENTO", "CALZATURE", "SPORT", "FERRAMENTA", "LIBRERIA", "BOUTIQUE",
                     "MODA", "ELETTRONICA"],
        "Other": ["PARRUCCHIERE", "LAVANDERIA", "FRISEUR", "COPISTERIA", "TABACCHI"],
    }
    MCC_GUESS = {"5499": "Groceries", "5813": "Restaurants and bars", "5999": "Shopping",
                 "5311": "Shopping", "5712": "Shopping", "7299": "Other", "7999": "Leisure and going out"}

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
            out.append(found or MCC_UNAMBIGUOUS.get(mcc) or self.MCC_GUESS.get(mcc, "Other"))
        return out


DEFAULT_MODEL = "claude-opus-5-5"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
NO_IDEA = "NON SO"


class LLMError(RuntimeError):
    """A readable reason the real model could not answer (no key, wrong key, no network...)."""


class _RealLLM:
    """Shared part of the real models: one request classifies a batch of up to 50 shop names.

    The answer is forced by a JSON schema whose only allowed values are the given labels,
    so the model can't invent a category. Only the shop name (and its MCC and city, when
    known) is sent: no customer, IBAN or amount.
    """
    provider = ""
    key_name = ""
    install = ""

    def __init__(self, model=None, labels=None, unknown="Other", context=None):
        from .env import load_env
        load_env()
        if self.key_name and not os.environ.get(self.key_name):
            raise LLMError(f"Missing API key: put it in spark_prototype/.env "
                           f"({self.key_name}=...) or in the dashboard.")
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
            "[, MCC code][, city and country of the shop][, how payments there usually look]) "
            "return one category from the allowed list. Payment amounts and times of day, when "
            "given, are hints about the kind of place, but the name comes first. Use what the "
            "name tells you, general knowledge of chains and brands, and the city: a name that "
            "is opaque on its own may be a place you know in that city. If the name is only a person's name "
            f"or an opaque code and you cannot tell what kind of shop it is, answer '{NO_IDEA}': "
            "a wrong guess is worse than no answer. Return one entry per input line.\n\n"
            "Allowed categories (copy one exactly):\n" + "\n".join(self.labels + [NO_IDEA])
        )

    def _call(self, system, lines):
        """Returns the JSON text, or None when the model declined or was cut off."""
        raise NotImplementedError

    def classify_batch(self, items):
        """items: list of (merchant_name, mcc[, profile[, place]]) -> labels (or self.unknown).
        The optional profile is a short text on how people pay there ("20 payments, usually
        12.90 EUR, 13-15h"): a hint for names that say nothing. place is "Bolzano, IT"."""
        out = [self.unknown] * len(items)
        self.failed = False
        if not items:
            return out
        lines = "\n".join(f"{i}\t{it[0]}" + (f"\tMCC {it[1]}" if it[1] else "")
                           + (f"\tin {it[3]}" if len(it) > 3 and it[3] else "")
                           + (f"\t{it[2]}" if len(it) > 2 and it[2] else "")
                           for i, it in enumerate(items))
        answers = None
        for _ in range(2):                  # one retry: a cut-off or broken reply is not "don't know"
            text = self._call(self._system(), lines)
            try:
                answers = json.loads(text).get("answers") if text else None
            except (ValueError, AttributeError):
                answers = None
            if isinstance(answers, list):
                break
        if not isinstance(answers, list):
            self.failed = True              # caller must not cache this batch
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
            raise LLMError("Missing library: run  pip install google-genai")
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
                raise LLMError("The Gemini key is not valid. Check it in the .env file.")
            if e.code == 404:
                raise LLMError(f"Model '{self.model}' not found. Check GEMINI_MODEL.")
            if e.code == 429:
                raise LLMError("Too many requests or free limit exceeded (429). Try again later.")
            raise LLMError(f"Gemini API error ({e.code}): {e.message}")
        except self.errors.ServerError as e:
            raise LLMError(f"Gemini is not responding ({e.code}). Try again later.")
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
            raise LLMError("Missing library: run  pip install anthropic")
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
            raise LLMError("The API key is not valid (401). Check it in the .env file.")
        except self.anthropic.PermissionDeniedError:
            raise LLMError("The key has no access to this model (403).")
        except self.anthropic.NotFoundError:
            raise LLMError(f"Model '{self.model}' not found. Check SPARK_LLM_MODEL.")
        except self.anthropic.RateLimitError:
            raise LLMError("Too many requests or credit used up (429). Try again later.")
        except self.anthropic.APIStatusError as e:
            raise LLMError(f"API error ({e.status_code}): {e.message}")
        except self.anthropic.APIConnectionError:
            raise LLMError("Nessuna connessione con l'API. Controlla internet.")
        if msg.stop_reason != "end_turn":       # refusal or cut off: leave the batch unknown
            return None
        return next((b.text for b in msg.content if b.type == "text"), None)


DEFAULT_OPEN_URL = "https://api.groq.com/openai/v1"
DEFAULT_OPEN_MODEL = "openai/gpt-oss-120b"


class OpenModelLLM(_RealLLM):
    """Open-weight model behind any OpenAI-compatible chat API.

    Same code for a hosted service (Groq, OpenRouter...: OPEN_LLM_URL + OPEN_LLM_API_KEY)
    and for a server inside the bank or on a laptop (vLLM, Ollama, llama.cpp: just the URL,
    no key). Answers are bound by the same JSON schema as the other providers.
    """
    provider, key_name = "aperto", None

    def __init__(self, model=None, **kw):
        from .env import load_env
        load_env()
        self.url = os.environ.get("OPEN_LLM_URL", DEFAULT_OPEN_URL).rstrip("/")
        self.key = os.environ.get("OPEN_LLM_API_KEY", "")
        if "groq.com" in self.url and not self.key:
            raise LLMError("Missing Groq key: paste it in the dashboard or write "
                           "OPEN_LLM_API_KEY=gsk_... in the .env file.")
        super().__init__(model, **kw)
        self.model = model or os.environ.get("OPEN_LLM_MODEL", DEFAULT_OPEN_MODEL)
        self.reasoning = os.environ.get("OPEN_LLM_REASONING", "")   # e.g. low | none
        self.json_mode = "json_schema"

    def _post(self, body):
        import urllib.error
        import urllib.request
        headers = {"Content-Type": "application/json", "User-Agent": "SparkLensPrototype/1.0"}
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        req = urllib.request.Request(f"{self.url}/chat/completions", headers=headers,
                                     data=json.dumps(body).encode())
        try:
            import certifi, ssl
            ctx = ssl.create_default_context(cafile=certifi.where())
        except ImportError:
            ctx = None
        try:
            with urllib.request.urlopen(req, timeout=600, context=ctx) as r:
                return json.loads(r.read()), None
        except urllib.error.HTTPError as e:
            return None, (e.code, e.read().decode("utf-8", "replace")[:300],
                          e.headers.get("retry-after"))
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            raise LLMError(f"Model server not reachable at {self.url} "
                           f"({getattr(e, 'reason', e)}).")

    def _call(self, system, lines):
        body = {"model": self.model, "temperature": 0,
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": lines}]}
        if self.reasoning:
            body["reasoning_effort"] = self.reasoning
        if self.json_mode == "json_schema":
            body["response_format"] = {"type": "json_schema", "json_schema": {
                "name": "shop_categories", "schema": self._schema(strict_objects=False)}}
        else:
            body["response_format"] = {"type": "json_object"}
        import time
        data, err = self._post(body)
        for _ in range(4):                  # free tiers: wait as long as the server asks
            if not (err and err[0] == 429):
                break
            try:
                wait = min(90.0, float(err[2] or 20))
            except ValueError:
                wait = 20.0
            print(f"  free plan limit: waiting {wait:.0f} s and retrying...", flush=True)
            time.sleep(wait + 1)
            data, err = self._post(body)
        for _ in range(2):                  # gpt-oss sometimes breaks the schema: Groq answers 400
            if not (err and err[0] == 400 and "json_validate_failed" in err[1]):
                break
            print("  reply did not match the JSON schema: retrying...", flush=True)
            data, err = self._post(body)
        if err and err[0] == 400 and "json_validate_failed" in err[1]:
            return None                     # still broken: batch left unknown, not cached
        if err and err[0] == 400 and self.json_mode == "json_schema" and "response_format" in err[1]:
            self.json_mode = "json_object"  # model without schema support: plain JSON mode
            return self._call(system, lines)
        if err:
            code, detail = err[0], err[1]
            if code in (401, 403):
                raise LLMError("The service key is not valid. Check OPEN_LLM_API_KEY.")
            if code == 404:
                raise LLMError(f"Model '{self.model}' not found at {self.url}. "
                               "Check OPEN_LLM_MODEL.")
            if code == 429:
                raise LLMError("Free plan limit reached (429). Try again in a while.")
            raise LLMError(f"Model server error ({code}): {detail}")
        choice = (data.get("choices") or [{}])[0]
        if choice.get("finish_reason") not in (None, "stop"):
            return None                     # cut off: leave the batch unknown
        return (choice.get("message") or {}).get("content")


def make_llm(provider=None, **kw):
    """The real model chosen in .env (LLM_PROVIDER) or by which key is present."""
    from .env import load_env, provider as chosen
    load_env()
    return {"gemini": GeminiLLM, "claude": ClaudeLLM,
            "aperto": OpenModelLLM}[provider or chosen()](**kw)
