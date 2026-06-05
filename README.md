# SAM Drift Alert

This SAM project alerts Microsoft Teams when someone manually changes a resource
owned by a monitored CloudFormation stack.

The central stack creates:

- A scheduled inventory builder Lambda.
- A drift detection Lambda.
- A shared Lambda layer.
- A resource inventory DynamoDB table.
- A seven-day alert deduplication table.
- A custom EventBridge bus for events forwarded from other regions.
- A local EventBridge rule for the region where the central stack is deployed.

## Monitoring Modes

Use `StackSelectionMode=Tagged` to monitor selected root stacks. Add this tag to
each stack that should be monitored:

```yaml
Tags:
  - Key: DriftMonitoring
    Value: Enabled
```

Use `StackSelectionMode=All` to inventory every root CloudFormation stack in the
account except the central monitoring stack itself.

Nested stack resources are included recursively.

## Prerequisite

CloudTrail logging must be enabled in the account so EventBridge receives
`AWS API Call via CloudTrail` events. Use a multi-region trail with global
service events enabled. The project does not create a trail because an account
often already has an organization or security trail.

CloudTrail management events are enough for changes such as Lambda updates,
security group edits, and other control-plane API calls. To alert on DynamoDB
item edits such as `PutItem`, `UpdateItem`, `DeleteItem`, or PartiQL
`ExecuteStatement`, enable CloudTrail data event logging for the monitored
DynamoDB table. DynamoDB row contents are not CloudFormation resources, so this
project alerts on the table write API call rather than comparing old and new
item values.

Forwarding rules exclude EventBridge `PutEvents` calls to prevent a loop if the
trail is configured to log EventBridge data events.

## Deploy The Central Stack

Deploy the central stack in the region where the alerting Lambdas and DynamoDB
tables should live:

```bash
sam build
sam deploy --guided \
  --stack-name sam-drift-alert \
  --capabilities CAPABILITY_IAM
```

During guided deployment, provide `TeamsWebhookURL`. Keep
`StackSelectionMode=Tagged` for selected stacks or choose `All`.

Leave `ScanRegions` empty to scan all enabled regions in the account. Set a
comma-separated list such as `ap-south-1,us-east-1` to limit inventory scans.

Invoke the inventory builder once after the first deployment instead of waiting
for its hourly schedule:

```bash
aws lambda invoke \
  --function-name <InventoryBuilderFunctionName-output> \
  --payload '{}' \
  inventory-result.json
```

## Forward Additional Regions

The central template handles write events from its own deployment region.
Deploy `regional-forwarder.yaml` once in every additional region that should be
monitored. Do not deploy it in the central region because that would duplicate
events.

Get `CentralEventBusArn` from the central stack outputs, then run:

```bash
sam deploy \
  --template-file regional-forwarder.yaml \
  --stack-name sam-drift-alert-forwarder \
  --region us-east-1 \
  --capabilities CAPABILITY_IAM \
  --parameter-overrides CentralEventBusArn=<CentralEventBusArn-output>
```

Repeat for each additional region. Include `us-east-1` when the central stack
is elsewhere so global IAM, CloudFront, Route 53, and WAF API events are
forwarded.

## Project Structure

```text
template.yaml
regional-forwarder.yaml
inventory_builder/app.py
drift_detection/app.py
layer/python/drift_common/
```
