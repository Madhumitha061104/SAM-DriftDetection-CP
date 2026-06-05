import json
import urllib.error
import urllib.request


def send_teams_message(webhook_url, message):
    request = urllib.request.Request(
        webhook_url,
        data=json.dumps(message).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status
    except urllib.error.HTTPError as error:
        print(error.read().decode("utf-8"))
        return error.code


def send_drift_alert(webhook_url, event, resource, matched_identifier):
    detail = event.get("detail", {})
    event_name = detail.get("eventName") or detail.get("messageType", "Unknown")
    service = detail.get("eventSource") or event.get("source", "Unknown")
    user = detail.get("userIdentity", {}).get("arn", "Unknown User")

    message = {
        "type": "message",
        "attachments": [
            {
                "contentType": "application/vnd.microsoft.card.adaptive",
                "content": {
                    "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
                    "type": "AdaptiveCard",
                    "version": "1.4",
                    "body": [
                        {
                            "type": "TextBlock",
                            "text": "AWS Stack Drift Alert",
                            "weight": "Bolder",
                            "size": "Large",
                            "color": "Attention",
                        },
                        {
                            "type": "TextBlock",
                            "text": "A manual change was detected on a resource from a monitored CloudFormation stack.",
                            "wrap": True,
                        },
                        {
                            "type": "FactSet",
                            "facts": [
                                {"title": "Stack", "value": resource["StackName"]},
                                {"title": "Logical ID", "value": resource["LogicalId"]},
                                {"title": "Type", "value": resource["ResourceType"]},
                                {"title": "User", "value": user},
                                {"title": "Service", "value": service},
                                {"title": "Resource", "value": matched_identifier},
                                {"title": "Action", "value": event_name},
                                {"title": "Region", "value": event.get("region", "Unknown")},
                                {"title": "Account", "value": event.get("account", "Unknown")},
                                {"title": "Time", "value": event.get("time", "Unknown")},
                            ],
                        },
                    ],
                },
            }
        ],
    }

    return send_teams_message(webhook_url, message)
