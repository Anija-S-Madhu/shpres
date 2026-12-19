"""Create Shpres DynamoDB tables with on-demand billing (PAY_PER_REQUEST)."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.config import Config
from backend.database.dynamodb import table_names

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


def _table_definitions(prefix: str) -> list[dict]:
    names = table_names(prefix)
    return [
        {
            "TableName": names["reports"],
            "BillingMode": "PAY_PER_REQUEST",
            "AttributeDefinitions": [
                {"AttributeName": "report_id", "AttributeType": "S"},
                {"AttributeName": "zone_id", "AttributeType": "S"},
                {"AttributeName": "timestamp", "AttributeType": "S"},
            ],
            "KeySchema": [{"AttributeName": "report_id", "KeyType": "HASH"}],
            "GlobalSecondaryIndexes": [
                {
                    "IndexName": "zone_id-timestamp-index",
                    "KeySchema": [
                        {"AttributeName": "zone_id", "KeyType": "HASH"},
                        {"AttributeName": "timestamp", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                }
            ],
        },
        {
            "TableName": names["shelters"],
            "BillingMode": "PAY_PER_REQUEST",
            "AttributeDefinitions": [
                {"AttributeName": "shelter_id", "AttributeType": "S"},
            ],
            "KeySchema": [{"AttributeName": "shelter_id", "KeyType": "HASH"}],
        },
        {
            "TableName": names["teams"],
            "BillingMode": "PAY_PER_REQUEST",
            "AttributeDefinitions": [
                {"AttributeName": "team_id", "AttributeType": "S"},
            ],
            "KeySchema": [{"AttributeName": "team_id", "KeyType": "HASH"}],
        },
        {
            "TableName": names["nightly_logs"],
            "BillingMode": "PAY_PER_REQUEST",
            "AttributeDefinitions": [
                {"AttributeName": "log_id", "AttributeType": "S"},
                {"AttributeName": "zone_id", "AttributeType": "S"},
                {"AttributeName": "date", "AttributeType": "S"},
            ],
            "KeySchema": [{"AttributeName": "log_id", "KeyType": "HASH"}],
            "GlobalSecondaryIndexes": [
                {
                    "IndexName": "zone_id-date-index",
                    "KeySchema": [
                        {"AttributeName": "zone_id", "KeyType": "HASH"},
                        {"AttributeName": "date", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                }
            ],
        },
        {
            "TableName": names["plans"],
            "BillingMode": "PAY_PER_REQUEST",
            "AttributeDefinitions": [
                {"AttributeName": "plan_id", "AttributeType": "S"},
            ],
            "KeySchema": [{"AttributeName": "plan_id", "KeyType": "HASH"}],
        },
    ]


def create_tables(*, region_name: str | None = None, table_prefix: str | None = None) -> None:
    region = region_name or Config.AWS_REGION
    prefix = Config.DYNAMODB_TABLE_PREFIX if table_prefix is None else table_prefix
    client = boto3.client("dynamodb", region_name=region)

    for spec in _table_definitions(prefix):
        name = spec["TableName"]
        try:
            logger.info("AWS DynamoDB CreateTable table=%s region=%s", name, region)
            client.create_table(**spec)
            waiter = client.get_waiter("table_exists")
            waiter.wait(TableName=name)
            print(f"Created table: {name}")
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ResourceInUseException":
                print(f"Table already exists: {name}")
            else:
                raise


if __name__ == "__main__":
    create_tables()
