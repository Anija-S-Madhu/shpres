# AI, ML & Tooling Disclosure

This document states honestly which components inside **Shpres** use statistical/ML algorithms, which are deterministic non-AI rules, and which cloud AI services are disabled.

## 1. Real Statistical / ML Components in Shpres
- **Poisson-Gamma Conjugate Demand Forecaster (`backend/ml/forecasting.py`):** Per-zone Bayesian count model with Negative Binomial 80% prediction intervals (`scipy.stats.nbinom`, with exact pure-stdlib fallback on AWS Lambda) and online updates persisting `forecast_error`.
- **DBSCAN Haversine Hotspot Clustering (`backend/ml/clustering.py`):** Pure-NumPy density-based spatial clustering (haversine metric) per outreach night with median count aggregation (no summing of overlapping reports).
- **Explainable Priority Scoring (`backend/ml/priority.py`):** Formulaic weighted ranking `(C × P × V) / (1 + T_eff)` with travel-time cap, partial weight for unknown vulnerability flags, vulnerability anti-burial adjustment, and `forecast_only` estimate hotspots for unreported zones.
- **Nearest-Neighbor Capacity-Constrained Routing Heuristic (`backend/ml/routing.py`):** Greedy heuristic (not globally optimal) enforcing team capacity and zero shelter double-booking, with explicit human approval and targeted rerouting.

## 2. Deterministic Non-AI Components (Not LLMs)
- **Volunteer Report Parser (`backend/services/report_parser.py`):** Regex/keyword rules for English and Roman-script Hindi-English (Hinglish). Returns `extraction_method: "rule_based"`.
- **Dispatch Briefings (`backend/services/bedrock_service.py`):** Fixed template (`render_briefing_template`) returning `source: "template"` whenever `BEDROCK_ENABLED=false`.
- **Cold Severity Score (`backend/ml/cold_severity.py`):** Internal Shpres heuristic score in `[0, 1]` (**not** an official IMD cold-wave classification).
- **Travel Time Estimates (`backend/services/location_service.py`):** Haversine distance × `1.3` road-detour factor ÷ `20 km/h` average night speed.

## 3. Disabled / Unimplemented Cloud AI & Services
- **Amazon Bedrock (`backend/services/bedrock_service.py`):** Implemented and tested with mocks only; **NOT available on this AWS account** and **NOT verified live**. Disabled via `BEDROCK_ENABLED=false` (no Bedrock client is instantiated or called).
- **Amazon Location Service:** Placeholder class raising `NotImplementedError`.
- **Amazon EventBridge / Amazon SNS:** Not implemented.

## 4. Development Tooling
- **Antigravity (AI coding assistant):** Used during development for scaffolding, tests, documentation, AWS deployment automation via `boto3`, and this pre-submission audit.
- **External live data API:** Open-Meteo Forecast API (no API key required) for 3-day Delhi temperature and wind forecasts.
- **Landing hero visual:** `frontend/assets/hands.png` was provided by the project author (not generated or modified by the backend).
