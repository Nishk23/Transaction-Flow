# Design decisions

**Local scope.** Run each job inside Moto for independent, repeatable demonstrations without an account. Persist final snapshots for inspection and monitoring. This sacrifices durable in-flight processing. The AWS services below are reference design choices. CI has read-only repository permissions and no cloud identity.

1. Lambda scales idle compute down. Cold starts and bounded duration constrain input size.
2. Upload directly and poll asynchronously to keep file transfer and processing outside HTTP timeouts. Clients must tolerate delays.
3. Standard SQS absorbs bursts cheaply. [At-least-once delivery](https://docs.aws.amazon.com/lambda/latest/dg/with-sqs.html) requires deduplication. Use partial responses and [six times the function timeout](https://docs.aws.amazon.com/lambda/latest/dg/services-sqs-configure.html) with no batch window.
4. DynamoDB transactions and conditional writes enforce ownership without a database server. Ad hoc relational reports would need a separate system.
5. Pair request fingerprint and job atomically. First successful claim wins even if notifications reorder. UUID attempt prefixes isolate late writers. Only a fenced commit exposes results. Execution can repeat.
6. Terraform separates reviewed plans from infrastructure changes. Protect the sensitive state with [native S3 locking](https://developer.hashicorp.com/terraform/language/backend/s3).
7. Cognito PKCE avoids distributing client secrets. [Gateway scopes](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-jwt-authorizer.html) and subject partitions provide complementary checks.
8. Retry busy leases to retain a recovery trigger. Permanent errors terminate immediately. Archive exhausted deliveries for investigation and resubmit corrected input as a new job. This trades automated replay for explicit operator control.
