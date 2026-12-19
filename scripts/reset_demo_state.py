"""Reset DynamoDB demo state (shelters, teams, plans, and extra nightly logs).

Restores shpres_shelters (bed occupancy), shpres_teams (status), removes
dispatch plans from shpres_plans, and removes any observations added beyond
the seeded data/synthetic/nightly_logs.json baseline.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.config import Config
from backend.database.dynamodb import DynamoDBRepository, _to_dynamodb
from backend.database.repositories import LocalJSONRepository

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


def reset_demo_state(*, region_name: str | None = None, table_prefix: str | None = None) -> None:
    local_repo = LocalJSONRepository(data_dir=Config.DATA_DIR)
    dynamo_repo = DynamoDBRepository(region_name=region_name, table_prefix=table_prefix)

    # 1. Restore shelters to seeded occupancy.
    shelters = local_repo.list_shelters()
    sh_table = dynamo_repo._table("shelters")
    with sh_table.batch_writer() as writer:
        for shelter in shelters:
            writer.put_item(Item=_to_dynamodb(shelter.to_dict()))
    print(f"Restored {dynamo_repo.tables['shelters']}: {len(shelters)} shelters")

    # 2. Restore teams to seeded status.
    teams = local_repo.list_teams()
    tm_table = dynamo_repo._table("teams")
    with tm_table.batch_writer() as writer:
        for team in teams:
            writer.put_item(Item=_to_dynamodb(team.to_dict()))
    print(f"Restored {dynamo_repo.tables['teams']}: {len(teams)} teams")

    # 3. Clear dispatch plans table.
    dynamo_repo.clear_plans()
    print(f"Cleared {dynamo_repo.tables['plans']}")

    # 4. Remove any extra nightly_logs added after seeding (e.g. demo observations).
    seed_log_ids = {log.log_id for log in local_repo.list_nightly_logs()}
    lg_table = dynamo_repo._table("nightly_logs")
    scan_resp = lg_table.scan(ProjectionExpression="log_id")
    all_ids = [item["log_id"] for item in scan_resp.get("Items", [])]
    while "LastEvaluatedKey" in scan_resp:
        scan_resp = lg_table.scan(
            ProjectionExpression="log_id",
            ExclusiveStartKey=scan_resp["LastEvaluatedKey"],
        )
        all_ids.extend(item["log_id"] for item in scan_resp.get("Items", []))

    extras = [lid for lid in all_ids if lid not in seed_log_ids]
    if extras:
        with lg_table.batch_writer() as writer:
            for lid in extras:
                writer.delete_item(Key={"log_id": lid})
    print(f"Removed {len(extras)} extra observation log(s) from {dynamo_repo.tables['nightly_logs']}")


if __name__ == "__main__":
    reset_demo_state()
