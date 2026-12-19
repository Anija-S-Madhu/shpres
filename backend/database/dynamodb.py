"""AWS DynamoDB implementation of the Shpres DataRepository interface.

Credentials must come exclusively from the environment or the AWS credential
chain. No secrets are ever hardcoded, logged, or printed.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from decimal import Decimal
from typing import Any, TypeVar

import boto3
from botocore.exceptions import ClientError

from backend.config import Config
from backend.database.models import NightlyLog, Report, Shelter, Team
from backend.utils.exceptions import (
    InsufficientCapacityError,
    NotFoundError,
    ValidationError,
)
from backend.utils.validators import (
    validate_nightly_log,
    validate_report,
    validate_shelter,
    validate_team,
)

logger = logging.getLogger(__name__)
T = TypeVar("T")


def _to_dynamodb(value: Any) -> Any:
    """Convert floats recursively into ``Decimal`` for boto3 DynamoDB writes."""
    if isinstance(value, bool):
        return value
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {k: _to_dynamodb(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_to_dynamodb(v) for v in value]
    return value


def _from_dynamodb(value: Any) -> Any:
    """Convert DynamoDB ``Decimal`` values back into native Python int/float."""
    if isinstance(value, Decimal):
        return int(value) if value == int(value) else float(value)
    if isinstance(value, dict):
        return {k: _from_dynamodb(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_from_dynamodb(v) for v in value]
    return value


def table_names(prefix: str | None = None) -> dict[str, str]:
    """Return canonical DynamoDB table names for all five Shpres entities."""
    pfx = Config.DYNAMODB_TABLE_PREFIX if prefix is None else prefix
    return {
        "reports": f"{pfx}reports",
        "shelters": f"{pfx}shelters",
        "teams": f"{pfx}teams",
        "nightly_logs": f"{pfx}nightly_logs",
        "plans": f"{pfx}plans",
    }


class DynamoDBRepository:
    """DynamoDB-backed repository with atomic conditional shelter bed updates."""

    def __init__(
        self,
        *,
        region_name: str | None = None,
        table_prefix: str | None = None,
        resource: Any = None,
    ) -> None:
        self.region_name = region_name or Config.AWS_REGION
        self.tables = table_names(table_prefix)
        self._resource = resource or boto3.resource("dynamodb", region_name=self.region_name)

    def _table(self, key: str) -> Any:
        return self._resource.Table(self.tables[key])

    def _put_new(
        self,
        table_key: str,
        item: Any,
        id_attr: str,
        validator: Callable[[dict[str, Any]], T],
    ) -> T:
        validated = validator(item.to_dict())
        table_name = self.tables[table_key]
        logger.info("AWS DynamoDB PutItem (new) table=%s %s=%s", table_name, id_attr, getattr(validated, id_attr))
        try:
            self._table(table_key).put_item(
                Item=_to_dynamodb(validated.to_dict()),
                ConditionExpression=f"attribute_not_exists({id_attr})",
            )
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code")
            if code == "ConditionalCheckFailedException":
                raise ValidationError(
                    f"Duplicate {id_attr}: '{getattr(validated, id_attr)}' already exists."
                ) from exc
            raise
        return validated

    def _get(
        self,
        table_key: str,
        id_attr: str,
        entity_id: str,
        validator: Callable[[dict[str, Any]], T],
    ) -> T | None:
        table_name = self.tables[table_key]
        logger.info("AWS DynamoDB GetItem table=%s %s=%s", table_name, id_attr, entity_id)
        response = self._table(table_key).get_item(Key={id_attr: entity_id})
        raw = response.get("Item")
        if raw is None:
            return None
        return validator(_from_dynamodb(raw))

    def _list(
        self,
        table_key: str,
        validator: Callable[[dict[str, Any]], T],
    ) -> list[T]:
        table = self._table(table_key)
        logger.info("AWS DynamoDB Scan table=%s", self.tables[table_key])
        items: list[dict[str, Any]] = []
        response = table.scan()
        items.extend(response.get("Items", []))
        while "LastEvaluatedKey" in response:
            response = table.scan(ExclusiveStartKey=response["LastEvaluatedKey"])
            items.extend(response.get("Items", []))
        return [validator(_from_dynamodb(raw)) for raw in items]

    def _update(
        self,
        table_key: str,
        item: Any,
        id_attr: str,
        validator: Callable[[dict[str, Any]], T],
    ) -> T:
        validated = validator(item.to_dict())
        entity_id = getattr(validated, id_attr)
        logger.info("AWS DynamoDB PutItem (update) table=%s %s=%s", self.tables[table_key], id_attr, entity_id)
        try:
            self._table(table_key).put_item(
                Item=_to_dynamodb(validated.to_dict()),
                ConditionExpression=f"attribute_exists({id_attr})",
            )
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code")
            if code == "ConditionalCheckFailedException":
                raise NotFoundError(f"Record with {id_attr}='{entity_id}' was not found.") from exc
            raise
        return validated

    # --- Reports ---
    def add_report(self, report: Report) -> Report:
        return self._put_new("reports", report, "report_id", validate_report)

    def get_report(self, report_id: str) -> Report | None:
        return self._get("reports", "report_id", report_id, validate_report)

    def list_reports(self) -> list[Report]:
        return self._list("reports", validate_report)

    def update_report(self, report: Report) -> Report:
        return self._update("reports", report, "report_id", validate_report)

    # --- Shelters ---
    def add_shelter(self, shelter: Shelter) -> Shelter:
        return self._put_new("shelters", shelter, "shelter_id", validate_shelter)

    def get_shelter(self, shelter_id: str) -> Shelter | None:
        return self._get("shelters", "shelter_id", shelter_id, validate_shelter)

    def list_shelters(self) -> list[Shelter]:
        return self._list("shelters", validate_shelter)

    def update_shelter(self, shelter: Shelter) -> Shelter:
        return self._update("shelters", shelter, "shelter_id", validate_shelter)

    def update_shelter_beds(self, shelter_id: str, bed_delta: int) -> Shelter:
        """Atomically update ``occupied_beds`` with a DynamoDB ConditionExpression.

        Enforces ``0 <= occupied_beds + bed_delta <= total_beds`` atomically.
        Note: DynamoDB ConditionExpression does not support inline arithmetic,
        so we pass ``:max_occ = total_beds - bed_delta`` and guard
        ``total_beds = :total`` in the condition.
        """
        if isinstance(bed_delta, bool) or not isinstance(bed_delta, int):
            raise ValidationError("bed_delta must be an integer.")

        current = self.get_shelter(shelter_id)
        if current is None:
            raise NotFoundError(f"Shelter '{shelter_id}' was not found.")

        table_name = self.tables["shelters"]
        logger.info(
            "AWS DynamoDB UpdateItem (atomic bed update) table=%s shelter_id=%s delta=%s",
            table_name,
            shelter_id,
            bed_delta,
        )

        if bed_delta >= 0:
            max_allowed_occupied = current.total_beds - bed_delta
            condition = (
                "attribute_exists(shelter_id) AND total_beds = :total "
                "AND occupied_beds <= :max_occ"
            )
            expr_values = {
                ":delta": bed_delta,
                ":total": current.total_beds,
                ":max_occ": max_allowed_occupied,
            }
        else:
            condition = "attribute_exists(shelter_id) AND occupied_beds >= :min_occ"
            expr_values = {
                ":delta": bed_delta,
                ":min_occ": -bed_delta,
            }

        try:
            response = self._table("shelters").update_item(
                Key={"shelter_id": shelter_id},
                UpdateExpression="SET occupied_beds = occupied_beds + :delta",
                ConditionExpression=condition,
                ExpressionAttributeValues=expr_values,
                ReturnValues="ALL_NEW",
            )
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code")
            if code == "ConditionalCheckFailedException":
                raise InsufficientCapacityError(
                    f"Atomic bed update refused for shelter '{shelter_id}' "
                    f"(delta={bed_delta}, total_beds={current.total_beds})."
                ) from exc
            raise

        return validate_shelter(_from_dynamodb(response["Attributes"]))

    # --- Teams ---
    def add_team(self, team: Team) -> Team:
        return self._put_new("teams", team, "team_id", validate_team)

    def get_team(self, team_id: str) -> Team | None:
        return self._get("teams", "team_id", team_id, validate_team)

    def list_teams(self) -> list[Team]:
        return self._list("teams", validate_team)

    def update_team(self, team: Team) -> Team:
        return self._update("teams", team, "team_id", validate_team)

    # --- NightlyLogs ---
    def add_nightly_log(self, log: NightlyLog) -> NightlyLog:
        return self._put_new("nightly_logs", log, "log_id", validate_nightly_log)

    def get_nightly_log(self, log_id: str) -> NightlyLog | None:
        return self._get("nightly_logs", "log_id", log_id, validate_nightly_log)

    def list_nightly_logs(self) -> list[NightlyLog]:
        return self._list("nightly_logs", validate_nightly_log)

    def update_nightly_log(self, log: NightlyLog) -> NightlyLog:
        return self._update("nightly_logs", log, "log_id", validate_nightly_log)

    # --- Dispatch Plans (O(1) LATEST pointer + plan_id history item) ---
    def save_plan(self, plan: dict[str, Any]) -> dict[str, Any]:
        plan_id = str(plan["plan_id"])
        table = self._table("plans")
        logger.info("AWS DynamoDB PutItem table=%s plan_id=%s", self.tables["plans"], plan_id)
        item = _to_dynamodb(plan)
        table.put_item(Item=item)
        latest_item = _to_dynamodb({**plan, "plan_id": "LATEST", "active_plan_id": plan_id})
        table.put_item(Item=latest_item)
        return plan

    def get_latest_plan(self) -> dict[str, Any] | None:
        logger.info("AWS DynamoDB GetItem table=%s plan_id=LATEST", self.tables["plans"])
        response = self._table("plans").get_item(Key={"plan_id": "LATEST"})
        raw = response.get("Item")
        if raw is None:
            return None
        parsed = _from_dynamodb(raw)
        active_id = parsed.pop("active_plan_id", parsed.get("plan_id"))
        parsed["plan_id"] = active_id
        return parsed

    def clear_plans(self) -> None:
        table = self._table("plans")
        logger.info("AWS DynamoDB Scan+Delete table=%s", self.tables["plans"])
        response = table.scan(ProjectionExpression="plan_id")
        items = response.get("Items", [])
        while "LastEvaluatedKey" in response:
            response = table.scan(
                ProjectionExpression="plan_id",
                ExclusiveStartKey=response["LastEvaluatedKey"],
            )
            items.extend(response.get("Items", []))
        with table.batch_writer() as writer:
            for item in items:
                writer.delete_item(Key={"plan_id": item["plan_id"]})
