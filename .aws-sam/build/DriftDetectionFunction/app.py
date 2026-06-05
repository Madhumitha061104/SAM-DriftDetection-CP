import hashlib
import json
import os
from datetime import datetime, timedelta, timezone

import boto3
from botocore.exceptions import ClientError
from boto3.dynamodb.conditions import Key

from drift_common.filters import should_ignore_event
from drift_common.identifiers import get_changed_resource_identifiers
from drift_common.teams import send_drift_alert


TEAMS_WEBHOOK_URL = os.environ["TEAMS_WEBHOOK_URL"]
INVENTORY_TABLE_NAME = os.environ["INVENTORY_TABLE_NAME"]
DEDUPE_TABLE_NAME = os.environ["DEDUPE_TABLE_NAME"]

dynamodb = boto3.resource("dynamodb")
inventory_table = dynamodb.Table(INVENTORY_TABLE_NAME)
dedupe_table = dynamodb.Table(DEDUPE_TABLE_NAME)


def get_event_dedupe_key(event):
    detail = event.get("detail", {})
    event_id = detail.get("eventID") or detail.get("eventId") or event.get("id")
    if event_id:
        return str(event_id)

    raw_key = json.dumps(
        {
            "source": event.get("source"),
            "time": event.get("time"),
            "eventSource": detail.get("eventSource"),
            "eventName": detail.get("eventName"),
            "requestParameters": detail.get("requestParameters"),
        },
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def mark_event_seen(event):
    event_key = get_event_dedupe_key(event)
    expires_at = int((datetime.now(timezone.utc) + timedelta(days=7)).timestamp())

    try:
        dedupe_table.put_item(
            Item={"EventKey": event_key, "ExpiresAt": expires_at},
            ConditionExpression="attribute_not_exists(EventKey)",
        )
        return True
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            print(f"Ignored duplicate event {event_key}")
            return False
        raise


def find_resource(changed_identifiers):
    for identifier in sorted(changed_identifiers, key=len, reverse=True):
        response = inventory_table.query(
            KeyConditionExpression=Key("Identifier").eq(identifier),
            Limit=1,
        )
        items = response.get("Items", [])
        if items:
            return identifier, items[0]

    return None, None


def lambda_handler(event, context):
    print(json.dumps(event))
    detail = event.get("detail", {})

    ignore_reason = should_ignore_event(detail)
    if ignore_reason:
        print(f"Ignored {ignore_reason}")
        return {"statusCode": 200, "body": f"{ignore_reason} ignored"}

    changed_identifiers = get_changed_resource_identifiers(event)
    matched_identifier, resource = find_resource(changed_identifiers)

    if not resource:
        print(f"Ignored identifiers not present in inventory: {sorted(changed_identifiers)}")
        return {"statusCode": 200, "body": "Resource not present in inventory"}

    if not mark_event_seen(event):
        return {"statusCode": 200, "body": "Duplicate event ignored"}

    status = send_drift_alert(
        TEAMS_WEBHOOK_URL,
        event,
        resource,
        matched_identifier,
    )
    return {"statusCode": status, "body": "Alert sent"}
