# Local portfolio implementation record

Version 0.2.0 supersedes the earlier deployment roadmap. [Acceptance criteria](docs/acceptance.md) govern completion.

|Phase|Implementation and evidence|
|---|---|
|1. Scope|README, architecture, ADRs and OpenAPI separate the local application from the AWS reference.|
|2. Engine|src/flow/engine.py and samples cover CSV and JSON Lines, bounded parsing, exact decimal totals and first-valid deduplication.|
|3. API|api.py and store.py implement user-scoped jobs, signed policies, pagination and atomic replay protection. Contract tests use synthetic claims.|
|4. Asynchronous worker|service.py and worker.py implement leases, version checks, isolated attempt outputs, partial failures and diagnostics. Failure injection exercises stale commits.|
|5. Infrastructure|Terraform roots and provider locks retained for static checks. Removed release identities. Replaced the blanket S3 exception with customer-managed key references. Both roots validated with make infrastructure.|
|6. CI|Removed the deployment workflow, remote smoke and cloud load scripts. actionlint checked the single read-only CI workflow. Hosted execution is outside scope.|
|7. Observability|Structured events reach stdout. The CLI monitor aggregates saved snapshots. CloudWatch configuration is reference-only.|
|8. Local verification|A Git checkout initially exposed missing sample files. Root-only ignore rules fixed that. A new checkout passed make setup, check, test, local and both CLI samples without credentials. 29 tests, 96.94% core statement coverage.|
|9. Local performance|make benchmark completed 80 jobs and 80 replays using Moto SQS. The published table replaces the earlier direct-event benchmark.|
|10. Publication|Security review, reproducible instructions, interview walkthrough and readiness report updated. No remote actions performed.|

No cloud milestones remain. The owner-created repository includes an [MIT license](LICENSE). See [limitations and evidence](docs/readiness.md).
