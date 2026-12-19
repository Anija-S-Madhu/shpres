# AWS & External Integration Status

This document states exactly what is verified live versus mocked or disabled. No unverified integration is claimed to work.

| Component | Status | Notes |
| --- | --- | --- |
| **Local JSON Repository** | Verified live | Default (`REPOSITORY_BACKEND=local`). Runs fully offline with atomic writes. |
| **Open-Meteo Weather API** | Verified live | No API key required. Returns 3-day Delhi `temperature_2m_min` and `wind_speed_10m_max`. |
| **Rule-Based Report Parser** | Verified live | Default (`BEDROCK_ENABLED=false`). Deterministic regex/keyword rules; returns `extraction_method: "rule_based"` (**not AI**). |
| **Template Dispatch Briefings** | Verified live | Default when `BEDROCK_ENABLED=false`. Returns `source: "template"` (**not AI-generated**). |
| **Haversine Travel Time** | Verified live | Estimate only (`1.3×` detour, `20 km/h` city night speed). |
| **Amazon DynamoDB** | Implemented, tested with mocks only, **NOT verified live** | Repository, schema (`docs/dynamodb_schema.md`), `scripts/create_tables.py`, and `scripts/seed_dynamodb.py` are implemented. No AWS credentials are configured in this environment. |
| **Amazon Bedrock (Extraction & Briefings)** | Implemented, tested with mocks only, **NOT verified live** | Bedrock is **not available on this account** and is disabled via `BEDROCK_ENABLED=false`. No Bedrock client is instantiated and no Bedrock call is made while disabled. |
| **Amazon Location Service** | Placeholder only | `AmazonLocationTravelTime` raises `NotImplementedError`. |

## Re-enabling Later (If AWS Access Becomes Available)
1. Configure credentials via environment variables or `aws configure` (never commit secrets).
2. Set `REPOSITORY_BACKEND=dynamodb`, `AWS_REGION`, and (only if Bedrock model access is enabled) `BEDROCK_ENABLED=true` and `BEDROCK_MODEL_ID` in `.env`.
3. Run `scripts/create_tables.py`, `scripts/seed_dynamodb.py`, and `scripts/eval_extraction.py` to verify live before claiming support.
