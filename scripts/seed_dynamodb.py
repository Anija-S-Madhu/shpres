"""Seed DynamoDB tables with the local SYNTHETIC dataset (is_synthetic=true)."""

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


def seed_dynamodb(*, region_name: str | None = None, table_prefix: str | None = None) -> dict[str, int]:
    local_repo = LocalJSONRepository(data_dir=Config.DATA_DIR)
    dynamo_repo = DynamoDBRepository(region_name=region_name, table_prefix=table_prefix)

    counts: dict[str, int] = {}
    batches = (
        ("reports", local_repo.list_reports()),
        ("shelters", local_repo.list_shelters()),
        ("teams", local_repo.list_teams()),
        ("nightly_logs", local_repo.list_nightly_logs()),
    )

    for table_key, items in batches:
        table = dynamo_repo._table(table_key)
        logger.info("AWS DynamoDB BatchWrite table=%s count=%d (SYNTHETIC)", dynamo_repo.tables[table_key], len(items))
        with table.batch_writer() as writer:
            for item in items:
                raw = item.to_dict()
                if raw.get("is_synthetic") is not True:
                    raise ValueError(f"Refusing to seed non-synthetic record in {table_key}: {raw}")
                writer.put_item(Item=_to_dynamodb(raw))
        counts[table_key] = len(items)
        print(f"Seeded {dynamo_repo.tables[table_key]}: {len(items)} SYNTHETIC items")

    return counts


if __name__ == "__main__":
    seed_dynamodb()
