"""[MOCKED] Unit tests for DynamoDBRepository key logic and atomic bed updates.

NOTE: These tests mock boto3 DynamoDB calls and run completely offline.
They do NOT verify live AWS connectivity or IAM permissions.
"""

from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from botocore.exceptions import ClientError

from backend.database.dynamodb import DynamoDBRepository, _from_dynamodb, _to_dynamodb
from backend.database.models import Report, Shelter
from backend.utils.exceptions import InsufficientCapacityError, NotFoundError, ValidationError


def _make_mock_resource():
    resource = MagicMock()
    table = MagicMock()
    resource.Table.return_value = table
    return resource, table


def test_decimal_conversion_roundtrip():
    raw = {"lat": 28.6675, "count": 12, "flag": True, "nested": [{"x": 0.25}]}
    dynamo_val = _to_dynamodb(raw)
    assert isinstance(dynamo_val["lat"], Decimal)
    assert dynamo_val["flag"] is True
    assert _from_dynamodb(dynamo_val) == raw


def test_add_and_get_report_mocked():
    resource, table = _make_mock_resource()
    repo = DynamoDBRepository(resource=resource)
    report = Report(
        report_id="rep_1",
        zone_id="zone_isbt",
        location="ISBT",
        latitude=28.6667,
        longitude=77.2323,
        min_people=5,
        max_people=8,
        children=True,
        elderly=False,
        disability=False,
        timestamp="2026-12-01T19:00:00Z",
        is_synthetic=True,
    )

    repo.add_report(report)
    put_kwargs = table.put_item.call_args.kwargs
    assert put_kwargs["ConditionExpression"] == "attribute_not_exists(report_id)"
    assert isinstance(put_kwargs["Item"]["latitude"], Decimal)

    table.get_item.return_value = {"Item": put_kwargs["Item"]}
    assert repo.get_report("rep_1") == report


def test_atomic_shelter_bed_update_success_and_refusal_mocked():
    resource, table = _make_mock_resource()
    repo = DynamoDBRepository(resource=resource)

    table.get_item.return_value = {
        "Item": {
            "shelter_id": "sh_1",
            "name": "Test Shelter",
            "latitude": Decimal("28.66"),
            "longitude": Decimal("77.23"),
            "total_beds": Decimal("10"),
            "occupied_beds": Decimal("8"),
            "is_synthetic": True,
        }
    }
    table.update_item.return_value = {
        "Attributes": {
            "shelter_id": "sh_1",
            "name": "Test Shelter",
            "latitude": Decimal("28.66"),
            "longitude": Decimal("77.23"),
            "total_beds": Decimal("10"),
            "occupied_beds": Decimal("10"),
            "is_synthetic": True,
        }
    }

    updated = repo.update_shelter_beds("sh_1", 2)
    assert updated.occupied_beds == 10
    assert updated.available_beds == 0
    call_kwargs = table.update_item.call_args.kwargs
    assert call_kwargs["UpdateExpression"] == "SET occupied_beds = occupied_beds + :delta"
    assert "occupied_beds <= :max_occ" in call_kwargs["ConditionExpression"]
    assert call_kwargs["ExpressionAttributeValues"][":max_occ"] == 8
    assert call_kwargs["ExpressionAttributeValues"][":total"] == 10

    # Simulate ConditionalCheckFailedException when shelter is full
    table.update_item.side_effect = ClientError(
        {"Error": {"Code": "ConditionalCheckFailedException", "Message": "failed"}},
        "UpdateItem",
    )
    with pytest.raises(InsufficientCapacityError):
        repo.update_shelter_beds("sh_1", 1)


def test_atomic_shelter_bed_update_missing_shelter_mocked():
    resource, table = _make_mock_resource()
    repo = DynamoDBRepository(resource=resource)
    table.get_item.return_value = {}
    with pytest.raises(NotFoundError):
        repo.update_shelter_beds("missing", 1)


def test_duplicate_put_raises_validation_error_mocked():
    resource, table = _make_mock_resource()
    repo = DynamoDBRepository(resource=resource)
    table.put_item.side_effect = ClientError(
        {"Error": {"Code": "ConditionalCheckFailedException", "Message": "exists"}},
        "PutItem",
    )
    shelter = Shelter("sh_1", "Test", 28.66, 77.23, 10, 2, True)
    with pytest.raises(ValidationError):
        repo.add_shelter(shelter)


def test_save_and_get_latest_plan_mocked():
    resource, table = _make_mock_resource()
    repo = DynamoDBRepository(resource=resource)
    plan = {
        "plan_id": "plan_001",
        "status": "proposed",
        "total_people_assigned": 27,
        "assignments": [{"people_to_help": 15, "travel_to_hotspot_min": 42.9}],
    }

    repo.save_plan(plan)
    assert table.put_item.call_count == 2
    latest_written = table.put_item.call_args_list[1].kwargs["Item"]
    assert latest_written["plan_id"] == "LATEST"
    assert latest_written["active_plan_id"] == "plan_001"

    table.get_item.return_value = {"Item": latest_written}
    loaded = repo.get_latest_plan()
    assert loaded["plan_id"] == "plan_001"
    assert loaded["status"] == "proposed"
    assert loaded["assignments"][0]["travel_to_hotspot_min"] == 42.9
