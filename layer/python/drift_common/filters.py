IGNORED_EVENT_NAMES = {
    "CreateLogStream",
}


def is_cloudformation_managed_change(detail):
    user_agent = str(detail.get("userAgent", "")).lower()
    invoked_by = str(detail.get("userIdentity", {}).get("invokedBy", "")).lower()

    return (
        "cloudformation.amazonaws.com" in user_agent
        or invoked_by == "cloudformation.amazonaws.com"
    )


def is_aws_service_role_change(detail):
    user_identity = detail.get("userIdentity", {})
    arn = str(user_identity.get("arn", "")).lower()
    principal_id = str(user_identity.get("principalId", "")).lower()
    invoked_by = str(user_identity.get("invokedBy", "")).lower()

    return (
        user_identity.get("type") == "AWSService"
        or "awsservicerolefor" in arn
        or "awsservicerolefor" in principal_id
        or "aws-service-role/" in arn
        or invoked_by.endswith(".amazonaws.com")
    )


def should_ignore_event(detail):
    event_name = detail.get("eventName")

    if event_name in IGNORED_EVENT_NAMES:
        return f"{event_name} is a service-created subresource event"

    if is_cloudformation_managed_change(detail):
        return "CloudFormation-managed change"

    if is_aws_service_role_change(detail):
        return "AWS service role change"

    return None
