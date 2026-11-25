# MCC confidence check: design

Date: 2026-11-25
Status: approved in brainstorming, waiting for spec review

## Problem

Today an MCC found in the `MCC` table (`real/brands.py`) is trusted blindly. Only one code
(`5813`, listed in `MCC_ASK_LLM`) is sent to the LLM first. Bank MCCs are often generic or
wrong for the actual shop (example: a sports association registered as `5813`, bars), and
nothing checks whether amount, hours, name or OpenStreetMap agree with the code.

## Goal

When the MCC is the level that would decide a shop, compute a confidence score from several
signals. A high score keeps today's behavior. A low score marks the shop as "MCC unsure":
OpenStreetMap decides if it finds a different category, otherwise the LLM is asked with the
reasons, and as a last resort the MCC itself is used, flagged for review.

## Scope

- In scope: shops that today reach the MCC level of the cascade (no correction, no chain,
  no keyword, no similar name decided them).
- Out of scope: checking name-based levels against the MCC (brand, keyword, twin stay as
  they are); a machine-learning model (possible later as one more signal).

## Decisions

| Topic | Decision |
|---|---|
| Who decides on doubt | Mixed: script scores, LLM only for low scores |
| Normal amounts | Fixed table blended with the user's own history |
| Direction of the check | Only when the MCC would decide |
| Order on doubt | OpenStreetMap (only if it differs from the MCC), then LLM, then MCC with level "MCC (unsure)" |
| Scoring method | Weighted sum of signals, fixed weights |
| Unit of scoring | Per shop (median amount, usual hours), not per payment |

## Components

### New module `real/mcc_check.py`

Pure logic: no LLM calls, no file access, testable alone.

- `MCC_TRUST: dict[str, float]`: base reliability of a code, 0..1. Specific codes high
  (`5411`, `5912`, `5541`: 0.9), restaurants medium (`5812`: 0.7), mixed codes low
  (`5813`: 0.35). Codes in `MCC` without an entry: 0.6.
- `FIXED_RANGES: dict[str, tuple[float, float]]`: plausible amount range in EUR per
  subcategory (pubs 2-80, fast food 3-40, supermarkets 1-250, ...).
- `HOURS: dict[str, set[int]]`: plausible hours per subcategory (pubs 10-04, supermarkets
  7-21, ...). Subcategories without an entry: hours signal skipped.
- `NAME_HINTS: dict[str, str]`: weak words in a shop name and the main category they
  suggest (`TENNIS`, `CALCIO`, `VEREIN` -> Health and personal care; `MEDICO`, `ARZT` ->
  Health and personal care; `OFFICINA`, `WERKSTATT` -> Transport; `SCUOLA`, `SCHULE` ->
  Other). A hint conflicts when its main category differs from the MCC one. Only words
  that are NOT keywords belong here: a keyword (`ASD`, `PALESTRA`, `SPORT`) already decides
  the shop before the MCC level, so it can never reach this check. A test enforces it.
- `learn_ranges(samples) -> dict[str, tuple[float, float]]`: `samples` is a list of
  `(subcategory, amount)` from reliable levels only (user correction, chain dictionary,
  keywords). Per subcategory: p5 and p95 of the user's amounts, blended with the fixed
  range using `w = n / (n + K)`, `K = 20`:
  `range = w * user_range + (1 - w) * fixed_range` (each bound blended separately).
  Subcategories with no fixed range and n < 5: no range.
- `score(code, main, sub, amounts, hours, name, osm_main=None, ranges=FIXED_RANGES)
  -> (float, list[tuple[str, str]])`: returns the score and `(kind, text)` reasons.

### Scoring

Start from `MCC_TRUST[code]`, then:

- Amount: median of `amounts` outside the range: subtract
  `min(0.4, 0.2 * |log2(median / nearest_bound)|)`. Halved when the shop has fewer than 3
  payments. Reason: `"median amount 180.00 EUR > 40.00 EUR (Fast food)"`.
- Hours: subtract `0.3 * share of payments outside HOURS[sub]`. Skipped when the CSV has
  no time. Reason: `"62% of payments outside usual hours"`.
- Name: a hint word with a different main category: subtract 0.4. Reason:
  `"name contains 'TENNIS' (Health and personal care)"`.
- OpenStreetMap: different main category: subtract 0.3; same main category: add 0.1.
  Skipped without an OSM hit. Reason: `"OpenStreetMap says Health and personal care"`.

Clamp to 0..1. Shop is "MCC unsure" when `score < MCC_MIN_SCORE` (default 0.5, read from
`.env`).

Worked example: code `5813` (Pubs and cocktail bars), name with `TENNIS`: 0.35 - 0.4 → 0.0,
unsure.

Reasons carry a kind (`code`, `amount`, `hours`, `name`, `osm`). Amount and hours reasons
are sent to the LLM only with `--profile`, as today's profile: by default no amount leaves
the computer (see `spark/llm.py`).

## Changes to `run_real.py`

- New method `learn_mcc_scores(txs)`, called after `learn_mcc`, `learn_places`,
  `learn_profiles` and after OSM is loaded. Builds the reliable samples, calls
  `learn_ranges`, then stores `self.mcc_score[shop] = (score, reasons)` for every shop
  whose MCC is in the table.
- `mcc_hit(key, fallback)`: replaces the `MCC_ASK_LLM` check with
  `self.mcc_unsure(key)`. Unsure shops answer only with `fallback=True`. It always uses the
  shop's most frequent code (`mcc_of`), never a single transaction's code, so one shop gets
  one level.
- Only shops that reach the MCC level are scored: corrections, chains and keywords are
  skipped, and twins are left out of the unsure count and report.
- `MCC_ASK_LLM` is removed from `real/brands.py`; `5813` gets a low `MCC_TRUST`.
- New helper `osm_overrides(key, description)`: true when the shop is unsure and OSM has a
  hit whose main category differs from the MCC one. An OSM hit that agrees with the MCC
  does not settle an unsure shop: the doubt came from other signals, so the LLM is asked.
- `prepare_llm`: unsure shops are included unless `osm_overrides` is true. The current
  filter `not self.osm_hit(...)` is replaced for unsure shops by `not osm_overrides(...)`,
  so an agreeing OSM hit no longer keeps them out. Their reasons are appended to the
  context string sent with the MCC. The LLM cache key (`akey`) does not change.
- Unsure shop, who decides:

  | OpenStreetMap result | Decides |
  |---|---|
  | Different main category from the MCC | OpenStreetMap |
  | Same main category as the MCC | LLM |
  | No hit (or `--osm` off) | LLM |
  | ...and the LLM has no answer | MCC, level "MCC (unsure)" |

- `categorize`, unsure shop: OSM hit with a different category (level OSM), else LLM
  answer, else MCC table answer with new level `L_MCC_UNSURE = "MCC (unsure)"`.
  Confident MCC: unchanged. OSM is only available with `--osm` and for cities in
  `OSM_CITIES`; without it the order is LLM, then MCC (unsure).
- `LEVELS` gets `L_MCC_UNSURE`; the dashboard shows it among the cases to review.
- Report: new section "Unsure MCC" listing shop, code, score, reasons and final level.

## Error handling

- Missing hour, city or OSM data: that signal is skipped, never penalized.
- `MCC_MIN_SCORE` not a number: warn once and use 0.5.
- User corrections always win; the score never touches them.

## Testing

- `tests/test_mcc_check.py` with `unittest` (no new dependency):
  - each signal, with and without penalty;
  - `learn_ranges` blend at n = 0, 20, 80;
  - code `5813` + `ASD` name gives unsure;
  - normal supermarket on `5411` stays confident;
  - fewer than 3 payments halves the amount penalty.
- `run_real.py` order on unsure shops: OSM with a different category wins without an LLM
  call; OSM agreeing with the MCC still goes to the LLM; no OSM and no LLM answer gives
  "MCC (unsure)".
- Cascade tests in `tests/test_cascade_mcc.py`: `RealCascade` on hand-built transactions
  with MCC, a fake OpenStreetMap and a fake LLM.
- Real Revolut CSV has no MCC: run it to confirm no change.
