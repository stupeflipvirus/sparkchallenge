"""Local dashboard for the SparkLens prototype.

    python dashboard.py            # opens http://127.0.0.1:8765 in the browser

Upload the Revolut CSV (and optionally the filled labels), run the scripts with one click,
see the results and download the Excel files. Listens only on 127.0.0.1: nothing is
reachable from other computers and nothing leaves this machine.
"""
import json
import shutil
import subprocess
import sys
import threading
import webbrowser
from collections import Counter, defaultdict
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from spark.env import PROVIDERS, key_status, provider, read_env, set_value

HERE = Path(__file__).parent
IN = HERE / "input"
OUT = HERE / "output"
PAGE = HERE / "dashboard.html"
HOST, PORT = "127.0.0.1", 8765

# What each upload slot becomes inside input/.
SLOTS = {
    "csv": None,                                # keeps its own name, must end in .csv
    "labels": "etichette_compilate.xlsx",
    "answers": "llm_answers.json",
}
CORRECTIONS = "correzioni.json"                 # written by the dashboard, read by run_real.py
DEPS = ["numpy", "scipy", "sklearn", "matplotlib", "openpyxl"]
_run_lock = threading.Lock()


def missing_deps():
    out = []
    for mod in DEPS:
        try:
            __import__(mod)
        except ImportError:
            out.append("scikit-learn" if mod == "sklearn" else mod)
    return out


def fmt_size(n):
    return f"{n / 1024:.0f} KB" if n >= 1024 else f"{n} B"


def file_info(p):
    st = p.stat()
    return {"name": p.name, "size": fmt_size(st.st_size),
            "modified": datetime.fromtimestamp(st.st_mtime).strftime("%d/%m/%Y %H:%M")}


def status():
    IN.mkdir(exist_ok=True)
    csvs = sorted(IN.glob("*.csv"))
    labels = IN / SLOTS["labels"]
    answers = IN / SLOTS["answers"]
    outputs = {}
    for sub in ("reale", "simulazione"):
        d = OUT / sub
        outputs[sub] = [file_info(p) for p in sorted(d.iterdir())] if d.exists() else []
    return {
        "csv": [file_info(p) for p in csvs],
        "labels": file_info(labels) if labels.exists() else None,
        "answers": file_info(answers) if answers.exists() else None,
        "outputs": outputs,
        "missing_deps": missing_deps(),
        "llm": llm_status(),
        "osm": osm_status(),
        "python": sys.executable,
    }


def _has(module):
    try:
        __import__(module)
        return True
    except ImportError:
        return False


def llm_status():
    from spark.llm import DEFAULT_GEMINI_MODEL, DEFAULT_MODEL, DEFAULT_OPEN_MODEL
    env = read_env()
    sdk = {"gemini": ("google.genai", "google-genai"), "claude": ("anthropic", "anthropic"),
           "aperto": ("json", "")}
    models = {"gemini": env.get("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL,
              "claude": env.get("SPARK_LLM_MODEL") or DEFAULT_MODEL,
              "aperto": env.get("OPEN_LLM_MODEL") or DEFAULT_OPEN_MODEL}
    cache = OUT / "reale" / "risposte_llm_cache.json"
    try:
        cached = len(json.loads(cache.read_text(encoding="utf-8"))) if cache.exists() else 0
    except (OSError, ValueError):
        cached = 0
    return {"provider": provider(), "cached": cached, "providers": {
        p: {**key_status(c["key"]), "name": c["name"], "model": models[p],
            "sdk": _has(sdk[p][0]), "pip": sdk[p][1]} for p, c in PROVIDERS.items()}}


def osm_status():
    folder = OUT / "reale" / "osm"
    files = []
    for f in sorted(folder.glob("*.json")) if folder.exists() else []:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            files.append({"city": d.get("city"), "places": len(d.get("places", [])),
                          "date": datetime.fromtimestamp(d.get("downloaded", 0)).strftime("%d/%m/%Y")})
        except (OSError, ValueError):
            pass
    return {"cities": read_env().get("OSM_CITIES", "Alto Adige"), "cached": files}


def set_cities(raw):
    cities = ", ".join(c.strip() for c in raw.decode("utf-8", "replace").split(",") if c.strip())
    if not cities or len(cities) > 300:
        raise ValueError("Scrivi una o più città separate da virgola, es. Alto Adige, Milano.")
    set_value("OSM_CITIES", cities)


def set_key(prov, raw):
    if prov not in PROVIDERS:
        raise ValueError("Provider sconosciuto.")
    conf = PROVIDERS[prov]
    key = raw.decode("utf-8", "replace").strip()
    if key and (not key.startswith(conf["prefix"]) or any(c.isspace() for c in key) or len(key) < 20):
        raise ValueError(f"Non sembra una chiave {conf['name']}: deve iniziare con "
                         f"{conf['prefix']} e non avere spazi.")
    set_value(conf["key"], key)
    if key:
        set_value("LLM_PROVIDER", prov)


def save_upload(slot, filename, data):
    IN.mkdir(exist_ok=True)
    if slot == "csv":
        if not filename.lower().endswith(".csv"):
            raise ValueError("Serve un file .csv (l'export di Revolut).")
        # Only one CSV may live in input/: older ones go to input/archivio/, never deleted.
        old = list(IN.glob("*.csv"))
        if old:
            arch = IN / "archivio"
            arch.mkdir(exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            for p in old:
                shutil.move(str(p), arch / f"{p.stem}_{stamp}{p.suffix}")
        target = IN / Path(filename).name
    elif slot == "labels":
        if not filename.lower().endswith(".xlsx"):
            raise ValueError("Le etichette devono essere un file .xlsx.")
        target = IN / SLOTS["labels"]
    elif slot == "answers":
        try:
            parsed = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as e:
            raise ValueError(f"JSON non valido: {e}")
        if not isinstance(parsed, dict) or "answers" not in parsed:
            raise ValueError('Il JSON deve avere la forma {"answers": {"NEGOZIO": "Categoria"}}.')
        target = IN / SLOTS["answers"]
    else:
        raise ValueError("Tipo di file sconosciuto.")
    target.write_bytes(data)
    return target.name


def remove_input(slot):
    if slot == "labels":
        p = IN / SLOTS["labels"]
    elif slot == "answers":
        p = IN / SLOTS["answers"]
    else:
        raise ValueError("Si possono togliere solo etichette o risposte LLM.")
    if p.exists():
        arch = IN / "archivio"
        arch.mkdir(exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        shutil.move(str(p), arch / f"{p.stem}_{stamp}{p.suffix}")


def run_script(mode, users=None, llm=False, osm=False, profile=False):
    if mode == "real":
        cmd = ([sys.executable, "run_real.py"] + (["--osm"] if osm else [])
               + (["--llm", "auto"] if llm else []) + (["--profilo"] if llm and profile else []))
    elif mode == "sim":
        cmd = [sys.executable, "run.py"]
        if users:
            cmd += ["--users", str(int(users))]
    else:
        raise ValueError("Modalità sconosciuta.")
    if not _run_lock.acquire(blocking=False):
        raise ValueError("Uno script sta già girando, aspetta che finisca.")
    try:
        started = datetime.now()
        proc = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True, timeout=900,
                              env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8",
                                   "MPLBACKEND": "Agg"})
        secs = (datetime.now() - started).total_seconds()
    finally:
        _run_lock.release()
    if mode == "sim" and proc.returncode == 0:
        (OUT / "simulazione").mkdir(parents=True, exist_ok=True)
        (OUT / "simulazione" / "risultato_console.txt").write_text(proc.stdout, encoding="utf-8")
    result = {"ok": proc.returncode == 0, "code": proc.returncode, "seconds": round(secs, 1),
              "command": " ".join(["python"] + cmd[1:]), "stdout": proc.stdout,
              "stderr": proc.stderr}
    if mode == "real" and proc.returncode == 0:
        result["summary"] = real_summary()
    return result


def read_corrections():
    p = IN / CORRECTIONS
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except ValueError:
        return {}


def taxonomy():
    sys.path.insert(0, str(HERE))
    from real.brands import TAXONOMY
    return {k: list(v) for k, v in TAXONOMY.items()}


def save_correction(raw):
    """{"key": "SHOP", "cat": "Main > Sub"} ; an empty cat removes the correction."""
    try:
        body = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ValueError("Richiesta non valida.")
    key, cat = str(body.get("key", "")).strip(), str(body.get("cat", "")).strip()
    if not key:
        raise ValueError("Negozio mancante.")
    tax = taxonomy()
    main, _, sub = (x.strip() for x in cat.partition(">"))
    if cat and (main not in tax or (sub and sub not in tax[main])):
        raise ValueError("Categoria sconosciuta.")
    data = read_corrections()
    if cat:
        data[key] = cat
    else:
        data.pop(key, None)
    IN.mkdir(exist_ok=True)
    (IN / CORRECTIONS).write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True),
                                  encoding="utf-8")
    return data


def real_summary():
    """Numbers for the result cards, read back from the Excel file run_real.py wrote."""
    path = OUT / "reale" / "transazioni_categorizzate.xlsx"
    if not path.exists():
        return None
    from openpyxl import load_workbook
    ws = load_workbook(path, read_only=True).active
    rows = list(ws.iter_rows(min_row=2, values_only=True))
    if not rows:
        return None
    days = [r[0] for r in rows if r[0]]
    spend_cat = defaultdict(float)
    spend_sub = defaultdict(lambda: defaultdict(float))
    shops_sub = defaultdict(Counter)
    spend_month = defaultdict(float)
    income_month = defaultdict(float)
    levels = Counter()
    unknown = Counter()
    verdict = Counter()
    shops = {}                                   # shop key -> what the system decided
    out_total = in_total = 0.0
    for row in rows:
        day, kind, desc, amount, cat, sub, level, mine, ok = row[:9]
        shop = row[9] if len(row) > 9 else None
        amount = amount or 0
        if amount < 0 and shop and kind != "fee":
            s = shops.setdefault(shop, {"key": shop, "name": desc, "n": 0, "total": 0.0,
                                        "cat": cat, "sub": sub, "level": level})
            s["n"] += 1
            s["total"] += -amount
        key = day.strftime("%Y-%m") if day else "?"
        if amount < 0:
            out_total += -amount
            spend_cat[cat or "Senza categoria"] += -amount
            spend_sub[cat or "Senza categoria"][sub or "Non specificata"] += -amount
            shops_sub[(cat, sub)][desc] += 1
            spend_month[key] += -amount
            if kind == "card":
                levels[level or "?"] += 1
                if level == "da verificare":
                    unknown[desc] += 1
                if ok in ("sì", "NO"):
                    verdict[ok] += 1
        else:
            in_total += amount
            income_month[key] += amount
    months = sorted(set(spend_month) | set(income_month))
    return {
        "movements": len(rows),
        "first": min(days).strftime("%d/%m/%Y") if days else "",
        "last": max(days).strftime("%d/%m/%Y") if days else "",
        "out_total": round(out_total, 2),
        "in_total": round(in_total, 2),
        "card_payments": sum(levels.values()),
        "levels": levels.most_common(),
        "categories": [
            [k, round(v, 2), [[s, round(x, 2), [n for n, _ in shops_sub[(k, s)].most_common(4)]]
                              for s, x in sorted(spend_sub[k].items(), key=lambda kv: -kv[1])]]
            for k, v in sorted(spend_cat.items(), key=lambda kv: -kv[1])],
        "months": [[m, round(spend_month[m], 2), round(income_month[m], 2)] for m in months],
        "unknown": unknown.most_common(12),
        "shops": sorted(({**v, "total": round(v["total"], 2)} for v in shops.values()),
                        key=lambda v: (v["level"] != "da verificare", -v["n"], -v["total"])),
        "corrections": read_corrections(),
        "taxonomy": taxonomy(),
        "accuracy": {"right": verdict["sì"], "wrong": verdict["NO"]} if verdict else None,
    }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False, default=str).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _error(self, msg, code=400):
        self._send(code, {"ok": False, "error": msg})

    def do_GET(self):
        url = urlparse(self.path)
        if url.path in ("/", "/index.html"):
            return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        if url.path == "/api/status":
            return self._send(200, status())
        if url.path == "/api/summary":
            return self._send(200, {"summary": real_summary()})
        if url.path.startswith("/output/"):
            rel = unquote(url.path[len("/output/"):])
            target = (OUT / rel).resolve()
            if OUT.resolve() not in target.parents or not target.is_file():
                return self._error("File non trovato.", 404)
            ctype = {".png": "image/png", ".csv": "text/csv; charset=utf-8",
                     ".txt": "text/plain; charset=utf-8",
                     ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                     }.get(target.suffix, "application/octet-stream")
            extra = {} if target.suffix == ".png" else {
                "Content-Disposition": f'attachment; filename="{target.name}"'}
            return self._send(200, target.read_bytes(), ctype, extra)
        self._error("Pagina non trovata.", 404)

    def do_POST(self):
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        length = int(self.headers.get("Content-Length") or 0)
        data = self.rfile.read(length) if length else b""
        try:
            if url.path == "/api/upload":
                if not data:
                    raise ValueError("File vuoto.")
                name = save_upload(q.get("slot"), unquote(q.get("name", "")), data)
                return self._send(200, {"ok": True, "saved": name, "status": status()})
            if url.path == "/api/remove":
                remove_input(q.get("slot"))
                return self._send(200, {"ok": True, "status": status()})
            if url.path == "/api/correct":
                return self._send(200, {"ok": True, "corrections": save_correction(data)})
            if url.path == "/api/osm-cities":
                set_cities(data)
                return self._send(200, {"ok": True, "status": status()})
            if url.path == "/api/provider":
                if q.get("p") not in PROVIDERS:
                    raise ValueError("Provider sconosciuto.")
                set_value("LLM_PROVIDER", q["p"])
                return self._send(200, {"ok": True, "status": status()})
            if url.path == "/api/key":
                set_key(q.get("p", provider()), b"" if q.get("remove") else data)
                return self._send(200, {"ok": True, "status": status()})
            if url.path == "/api/run":
                res = run_script(q.get("mode"), q.get("users"), q.get("llm") == "1",
                                 q.get("osm") == "1", q.get("profile") == "1")
                res["status"] = status()
                return self._send(200, res)
        except subprocess.TimeoutExpired:
            return self._error("Lo script ha superato i 15 minuti ed è stato fermato.")
        except ValueError as e:
            return self._error(str(e))
        self._error("Azione sconosciuta.", 404)


def main():
    try:
        server = ThreadingHTTPServer((HOST, PORT), Handler)
    except OSError:
        sys.exit(f"La porta {PORT} è occupata: forse la dashboard è già aperta su http://{HOST}:{PORT}")
    url = f"http://{HOST}:{PORT}"
    print(f"Dashboard SparkLens su {url}  (Ctrl+C per chiudere)")
    threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nDashboard chiusa.")


if __name__ == "__main__":
    main()
