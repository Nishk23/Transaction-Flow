# Security review

## Local trust boundary

Use synthetic files only, in a trusted working directory. The harness removes inherited AWS settings inside the sandbox, disables metadata discovery, points profile files at the null device and blocks unmocked Botocore HTTP sends. Moto supplies temporary mock credentials. There is no login, internet listener or user isolation on the filesystem. Synthetic claims test ownership decisions inside the API. They cannot prove Cognito, IAM, signature enforcement or real queue policies.

The CLI caps input before processing. The parser bounds rows, line length, field length and error output. Exported identifiers begin with an ASCII alphanumeric and permit only letters, digits, dot, underscore and hyphen. Canonical dates, fixed enums and unsigned numbers keep untrusted spreadsheet formulas out of CSV cells. No input values appear in validation errors. The local archive includes filenames and normalized values. It is plaintext and persists until you remove it. Protect local permissions and avoid shared directories or untrusted symlinks.

## Reference infrastructure review

Trivy 0.77.0 scanned both Terraform roots and the reusable module using embedded checks with no ignore list. The original scan reported 3 high and 11 low findings. All three AWS-0132 findings concerned S3 default encryption. Replaced the blanket exclusion and SSE-S3 reference defaults with separate rotation-enabled customer-managed KMS keys for state, input and results. The reference upload policy specifies the input key, output writes inherit the bucket default and Lambda key permissions are scoped by function and S3 service. This is static validation only.

**Remaining findings** — 0 critical, 0 high, 0 medium and 11 low. The following development exceptions remain visible to the scanner. None affects live resources.

|Trivy ID|Count|Exception and consequence|
|---|---:|---|
|AWS-0017|4|CloudWatch groups use service encryption. No independent customer-key revocation for logs.|
|AWS-0025|1|DynamoDB uses managed encryption. The reference table lacks a dedicated customer-controlled key.|
|AWS-0066|3|Lambda X-Ray tracing is disabled. Local JSON events and job IDs provide correlation without distributed trace spans.|
|AWS-0089|3|S3 server access logging is absent. The design lacks an independent bucket request audit trail.|

These are accepted only for an unprovisioned teaching reference. Reassess any change to the project boundary. CI fails on high or critical findings. Inspect all severities with `trivy config --skip-check-update infra`. Embedded checks are version-specific. Dependency and secret scanners cannot guarantee absence of vulnerabilities or private data. The secret hook skips generated dependency lock files because of package hashes. Review the publication file list and both lock formats separately.
