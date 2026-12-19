# DynamoDB Schema & Access Patterns

All tables use **on-demand billing (`PAY_PER_REQUEST`)** and are prefixed by `DYNAMODB_TABLE_PREFIX` (default `shpres_`). Synthetic records retain `"is_synthetic": true` on every item.

## Tables

| Table | Partition Key (PK) | Sort Key (SK) | Secondary Index (GSI) |
| --- | --- | --- | --- |
| `shpres_reports` | `report_id` (S) | — | `zone_id-timestamp-index` (PK: `zone_id`, SK: `timestamp`) |
| `shpres_shelters` | `shelter_id` (S) | — | — |
| `shpres_teams` | `team_id` (S) | — | — |
| `shpres_nightly_logs` | `log_id` (S) | — | `zone_id-date-index` (PK: `zone_id`, SK: `date`) |
| `shpres_plans` | `plan_id` (S) | — | — |

## Access Patterns

1. **Get report / shelter / team / log by ID**: `GetItem` on the primary key (`O(1)`).
2. **Save / read latest dispatch plan (Lambda-compatible)**: `PutItem` writes both `plan_id=<id>` and a canonical `plan_id="LATEST"` pointer item (containing `active_plan_id`), enabling `O(1)` `GetItem` for `get_latest_plan()`.
3. **Add record without overwriting**: `PutItem` with `attribute_not_exists(<pk>)`.
4. **Update existing record**: `PutItem` with `attribute_exists(<pk>)`.
5. **List all items** (small hackathon datasets): `Scan` with pagination handling.
6. **Query reports by zone & night window**: `Query` on `shpres_reports` GSI `zone_id-timestamp-index`.
7. **Query nightly logs by zone chronologically**: `Query` on `shpres_nightly_logs` GSI `zone_id-date-index`.
8. **Atomic shelter bed update (no double-booking)**:
   - Because DynamoDB `ConditionExpression` does not support arithmetic expressions (like `occupied_beds + :d <= total_beds`), the repository reads `total_beds` and runs `UpdateItem` with:
     - For `bed_delta > 0`:
       - `UpdateExpression`: `SET occupied_beds = occupied_beds + :delta`
       - `ConditionExpression`: `attribute_exists(shelter_id) AND total_beds = :total AND occupied_beds <= :max_occupied` (where `:max_occupied = total_beds - bed_delta`)
     - For `bed_delta < 0`:
       - `UpdateExpression`: `SET occupied_beds = occupied_beds + :delta`
       - `ConditionExpression`: `attribute_exists(shelter_id) AND occupied_beds >= :min_occupied` (where `:min_occupied = -bed_delta`)
   - `ConditionalCheckFailedException` raises `InsufficientCapacityError` (or `NotFoundError` if the shelter does not exist).
   - `available_beds` is **never** stored in DynamoDB; it is always derived as `total_beds - occupied_beds`.
