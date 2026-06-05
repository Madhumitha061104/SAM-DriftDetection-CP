import re


DIRECT_RESOURCE_KEYS = {
    "apiId",
    "bucketName",
    "distributionId",
    "functionName",
    "groupId",
    "groupName",
    "instanceId",
    "loadBalancerArn",
    "loadBalancerName",
    "logGroupName",
    "physicalResourceId",
    "policyArn",
    "queueUrl",
    "resourceArn",
    "resourceId",
    "resourceName",
    "restApiId",
    "roleName",
    "stageName",
    "tableName",
    "targetGroupArn",
    "userName",
    "volumeId",
}

PARTIQL_TABLE_PATTERN = re.compile(
    r"\b(?:DELETE\s+FROM|INSERT\s+INTO|SELECT\s+.+?\s+FROM|UPDATE)\s+"
    r"(?P<table>\"[^\"]+\"|'[^']+'|`[^`]+`|[A-Za-z0-9_.:-]+)",
    re.IGNORECASE,
)


def add_identifier(value, identifiers):
    if not value:
        return

    value = str(value)
    identifiers.add(value)

    if value.startswith("arn:"):
        arn_resource = value.split(":", 5)[-1]
        identifiers.add(arn_resource)
        identifiers.add(arn_resource.rsplit("/", 1)[-1])
        identifiers.add(arn_resource.rsplit(":", 1)[-1])


def collect_identifiers(value, identifiers):
    if isinstance(value, dict):
        for nested_value in value.values():
            collect_identifiers(nested_value, identifiers)
        return

    if isinstance(value, list):
        for nested_value in value:
            collect_identifiers(nested_value, identifiers)
        return

    add_identifier(value, identifiers)


def collect_direct_identifiers(value, identifiers):
    if isinstance(value, dict):
        for key, nested_value in value.items():
            if key in DIRECT_RESOURCE_KEYS:
                collect_identifiers(nested_value, identifiers)
            else:
                collect_direct_identifiers(nested_value, identifiers)
        return

    if isinstance(value, list):
        for nested_value in value:
            collect_direct_identifiers(nested_value, identifiers)


def collect_partiql_table_identifier(request_parameters, identifiers):
    if not isinstance(request_parameters, dict):
        return

    statement = request_parameters.get("statement")
    if not isinstance(statement, str):
        return

    match = PARTIQL_TABLE_PATTERN.search(statement)
    if not match:
        return

    table_name = match.group("table").strip("\"'`")
    add_identifier(table_name, identifiers)


def get_changed_resource_identifiers(event):
    identifiers = set()
    detail = event.get("detail", {})
    request_parameters = detail.get("requestParameters", {})

    collect_identifiers(event.get("resources", []), identifiers)

    for resource in detail.get("resources", []):
        collect_identifiers(resource, identifiers)

    collect_direct_identifiers(request_parameters, identifiers)
    collect_partiql_table_identifier(request_parameters, identifiers)
    return identifiers
