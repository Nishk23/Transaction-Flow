# Definition of done

This is an independent, local-only portfolio project. The following checks define completion.

- [x] A fresh checkout with no AWS profile can install locked dependencies, run the demo and process both sample formats.
- [x] Submit, list, status, download and monitoring work locally. The two samples each yield three valid transactions, one invalid and one duplicate.
- [x] Moto exercises versioned storage, a queue, conditional persistence and authorized retrieval. Tests cover ownership, idempotency, interruption after output creation, stale leases, partial batches and dead letters.
- [x] Structured logs, metric events and a local summary are available without CloudWatch.
- [x] Unit, contract and integration tests pass above the 85% core coverage threshold. Formatting, lint, type and API contract checks pass.
- [x] A repeatable local benchmark covers 100 through 100,000 rows using one and two processes with duplicate delivery checks.
- [x] Terraform formatting, backend-disabled validation and infrastructure scanning pass the high/critical gate. Every reported exception is documented.
- [x] Dependency and secret scans pass. The publication snapshot excludes environment files, state, local histories, downloads, caches and generated packages.
- [x] The sole Actions workflow is CI-only. Architecture diagrams, samples, instructions and local evidence are included.

Live AWS services, Cognito authentication, CloudWatch telemetry, external hosting, cloud load testing, deployment, remote repository creation and a hosted CI run are outside acceptance. No credentials or hosting account are expected.
