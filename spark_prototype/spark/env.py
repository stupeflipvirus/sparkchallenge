"""Read settings (API keys, model, provider) from spark_prototype/.env.

Keys live in this file and nowhere else (it is in .gitignore). One setting per line:

    LLM_PROVIDER=gemini                  # gemini, claude or aperto (= open model)
    OPEN_LLM_URL=https://api.groq.com/openai/v1   # aperto: any OpenAI-compatible server
    OPEN_LLM_MODEL=openai/gpt-oss-120b
    OPEN_LLM_API_KEY=gsk_...             # not needed for a server inside the bank
    GEMINI_API_KEY=AIza...
    ANTHROPIC_API_KEY=sk-ant-...
    GEMINI_MODEL=gemini-3.5-flash-lite   # optional
    SPARK_LLM_MODEL=claude-opus-5-5      # optional, model for Claude
"""
import os
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
KEY = "ANTHROPIC_API_KEY"
PROVIDERS = {
    "gemini": {"key": "GEMINI_API_KEY", "prefix": "AIza", "name": "Google Gemini"},
    "claude": {"key": "ANTHROPIC_API_KEY", "prefix": "sk-ant-", "name": "Anthropic Claude"},
    # open-weight model behind an OpenAI-compatible API: Groq, OpenRouter, vLLM, Ollama...
    "aperto": {"key": "OPEN_LLM_API_KEY", "prefix": "", "name": "Open model (Groq...)"},
}


def read_env(path=ENV_FILE):
    values = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.split(" #", 1)[0].strip().strip('"').strip("'")
        if v:
            values[k.strip()] = v
    return values


def load_env(path=ENV_FILE):
    """Values in .env win over the shell: the file is where the keys are meant to live."""
    values = read_env(path)
    os.environ.update(values)
    return values


def set_value(name, value, path=ENV_FILE):
    """Write or replace NAME=value in .env (empty value removes it), keeping other lines."""
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else [
        "# Impostazioni locali di SparkLens. NON va su git (è nel .gitignore).",
    ]
    lines = [l for l in lines if not l.strip().startswith(name + "=")]
    if value:
        lines.append(f"{name}={value}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        path.chmod(0o600)               # readable only by you
    except OSError:
        pass
    if value:
        os.environ[name] = value
    else:
        os.environ.pop(name, None)


def save_key(key, path=ENV_FILE, name=KEY):
    set_value(name, key, path)


def key_status(name=KEY):
    """Where the key comes from and a masked hint, never the key itself."""
    from_file = read_env().get(name)
    key = from_file or os.environ.get(name)
    if not key:
        return {"set": False}
    return {"set": True, "source": ".env" if from_file else "environment variable",
            "hint": f"{key[:6]}…{key[-4:]}" if len(key) > 14 else "•••"}


def provider():
    """Which LLM to use: LLM_PROVIDER if set, else the one that has a key (Gemini first)."""
    env = {**os.environ, **read_env()}
    chosen = env.get("LLM_PROVIDER", "").strip().lower()
    if chosen in PROVIDERS:
        return chosen
    return next((p for p, c in PROVIDERS.items() if env.get(c["key"])), "gemini")
