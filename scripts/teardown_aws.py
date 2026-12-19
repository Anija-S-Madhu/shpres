"""Tear down all Shpres AWS resources in ap-south-1.

Safety:
  Without --confirm-delete, this script performs a DRY RUN and only lists the
  resources it would delete.

Usage:
  python scripts/teardown_aws.py                    # dry run
  python scripts/teardown_aws.py --confirm-delete   # actually delete resources
"""

from __future__ import annotations

import argparse
import sys

import boto3
from botocore.exceptions import ClientError

REGION = "ap-south-1"
LAMBDA_NAME = "shpres-backend"
ROLE_NAME = "shpres-lambda-role"
INLINE_POLICY_NAME = "shpres-dynamodb-access"
MANAGED_POLICY_ARN = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
API_NAME = "shpres-api"
BUCKET_PREFIX = "shpres-frontend-"
DYNAMODB_TABLES = [
    "shpres_reports",
    "shpres_shelters",
    "shpres_teams",
    "shpres_nightly_logs",
    "shpres_plans",
]
LOG_GROUP = f"/aws/lambda/{LAMBDA_NAME}"


def _not_found(exc: ClientError) -> bool:
    code = exc.response.get("Error", {}).get("Code", "")
    return code in {
        "ResourceNotFoundException",
        "NotFoundException",
        "NoSuchEntity",
        "NoSuchBucket",
    }


def teardown(*, confirm: bool) -> None:
    mode = "DELETE" if confirm else "DRY RUN"
    print(f"=== Shpres AWS Teardown ({mode}) in {REGION} ===\n")

    # 1. S3 frontend buckets
    s3 = boto3.client("s3", region_name=REGION)
    s3_res = boto3.resource("s3", region_name=REGION)
    buckets = [b["Name"] for b in s3.list_buckets().get("Buckets", []) if b["Name"].startswith(BUCKET_PREFIX)]
    if not buckets:
        print(f"[S3] No buckets matching {BUCKET_PREFIX}*")
    for name in buckets:
        print(f"[S3] Bucket: {name}")
        if confirm:
            try:
                bucket = s3_res.Bucket(name)
                bucket.objects.all().delete()
                bucket.object_versions.all().delete()
                s3.delete_bucket(Bucket=name)
                print(f"     Deleted bucket and contents: {name}")
            except ClientError as exc:
                if not _not_found(exc):
                    raise
                print(f"     Already absent: {name}")

    # 2. API Gateway HTTP API
    apigw = boto3.client("apigatewayv2", region_name=REGION)
    apis = [a for a in apigw.get_apis().get("Items", []) if a.get("Name") == API_NAME]
    if not apis:
        print(f"[API Gateway] No HTTP API named {API_NAME}")
    for api in apis:
        api_id = api["ApiId"]
        print(f"[API Gateway] HTTP API: {API_NAME} (id={api_id})")
        if confirm:
            try:
                apigw.delete_api(ApiId=api_id)
                print(f"     Deleted HTTP API: {api_id}")
            except ClientError as exc:
                if not _not_found(exc):
                    raise
                print(f"     Already absent: {api_id}")

    # 3. Lambda function
    lam = boto3.client("lambda", region_name=REGION)
    try:
        lam.get_function(FunctionName=LAMBDA_NAME)
        print(f"[Lambda] Function: {LAMBDA_NAME}")
        if confirm:
            lam.delete_function(FunctionName=LAMBDA_NAME)
            print(f"     Deleted Lambda: {LAMBDA_NAME}")
    except ClientError as exc:
        if _not_found(exc):
            print(f"[Lambda] Not found: {LAMBDA_NAME}")
        else:
            raise

    # 4. CloudWatch log group for Lambda
    logs = boto3.client("logs", region_name=REGION)
    groups = logs.describe_log_groups(logGroupNamePrefix=LOG_GROUP).get("logGroups", [])
    if any(g.get("logGroupName") == LOG_GROUP for g in groups):
        print(f"[CloudWatch Logs] Log group: {LOG_GROUP}")
        if confirm:
            try:
                logs.delete_log_group(logGroupName=LOG_GROUP)
                print(f"     Deleted log group: {LOG_GROUP}")
            except ClientError as exc:
                if not _not_found(exc):
                    raise
    else:
        print(f"[CloudWatch Logs] Not found: {LOG_GROUP}")

    # 5. IAM role and policies
    iam = boto3.client("iam")
    try:
        iam.get_role(RoleName=ROLE_NAME)
        print(f"[IAM] Role: {ROLE_NAME} (inline={INLINE_POLICY_NAME}, managed=AWSLambdaBasicExecutionRole)")
        if confirm:
            try:
                iam.delete_role_policy(RoleName=ROLE_NAME, PolicyName=INLINE_POLICY_NAME)
                print(f"     Deleted inline policy: {INLINE_POLICY_NAME}")
            except ClientError as exc:
                if not _not_found(exc):
                    raise
            try:
                iam.detach_role_policy(RoleName=ROLE_NAME, PolicyArn=MANAGED_POLICY_ARN)
                print("     Detached AWSLambdaBasicExecutionRole")
            except ClientError as exc:
                if not _not_found(exc):
                    raise
            iam.delete_role(RoleName=ROLE_NAME)
            print(f"     Deleted role: {ROLE_NAME}")
    except ClientError as exc:
        if _not_found(exc):
            print(f"[IAM] Role not found: {ROLE_NAME}")
        else:
            raise

    # 6. DynamoDB tables
    ddb = boto3.client("dynamodb", region_name=REGION)
    existing_tables = set(ddb.list_tables().get("TableNames", []))
    for table in DYNAMODB_TABLES:
        if table in existing_tables:
            print(f"[DynamoDB] Table: {table}")
            if confirm:
                try:
                    ddb.delete_table(TableName=table)
                    print(f"     Deleted table: {table}")
                except ClientError as exc:
                    if not _not_found(exc):
                        raise
        else:
            print(f"[DynamoDB] Not found: {table}")

    if not confirm:
        print("\nDry run complete. Re-run with --confirm-delete to permanently delete these resources.")
    else:
        print("\nTeardown complete.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Delete all Shpres AWS resources in ap-south-1.")
    parser.add_argument(
        "--confirm-delete",
        action="store_true",
        help="Required flag to actually delete resources (otherwise runs in dry-run mode).",
    )
    args = parser.parse_args()
    teardown(confirm=args.confirm_delete)


if __name__ == "__main__":
    main()
