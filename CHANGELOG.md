# 0.2.0 — Local portfolio edition

- Replaced hosted client requirements with a local CLI, Moto SQS worker, result snapshots and terminal monitoring.
- Added matching CSV and JSON Lines fixtures, isolation checks and a local-only benchmark.
- Removed deployment workflows, release identities, cloud smoke and remote load testing.
- Retained the AWS design as static Terraform examples and resolved the S3 encryption findings without suppressions.

# 0.1.0 — Initial implementation

Introduced the transaction engine, conditional publication, API and worker handlers, Moto tests and AWS architecture.
