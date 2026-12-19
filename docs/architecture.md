# Shpres Architecture

```mermaid
flowchart LR
  V["Volunteer Text Report (EN / Hinglish)"] --> RP["Rule-Based Parser (report_parser.py)"]
  RP -->|"accepted"| REPO["DataRepository (Local JSON / optional DynamoDB)"]
  RP -->|"missing/ambiguous/unknown"| MR["needs_manual_review (HTTP 422)"]

  OM["Open-Meteo Forecast API"] --> WS["Weather Service"]
  WS --> CS["Internal Cold Severity Heuristic (0-1)"]

  REPO --> CL["DBSCAN Haversine Clustering (median aggregation)"]
  REPO --> FC["Poisson-Gamma Forecaster + 80% NegBin Interval"]
  CS --> FC
  CS --> PR["Priority Scoring C*P*V/(1+T) + Anti-Burial Rule"]
  CL --> PR
  FC -->|"forecast_only zones"| PR

  PR --> RT["Nearest-Neighbor Routing Heuristic (capacity-checked)"]
  REPO --> RT
  RT -->|"status: proposed"| HA["Explicit Human Approval (/api/dispatch/approve)"]
  HA -->|"status: approved"| RR["Reroute on Full Shelter (/api/dispatch/reroute)"]

  OBS["Actual Headcount (/api/observations)"] --> FC
```

## Key Design Decisions
- **Honest Provenance**: All synthetic records carry `is_synthetic: true`. The UI displays `SYNTHETIC DATA`, `SIMULATED SCENARIO`, and `ESTIMATE` badges wherever applicable.
- **No LLM Dependency**: `BEDROCK_ENABLED=false` by default. Report parsing uses deterministic regex/keyword rules (`extraction_method: "rule_based"`), and dispatch briefings use a fixed template (`source: "template"`).
- **No Double-Counting**: DBSCAN clusters use the **median** of report min/max/midpoint counts rather than summing overlapping sightings.
- **No Double-Booking**: Both `LocalJSONRepository` and `DynamoDBRepository` enforce `0 <= occupied_beds <= total_beds` atomically (`ConditionalCheckFailedException` → `InsufficientCapacityError`).
- **Human-in-the-Loop**: Dispatch plans are created as `proposed` and become `approved` only via explicit human action.
- **Privacy**: Data models contain no person names, photos, phone numbers, or other personal identifiers.
- **Modular Storage**: `REPOSITORY_BACKEND=local|dynamodb` swaps between `LocalJSONRepository` (default) and `DynamoDBRepository` (see [`docs/dynamodb_schema.md`](dynamodb_schema.md)).
