"""Where every file lives, and a one-time move from the old Italian names.

The prototype used to write output/reale, input/correzioni.json and so on. migrate() renames
those to the English names on the first run, never overwriting and never deleting anything.
"""
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
IN = HERE / "input"
OUT = HERE / "output"

ARCHIVE = IN / "archive"                     # older CSVs and inputs, moved here, never deleted
LABELS_FILLED = IN / "labels_filled.xlsx"    # your labels, only to measure accuracy
CORRECTIONS = IN / "corrections.json"        # your corrections from the dashboard
LLM_ANSWERS = IN / "llm_answers.json"        # optional hand-written answers (command line)

REAL = OUT / "real"                          # results of run_real.py: PERSONAL DATA, git-ignored
CATEGORIZED = REAL / "categorized_transactions.xlsx"
LABELS_SHEET = REAL / "labels.xlsx"
KNOWN_SHOPS = REAL / "known_shops.json"
LLM_CACHE = REAL / "llm_answers_cache.json"
OSM_DIR = REAL / "osm"

SIM = OUT / "simulation"                     # results of run.py: fake data
SIM_CHART = SIM / "cascade.png"
SIM_MONTHLY = SIM / "monthly_simulation.csv"
SIM_GIULIA = SIM / "giulia_transactions.csv"
SIM_REPORT = SIM / "console_report.txt"

# old Italian path -> new path (folders first, then the files inside them)
_OLD = [
    (IN / "archivio", ARCHIVE),
    (IN / "etichette_compilate.xlsx", LABELS_FILLED),
    (IN / "correzioni.json", CORRECTIONS),
    (OUT / "reale", REAL),
    (REAL / "transazioni_categorizzate.xlsx", CATEGORIZED),
    (REAL / "etichette.xlsx", LABELS_SHEET),
    (REAL / "negozi_conosciuti.json", KNOWN_SHOPS),
    (REAL / "risposte_llm_cache.json", LLM_CACHE),
    (OUT / "simulazione", SIM),
    (SIM / "cascata.png", SIM_CHART),
    (SIM / "simulazione_mensile.csv", SIM_MONTHLY),
    (SIM / "giulia_transazioni.csv", SIM_GIULIA),
    (SIM / "risultato_console.txt", SIM_REPORT),
]


def migrate():
    """Rename old files and folders to the new names. Safe to call on every start."""
    moved = []
    for old, new in _OLD:
        if not old.exists():
            continue
        if not new.exists():
            new.parent.mkdir(parents=True, exist_ok=True)
            old.rename(new)
            moved.append(f"{old.relative_to(HERE)} -> {new.relative_to(HERE)}")
        elif old.is_dir():                   # both folders exist: move what is missing
            for item in old.iterdir():
                if not (new / item.name).exists():
                    item.rename(new / item.name)
            if not any(old.iterdir()):
                old.rmdir()
    return moved
