# AWS & External Integration Status

This document states **exactly** what has been verified live versus tested with mocks or disabled. No unverified integration is claimed to work.

| Component | Status | Notes |
| --- | --- | --- |
| **Local JSON Repository** | Verified live | Default (`REPOSITORY_BACKEND=local`). Runs offline with atomic writes. |
| **Open-Meteo Weather API** | Verified live | No API key required. Returns 3-day Delhi `temperature_2m_min` and `wind_speed_10m_max`. |
| **Rule-Based Report Parser** | Verified live | Default (`BEDROCK_ENABLED=false`). Deterministic regex/keyword rules; returns `extraction_method: "rule_based"` (**not AI**). |
| **Template Dispatch Briefings** | Verified live | Default when `BEDROCK_ENABLED=false`. Returns `source: "template"` (**not AI-generated**). |
| **Haversine Travel Time** | Verified live | Estimate only (`1.3×` detour, `20 km/h` city night speed). |
| **Amazon DynamoDB (`ap-south-1`)** | **Verified live (partial)** | Verified on live AWS: table creation (`shpres_reports`, `shpres_shelters`, `shpres_teams`, `shpres_nightly_logs`, `PAY_PER_REQUEST`), seeding synthetic items (`733` reports, `6` shelters, `5` teams, `240` nightly logs; all read back with `is_synthetic=true`), atomic `update_shelter_beds` (`+2` succeeded, `+1` on full `65/65` shelter refused via `ConditionalCheckFailedException`, `-2` restored), and live Flask `GET` reads on `/api/shelters`, `/api/hotspots`, and `/api/priority?simulate_temp_c=3` with `REPOSITORY_BACKEND=dynamodb`. Full live dispatch/observation write flows against DynamoDB have not yet been run end-to-end. |
| **Amazon Bedrock (Extraction & Briefings)** | Implemented, tested with mocks only, **NOT verified live** | Bedrock is **not available on this account** and is disabled via `BEDROCK_ENABLED=false`. No Bedrock client is instantiated and no Bedrock call is made while disabled. |
| **Amazon Location Service** | Placeholder only | `AmazonLocationTravelTime` raises `NotImplementedError`. |

## Switching to DynamoDB Locally
Ensure `.env` (or `backend/.env`) exists and sets:
```env
REPOSITORY_BACKEND=dynamodb
AWS_REGION=ap-south-1
BEDROCK_ENABLED=false
```
Credentials are read strictly from the environment or `~/.aws/credentials` (never committed or printed).
