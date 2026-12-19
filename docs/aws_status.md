# AWS & External Integration Status

This document states **exactly** what has been verified live versus tested with mocks or disabled. No unverified integration is claimed to work. All AWS resources live strictly in **`ap-south-1`** (account ID masked as `****1785`).

## Live Deployment Endpoints

- **Static Frontend (S3 Website):** `http://shpres-frontend-fa6a34fa.s3-website.ap-south-1.amazonaws.com`
- **Backend API (API Gateway HTTP API):** `https://oy28nxy09h.execute-api.ap-south-1.amazonaws.com`
- **Data disclaimer:** All seeded records carry `is_synthetic: true`. This is a decision-support prototype, not an official emergency system.

## Component Verification Matrix

| Component | Status | Notes |
| --- | --- | --- |
| **Local JSON Repository** | Verified live | Default (`REPOSITORY_BACKEND=local`). Runs offline with atomic writes. |
| **Open-Meteo Weather API** | Verified live | No API key required. Verified live from local Flask and deployed Lambda (`GET /api/weather`). |
| **Rule-Based Report Parser** | Verified live | Default (`BEDROCK_ENABLED=false`). Deterministic regex/keyword rules; returns `extraction_method: "rule_based"` (**not AI**). |
| **Template Dispatch Briefings** | Verified live | Default when `BEDROCK_ENABLED=false`. Returns `source: "template"` (**not AI-generated**). |
| **Haversine Travel Time** | Verified live | Estimate only (`1.3×` detour, `20 km/h` city night speed). |
| **Amazon DynamoDB (`ap-south-1`)** | **Verified live** | Five `PAY_PER_REQUEST` tables: `shpres_reports` (733), `shpres_shelters` (6), `shpres_teams` (5), `shpres_nightly_logs` (240), and `shpres_plans` (stores proposed/approved dispatch plans with a `LATEST` pointer). Verified live: creation, seeding (`is_synthetic=true`), atomic `update_shelter_beds` (success + `ConditionalCheckFailedException` refusal on full shelter), plan write/approve/reroute, observation insert (+1 log), and `scripts/reset_demo_state.py` restore. |
| **AWS Lambda (`shpres-backend`)** | **Verified live** | Python 3.12, 1024 MB, 30 s timeout, `apig-wsgi` adapter (`backend/lambda_handler.py`), 3.15 MB zip + AWS-managed layer `arn:aws:lambda:ap-south-1:336392948345:layer:AWSSDKPandas-Python312:33`. Uses pure-stdlib fallbacks for `nbinom.ppf` and bounded minimization because that layer does not bundle `scipy`, and pure-NumPy haversine DBSCAN (no `scikit-learn`). IAM role `shpres-lambda-role` uses `AWSLambdaBasicExecutionRole` plus least-privilege inline policy `shpres-dynamodb-access` scoped to `arn:aws:dynamodb:ap-south-1:****1785:table/shpres_*`. |
| **Amazon API Gateway (HTTP API `shpres-api`)** | **Verified live** | `$default` route/stage, throttling `rate=10 req/s`, `burst=20`. API Gateway CORS is **OFF**; Flask-CORS handles CORS in one place only, locked to the S3 website origin. Verified live `GET /api/health`, `/api/weather`, `/api/priority?simulate_temp_c=3`, `/api/shelters`, `OPTIONS /api/dispatch/plan`, and full `POST` dispatch/approve/shelter/reroute/observation flow. |
| **Amazon S3 Static Hosting (`shpres-frontend-fa6a34fa`)** | **Verified live (HTTP checks; browser screenshots blocked)** | Hosts only the 18 files from `/frontend` (no `.env`, `data/`, `scripts/`, `backend/`, `tests/`, or `docs/`). Public read (`s3:GetObject`) enabled for this bucket only with Block Public Access disabled solely on this bucket. Deployed `config.js` is generated at upload time with the API Gateway URL; repo's local `frontend/config.js` remains `http://127.0.0.1:5000`. All four probed URLs (`index.html`, `dashboard.html`, `assets/hands.png`, `config.js`) returned HTTP `200` via Python HTTP client. Headless Chrome screenshots of the S3 URL could **not** be captured because Chrome returned `net::ERR_BLOCKED_BY_CLIENT` on the plain-HTTP `s3-website` URL (while `https://.../api/health` and `http://127.0.0.1:8080/index.html` loaded `200` in the same browser). |
| **Amazon Bedrock (Extraction & Briefings)** | Implemented, tested with mocks only, **NOT verified live** | Bedrock is **not available on this account** and is disabled via `BEDROCK_ENABLED=false`. No Bedrock client is instantiated and no Bedrock call is made while disabled. |
| **Amazon Location Service** | Placeholder only | `AmazonLocationTravelTime` raises `NotImplementedError`. |
| **Amazon EventBridge** | Not implemented | Not created or wired into Shpres. |
| **Amazon SNS** | Not implemented | Not created or wired into Shpres. |

## Deployed Architecture (`ap-south-1`)

```mermaid
flowchart LR
    U["Browser (User)"] -->|HTTP GET| S3["S3 Static Website<br/>shpres-frontend-fa6a34fa"]
    U -->|HTTPS + Flask-CORS| APIGW["API Gateway HTTP API<br/>shpres-api (10 rps, burst 20)"]
    APIGW -->|$default proxy| LAM["Lambda: shpres-backend<br/>Python 3.12, 1024 MB<br/>AWSSDKPandas-Python312:33"]
    LAM -->|Open-Meteo HTTPS| OM["Open-Meteo Forecast API"]
    LAM -->|IAM: shpres_* only| DDB["DynamoDB (On-Demand)<br/>reports, shelters, teams,<br/>nightly_logs, plans"]
```

## Estimated Cost Drivers (Demo / Hackathon Scale)

Actual charges depend on traffic and AWS Free Tier eligibility. Primary cost drivers for this architecture:

1. **AWS Lambda (`shpres-backend`):** Billed per request and GB-second (`1024 MB` memory × execution duration). At demo volume (hundreds–low thousands of requests/day), typically well within the always-free monthly tier (`1M` requests, `400,000 GB-s`).
2. **Amazon API Gateway (HTTP API):** Billed per million requests (HTTP API is lower cost than REST API). Negligible at demo scale.
3. **Amazon DynamoDB (`PAY_PER_REQUEST`):** On-demand RCU/WCU billing + small storage (<1 MB for synthetic dataset). Zero fixed idle cost; full-table scans on `shpres_reports` (733 items) and `shpres_nightly_logs` (240 items) are the main per-request read-unit driver.
4. **Amazon S3 (`shpres-frontend-fa6a34fa`):** Storage (~4.9 MB, dominated by `assets/hands.png` at ~4.5 MB) + GET requests + outbound data transfer. Keeping `hands.png` cached avoids repeated 4.5 MB egress on reloads.
5. **CloudWatch Logs (`/aws/lambda/shpres-backend`):** Minimal log volume unless debug logging is enabled (`DEBUG=false` in production).
6. **Disabled services (₹0 / \$0):** Amazon Bedrock (`BEDROCK_ENABLED=false`) and Amazon Location Service (placeholder only).

## Operations & Teardown

- **Reset demo state:** `python scripts/reset_demo_state.py` (restores `shpres_shelters`, `shpres_teams`, clears `shpres_plans`, removes extra logs from `shpres_nightly_logs`).
- **Teardown preview (dry run):** `python scripts/teardown_aws.py`
- **Delete all `shpres-*` resources:** `python scripts/teardown_aws.py --confirm-delete` (do not run unless retiring the deployment).

## Switching to DynamoDB Locally

Ensure `backend/.env` exists and sets:

```env
REPOSITORY_BACKEND=dynamodb
AWS_REGION=ap-south-1
BEDROCK_ENABLED=false
```

On Lambda, `AWS_REGION` is reserved and supplied automatically by the runtime; `backend/config.py` falls back `AWS_REGION` → `AWS_DEFAULT_REGION` → `ap-south-1`. Credentials are read strictly from the environment or `~/.aws/credentials` (never committed or printed).
