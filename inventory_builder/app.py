import os
import uuid
from datetime import datetime, timezone

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from drift_common.identifiers import add_identifier


INVENTORY_TABLE_NAME = os.environ["INVENTORY_TABLE_NAME"]
STACK_SELECTION_MODE = os.environ.get("STACK_SELECTION_MODE", "Tagged")
MONITORING_TAG_KEY = os.environ.get("MONITORING_TAG_KEY", "DriftMonitoring")
MONITORING_TAG_VALUE = os.environ.get("MONITORING_TAG_VALUE", "Enabled")
SCAN_REGIONS = os.environ.get("SCAN_REGIONS", "")
MONITORING_STACK_ID = os.environ.get("MONITORING_STACK_ID")

dynamodb = boto3.resource("dynamodb")
inventory_table = dynamodb.Table(INVENTORY_TABLE_NAME)


def get_regions():
    configured_regions = [
        region.strip() for region in SCAN_REGIONS.split(",") if region.strip()
    ]
    if configured_regions:
        return configured_regions

    ec2 = boto3.client("ec2")
    response = ec2.describe_regions(AllRegions=False)
    return sorted(region["RegionName"] for region in response["Regions"])


def has_monitoring_tag(stack):
    tags = {tag["Key"]: tag["Value"] for tag in stack.get("Tags", [])}
    return tags.get(MONITORING_TAG_KEY) == MONITORING_TAG_VALUE


def is_selected_root_stack(stack):
    if stack.get("ParentId"):
        return False

    if stack.get("StackId") == MONITORING_STACK_ID:
        return False

    return STACK_SELECTION_MODE == "All" or has_monitoring_tag(stack)


def get_selected_stacks(cf):
    paginator = cf.get_paginator("describe_stacks")

    for page in paginator.paginate():
        for stack in page.get("Stacks", []):
            if is_selected_root_stack(stack):
                yield stack


def add_stack_resources(cf, stack, region, scan_id, writer, visited_stacks):
    stack_id = stack["StackId"]
    if stack_id in visited_stacks:
        return 0

    visited_stacks.add(stack_id)
    resource_count = 0
    paginator = cf.get_paginator("list_stack_resources")

    for page in paginator.paginate(StackName=stack_id):
        for resource in page.get("StackResourceSummaries", []):
            physical_id = resource.get("PhysicalResourceId")
            if not physical_id:
                continue

            identifiers = set()
            add_identifier(physical_id, identifiers)
            resource_key = "|".join(
                [
                    stack_id,
                    resource.get("LogicalResourceId", "Unknown"),
                    physical_id,
                ]
            )

            for identifier in identifiers:
                writer.put_item(
                    Item={
                        "Identifier": identifier,
                        "ResourceKey": resource_key,
                        "PhysicalId": physical_id,
                        "LogicalId": resource.get("LogicalResourceId", "Unknown"),
                        "ResourceType": resource.get("ResourceType", "Unknown"),
                        "StackId": stack_id,
                        "StackName": stack["StackName"],
                        "Region": region,
                        "ScanId": scan_id,
                    }
                )

            resource_count += 1

            if resource.get("ResourceType") == "AWS::CloudFormation::Stack":
                nested_stack = cf.describe_stacks(StackName=physical_id)["Stacks"][0]
                resource_count += add_stack_resources(
                    cf, nested_stack, region, scan_id, writer, visited_stacks
                )

    return resource_count


def delete_stale_inventory(scan_id):
    deleted_count = 0
    scan_kwargs = {
        "ProjectionExpression": "Identifier, ResourceKey, ScanId",
    }

    with inventory_table.batch_writer() as writer:
        while True:
            response = inventory_table.scan(**scan_kwargs)
            for item in response.get("Items", []):
                if item.get("ScanId") != scan_id:
                    writer.delete_item(
                        Key={
                            "Identifier": item["Identifier"],
                            "ResourceKey": item["ResourceKey"],
                        }
                    )
                    deleted_count += 1

            if "LastEvaluatedKey" not in response:
                break

            scan_kwargs["ExclusiveStartKey"] = response["LastEvaluatedKey"]

    return deleted_count


def lambda_handler(event, context):
    scan_id = str(uuid.uuid4())
    started_at = datetime.now(timezone.utc).isoformat()
    regions = get_regions()
    stack_count = 0
    resource_count = 0
    failed_regions = []

    print(f"Starting inventory scan {scan_id} across {regions}")

    with inventory_table.batch_writer(
        overwrite_by_pkeys=["Identifier", "ResourceKey"]
    ) as writer:
        for region in regions:
            cf = boto3.client("cloudformation", region_name=region)

            try:
                stacks = list(get_selected_stacks(cf))
                for stack in stacks:
                    stack_count += 1
                    resource_count += add_stack_resources(
                        cf, stack, region, scan_id, writer, set()
                    )
            except (BotoCoreError, ClientError) as error:
                print(f"Skipped region {region}: {error}")
                failed_regions.append(region)

    deleted_count = 0
    if failed_regions:
        print("Skipped stale inventory cleanup because one or more regions failed")
    else:
        deleted_count = delete_stale_inventory(scan_id)

    result = {
        "scan_id": scan_id,
        "started_at": started_at,
        "regions": regions,
        "stacks": stack_count,
        "resources": resource_count,
        "stale_entries_deleted": deleted_count,
        "failed_regions": failed_regions,
    }
    print(result)
    return result
