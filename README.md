# Shpres — Hands of God

**Shpres** is a winter outreach and shelter coordination decision-support prototype built for **Winter Hacks 2026**. It helps outreach coordinators combine cold-weather forecasts, volunteer sighting reports, demand forecasting, hotspot prioritization, and capacity-checked shelter dispatch — always with explicit human approval before teams move.

> **Disclaimer:** Decision-support prototype, not an official emergency system. In an emergency call **112**.
> All bundled datasets under `data/synthetic/` are **SYNTHETIC** (`"is_synthetic": true`) and must never be represented as real people or observations.

## Real AI/ML & Analytical Components
1. **Poisson-Gamma Forecasting with Learning Loop** (`backend/ml/forecasting.py`, `backend/ml/evaluation.py`): Conjugate per-zone Poisson-Gamma model with Negative Binomial 80% prediction intervals (`scipy.stats.nbinom`), optional training-only `beta` estimation (`scipy.optimize`), and online observation updates persisting `forecast_error`.
2. **DBSCAN Haversine Hotspot Clustering** (`backend/ml/clustering.py`): Pure NumPy haversine DBSCAN per outreach night (`18:00–08:00 Asia/Kolkata`) with median aggregation (never sums reports to avoid double-counting) and confidence labels.
3. **Explainable Priority Scoring** (`backend/ml/priority.py`): `Priority = (C × P × V) / (1 + T_eff)` with configurable weights, travel-time cap, partial weight for unknown flags, vulnerability anti-burial rule, and `forecast_only` estimate hotspots for unreported zones.
4. **Nearest-Neighbor Capacity-Constrained Routing Heuristic** (`backend/ml/routing.py`): Greedy heuristic (not globally optimal) preventing team over-allocation and shelter double-booking, supporting splitting, `unsheltered_remaining` gap reporting, explicit human approval (`proposed` → `approved`), and targeted rerouting when a shelter fills.

## Non-AI Components (Honest Labelling)
- **Volunteer Report Parsing** (`backend/services/report_parser.py`): Deterministic **rule-based** regex/keyword parser for English and Roman-script Hindi-English (Hinglish). Returns `extraction_method: "rule_based"` and flags missing/ambiguous counts or unknown zones as `needs_manual_review`. **Not an LLM.**
- **Dispatch Briefings**: Fixed deterministic template with `source: "template"` (**not AI-generated**).
- **Cold Severity Score** (`backend/ml/cold_severity.py`): Internal Shpres heuristic score in `[0, 1]`, **not** an official IMD cold-wave classification.
- **Travel Times** (`backend/services/location_service.py`): Haversine distance × detour factor (`1.3`) ÷ average night speed (`20 km/h`) estimate, **not** live traffic navigation.

## AWS Bedrock Status
**Bedrock is NOT available on this account and is disabled by default (`BEDROCK_ENABLED=false`).** Existing code in `backend/services/bedrock_service.py` is implemented and tested with mocks only — **NOT verified live**. Amazon Location Service is a placeholder only; EventBridge and SNS are **not implemented**. See [`docs/aws_status.md`](docs/aws_status.md), [`docs/architecture.md`](docs/architecture.md), [`docs/evaluation.md`](docs/evaluation.md), and [`docs/ai_tools_used.md`](docs/ai_tools_used.md).

## API Endpoints
All 14 routes registered in `backend/app.py`:

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Health check |
| `GET` | `/api/weather` | 3-day Open-Meteo forecast with internal `cold_severity` heuristic |
| `GET` | `/api/hotspots` | DBSCAN haversine clustered hotspots (median aggregation) |
| `GET` | `/api/forecast` | Per-zone Poisson-Gamma forecast estimates (`?simulate_temp_c=`) |
| `GET` | `/api/priority` | Ranked hotspots with `C, P, V, T` breakdown and `forecast_only` zones (`?simulate_temp_c=`) |
| `POST` | `/api/reports` | Volunteer text report intake (rule-based parser when `BEDROCK_ENABLED=false`) |
| `GET` | `/api/shelters` | List shelters with derived `available_beds` |
| `POST` | `/api/shelters/update` | Capacity-checked atomic shelter bed update (`409` if full) |
| `GET` | `/api/teams` | List outreach teams and statuses |
| `POST` | `/api/dispatch/plan` | Create a `proposed` dispatch plan (requires explicit approval) |
| `POST` | `/api/dispatch/approve` | Human approval (`proposed` → `approved`, teams → `assigned`) |
| `POST` | `/api/dispatch/reroute` | Reroute assignments away from a full shelter |
| `POST` | `/api/observations` | Submit actual headcount observation (learning loop) |
| `GET` | `/api/analytics` | Rolling one-step-ahead backtest metrics (labelled `SYNTHETIC`) |

## Run Locally

### 1. Backend (Flask API on port `5000`)
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt
python -m backend.app
```
No AWS credentials are required. Verify: `curl http://127.0.0.1:5000/api/health`.

### 2. Frontend (static files on port `8080`, zero build step)
```powershell
python -m http.server 8080 --bind 127.0.0.1 --directory frontend
```
Open `http://127.0.0.1:8080/index.html` (landing page) or `http://127.0.0.1:8080/dashboard.html` (all 7 dashboard views). Update `frontend/config.js` to point at API Gateway later.

### 3. Tests & Evaluations
```powershell
python -m pytest -q -s
python data/synthetic/generate_synthetic_data.py
python scripts/eval_parser.py
python -m backend.ml.evaluation
python -m backend.ml.simulation
```
