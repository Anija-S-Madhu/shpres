# Evaluation Results (SYNTHETIC)

> **Data disclaimer:** All numbers below were produced by running Shpres's own code on **synthetic data** (`data/synthetic/`, fixed seed, `is_synthetic: true`) or the 30 hand-labelled test messages in `tests/data/labelled_reports.json`. These are **not** real-world accuracy results and must not be represented as such.

## 1. Poisson-Gamma Rolling One-Step-Ahead Backtest (`[SYNTHETIC]`)
Command: `python -m backend.ml.evaluation`

Each zone-night `t` is predicted using only nights strictly before `t` (no future leakage).

| Metric | Value |
| --- | --- |
| Zones evaluated | `8` |
| Total zone-night predictions | `232` |
| Beta mode | `fixed(0.8)` |
| Poisson-Gamma MAE | `3.8553` |
| Naive baseline MAE (previous night) | `6.1853` |
| MAE improvement over baseline | `2.3300` |
| 80% interval coverage | `84.9%` |

## 2. 30-Night Dispatch Strategy Simulation (`[SYNTHETIC]`)
Command: `python -m backend.ml.simulation`

All 5 teams reset to `available` at the start of each night. Team-hours include haversine travel estimates plus 15 min handling per leg.

| Strategy | People Reached | Team-Hours | Reached / Team-Hr | Shelter Violations | Feasibility |
| --- | ---: | ---: | ---: | ---: | ---: |
| `last_night_locations` | `1582` | `114.61` | `13.803` | `0` | `100.0%` |
| `forecast_driven` | `1588` | `115.90` | `13.701` | `0` | `100.0%` |
| `oracle` | `1595` | `116.99` | `13.633` | `0` | `100.0%` |

**Honest takeaway:** `forecast_driven` does **not** beat `last_night_locations` on `reached/team_hr` (`13.701` vs `13.803`). It reaches slightly more total people (`1588` vs `1582`) by spending slightly more team-hours (`115.90` vs `114.61`), with `0` shelter capacity violations across all three strategies.

## 3. DBSCAN Haversine Clustering (`[SYNTHETIC]`)
Command: `python -m pytest tests/test_clustering.py -s -q`

| Setting | Mean ARI |
| --- | ---: |
| `eps=150m`, 30 synthetic nights | `0.9873` |
| `eps=500m`, 30 synthetic nights | `0.8072` |
| Well-separated zones (`eps=150m`) | `1.0000` |

## 4. Rule-Based Report Parser (`tests/data/labelled_reports.json`)
Command: `python scripts/eval_parser.py`

Deterministic regex/keyword parser (**not AI / not an LLM**; `BEDROCK_ENABLED=false`).

| Metric | Value |
| --- | ---: |
| Count accuracy (exact min/max) | `28/28` (`100.0%`) |
| Flag accuracy (children/elderly/disability) | `89/90` (`98.9%`) |
| Zone match accuracy | `30/30` (`100.0%`) |
| Manual-review decision accuracy | `30/30` (`100.0%`) |

Known mismatch (`1/30`):
- `lbl_15`: `"Kashmiri Gate ke park mein 10-13 log hain, ek disabled uncle bhi hain."` → `elderly` expected `True`, got `False`.
