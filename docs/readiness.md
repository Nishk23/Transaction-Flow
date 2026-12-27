# Transaction Flow readiness report

**Ready for owner-managed GitHub publication as a local portfolio project.** No AWS account or external hosting is needed. The reference infrastructure has not been deployed or live-validated.

## 1. Implemented functionality
The Python CLI submits synthetic CSV and JSON Lines files through the same handlers used by the reference architecture. Moto supplies versioned S3, SQS and DynamoDB. Conditional writes, leases and attempt-specific artifacts protect results during duplicate delivery and worker interruption. Local snapshots support listing, status, download and monitoring. The parser normalizes valid transactions, rejects malformed input, reports invalid and duplicate records and computes per-currency totals.

## 2. Running locally
Use Python 3.13, uv 0.14.0 and Make. From a clean checkout run the following.

```bash
make setup
make local
.venv/bin/platform submit --file samples/transactions.csv
.venv/bin/platform monitor
```

The [README](../README.md) includes retrieval and JSON Lines examples. Verification used a fresh Git index checkout into an empty directory on macOS arm64, a new virtual environment, a cached locked dependency set and disabled AWS profile and metadata access. The CLI processed both samples and exported results. Initial setup on a new machine needs access to package downloads.

## 3. Verification
All 29 tests passed. Pytest measured 96.94% statement coverage of src/flow against an 85% threshold. This excludes the CLI, scripts and Terraform from the percentage. Ruff lint and formatting, mypy for src and clients, OpenAPI validation and actionlint passed. The Linux x86_64 reference archive passed integrity, size and native-library checks. Running its isolated Linux imports remains a CI-only check on this Mac.

## 4. Local performance
The [full report](benchmarks/local.md) records synthetic datasets of 100, 1,000, 10,000 and 100,000 rows. The rerun verified 80 successes, zero failed jobs and 80 duplicate replays. The 100,000-row file occupied 4,088,990 bytes. One process recorded 664 ms median engine time and 725.1 ms median creation-to-status time. Two processes processed 213,969 rows per second in aggregate for that size, including setup and replay checks. Per-cell sample size is ten. These local measurements cannot predict production performance.

## 5. Security and limitations
The locked dependency audit reported no known vulnerabilities. The publication secret scan found no secrets. Terraform formatting and validation passed for both roots with backend initialization disabled. Trivy reported zero high or critical findings after resolving the original three high findings. [Eleven low findings](security.md) are documented as reference-only exceptions. Local identity is simulated. Snapshots are plaintext and in-flight work is ephemeral. CloudWatch, IAM, Cognito, notification delivery and cloud scaling have no live evidence.

## 6. Repository
The publication set contains source, dependency and provider locks, documentation, samples, tests and a read-only CI workflow. Generated files, virtual environments, credentials, Terraform state and local history are excluded. There is no deployment workflow. The repository includes the [MIT license](../LICENSE). See [GitHub Actions](https://github.com/Nishk23/Transaction-Flow/actions) for hosted results.

## 7. Resume description
Built a local event-driven transaction processing platform in Python using Moto to simulate S3, SQS and DynamoDB. Implemented version-bound processing, lease-based retries and duplicate-safe result publication. Achieved 96.94% core statement coverage across 29 tests and verified 80 synthetic jobs plus 80 duplicate replays. Authored and statically validated a Terraform reference architecture for AWS.
