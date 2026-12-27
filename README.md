# Transaction Flow

[![CI](https://github.com/Nishk23/Transaction-Flow/actions/workflows/check.yml/badge.svg?branch=main)](https://github.com/Nishk23/Transaction-Flow/actions/workflows/check.yml)
[![Core coverage 96.94%](https://badgen.net/badge/core%20coverage/96.94%25/green)](#testing)
[![Python 3.13](https://badgen.net/badge/python/3.13/blue)](pyproject.toml)
[![License MIT](https://badgen.net/badge/license/MIT/green)](LICENSE)

## Overview

Transaction Flow is an event-driven transaction processing platform built with Python, designed for asynchronous data validation, transformation, deduplication, and currency-specific aggregation. Each successful job produces a normalized CSV, a processing summary, and a row-level error report.

A queue decouples job creation from processing. Workers can retry a job after an interruption without letting a stale attempt overwrite the published result.

> **Execution scope** — Moto simulates Amazon S3, SQS, and DynamoDB in memory. [Terraform](infra/) describes undeployed AWS reference infrastructure.

## Key Features

- **Deterministic deduplication.** The first valid row for each transaction ID wins. An invalid row never disqualifies a later correction.
- **Decimal accounting.** The engine multiplies quantity by unit price and aggregates each currency independently.
- **Bounded validation.** Structural errors fail the file. Invalid rows are excluded and reported by position without copying rejected values.
- **Retry safety.** Versioned inputs, expiring leases, and conditional writes protect published results from duplicate or out-of-order deliveries.
- **Observability.** Structured JSON logs correlate jobs with queue messages. The CLI summarizes saved outcomes, record counts, and processing time.

## Architecture

```mermaid
flowchart LR
    CLI --> API[API handler]
    API --> DB[(Moto DynamoDB)]
    CLI --> Upload[Moto S3 input]
    Upload -->|Simulated notification| Q[Moto SQS]
    Q --> Worker[Python worker]
    Worker -->|Conditional claim and commit| DB
    Worker --> Out[Moto S3 results]
    Q -->|Exhausted| DLQ[Moto DLQ]
    DLQ --> Failure[Failure handler]
    Failure --> DB
    Out --> CLI
    CLI --> Archive[Job snapshots and monitor]
```

1. **Create the job.** The API atomically records the job and a request fingerprint under a user-scoped idempotency key. Identical retries return the existing job. Changed parameters return a conflict.
2. **Claim the input.** The worker binds the job to the first object version it accepts and acquires a 150-second lease. Later notifications for other versions cannot replace that input.
3. **Publish the result.** Each attempt writes to a separate prefix. The final update checks the job revision, input version, lease owner, and lease expiry before exposing the result.
4. **Handle failure.** Structural validation failures terminate immediately. The harness retries transient failures and forwards exhausted messages to the dead-letter handler after five unsuccessful deliveries.

The CLI invokes handlers directly with simulated API Gateway events and waits for a worker thread. Each submission gets a fresh sandbox. Stopping the process discards in-flight state. Completed and failed job snapshots persist under `.local/jobs/`.

[Architecture diagrams and state machine](docs/architecture/design.md) · [Design decisions](docs/adr/decisions.md) · [OpenAPI contract](docs/api/openapi.yaml)

## Technology Stack

| Component | Technologies |
| --- | --- |
| Processing and CLI | Python 3.13, Pydantic, Decimal, Click |
| Storage and messaging | Boto3, Moto, S3, SQS, DynamoDB |
| Telemetry and benchmarks | AWS Lambda Powertools, Locust statistics |
| Testing and quality | Pytest, pytest-cov, Ruff, mypy, OpenAPI validation |
| Infrastructure and CI | Terraform, GitHub Actions, Trivy, pip-audit, detect-secrets |

## Getting Started

On macOS or Linux, install Make and [uv](https://docs.astral.sh/uv/) (tested with 0.14.0). Run these commands from the repository root. The initial sync downloads locked dependencies and can install Python 3.13 if needed.

```bash
make setup
make local
```

The example processes four synthetic transactions. Look for `COMPLETED`, four output rows, and totals of **EUR 0.60** and **USD 0.60**. This example leaves no job history. Use the CLI below to retain results.

## Usage

### Submit and inspect jobs

```bash
source .venv/bin/activate
platform submit --file samples/transactions.csv
platform submit --file samples/transactions.jsonl
platform list
JOB_ID=$(platform list | head -1 | cut -d' ' -f1)
platform status --job-id "$JOB_ID"
platform download --job-id "$JOB_ID"
platform monitor
```

The [CSV](samples/transactions.csv) and [JSON Lines](samples/transactions.jsonl) samples contain the same five records. Each run produces three valid rows, one duplicate, and one invalid date. The corrected `T3` row contributes USD 1.00, bringing the totals to **EUR 0.30** and **USD 26.00**.

`platform download` copies the following files to `downloads/<job_id>/`. The monitor aggregates all saved jobs in the current working directory.

| File | Contents |
| --- | --- |
| `processed_data.csv` | Normalized records with a calculated `transaction_value` |
| `processing_summary.json` | Record counts, currency totals, quality score, engine time, and omitted error count |
| `validation_errors.json` | Up to 100 one-based record positions and sanitized reasons |

### Input contract

Supply a UTF-8 CSV with the sample header or one flat JSON object per line. The default limits are **10 MiB** and **100,000 records**.

| Fields | Accepted values |
| --- | --- |
| `transaction_id`, `customer_id`, `product_id` | 1–64 ASCII characters. Start with a letter or digit, then use letters, digits, dots, underscores, or hyphens. |
| `transaction_date` | Valid calendar date in `YYYY-MM-DD` format |
| `quantity` | Integer from 1 to 9,999,999 |
| `unit_price` | Unsigned decimal with up to 10 integer digits and 2 fractional digits |
| `currency` | `USD`, `EUR`, `GBP`, `INR`, `CAD`, `AUD` |
| `payment_status` | `paid`, `pending`, `refunded`, `failed` |

Currency totals represent gross face value across all payment statuses. The engine does not net refunds or convert currencies. Total records equal output rows plus invalid rows plus duplicates. The quality score is the output fraction in basis points, rounded down.

The parser rejects empty files, malformed syntax, inconsistent CSV widths, duplicate JSON keys, nested values, more than 16 fields, lines over 8,192 bytes, and values over 256 characters. The engine retains the ID set and normalized output in memory within the input limits.

## Performance Benchmarks

The benchmark ran on **macOS arm64 with Python 3.13.18**, using synthetic CSV files and isolated Moto processes. Each of the four dataset sizes ran ten times with one process and ten times with two. All **80 jobs** succeeded. None of the **80 duplicate deliveries** triggered a second processing attempt.

| CSV rows | Bytes | Median engine time | Median time to completion |
| ---: | ---: | ---: | ---: |
| 100 | 3,890 | <1 ms | 43.9 ms |
| 1,000 | 38,990 | 6 ms | 49.0 ms |
| 10,000 | 398,990 | 69 ms | 114.3 ms |
| 100,000 | 4,088,990 | 664 ms | 725.1 ms |

The table shows single-process medians. Engine timing truncates fractional milliseconds. Completion runs from job creation through the first completed status read, excluding dataset generation, sandbox setup, replay verification, and download.

With two processes, the 100,000-row workload averaged **213,969 rows/s** in aggregate, including setup and replay checks. The [full benchmark report](docs/benchmarks/local.md) includes latency percentiles, queue timing, and throughput for both process counts. With ten observations per configuration, p95 and p99 both equal the maximum.

```bash
make benchmark
```

The command writes `build/benchmark.md` and `build/benchmark.log` separately from the published results. To generate another input, run `.venv/bin/python -m scripts.generate 10000 > transactions.csv`.

## Testing

```bash
make check
make test
```

`make check` runs Ruff, mypy, and OpenAPI validation. The test suite covers parser behavior, ownership, idempotency, concurrent claims, partial batch failures, expired leases, and interruption between output creation and publication.

**29 tests passed** with **96.94% statement coverage** of `src/flow`. The coverage badge records this measurement. Pytest enforces an 85% minimum for that package.

The [GitHub Actions validation run for `e0ab6ef`](https://github.com/Nishk23/Transaction-Flow/actions/runs/52109388625) passed, including the Linux archive import check. The [read-only workflow](.github/workflows/check.yml) runs on pushes, pull requests, and manual dispatch.

## Security

Use synthetic datasets in a trusted working directory. The harness disables AWS metadata discovery, isolates credential files, and blocks unmocked Botocore HTTP requests. Synthetic identity claims exercise API ownership checks. Filesystem permissions protect plaintext snapshots and downloads.

```bash
make security
make infrastructure
```

These checks require internet access for vulnerability data and tool downloads. Install Terraform 1.14.5 and Trivy 0.77.0 on `PATH` for the infrastructure checks.

- `make security` audits locked dependencies and scans repository files for secrets.
- `make infrastructure` builds a Linux x86_64 archive, checks Terraform formatting, initializes providers with the backend disabled, validates both roots, and fails on high or critical Trivy findings.

The [security review](docs/security.md) documents 11 low-severity findings and no medium, high, or critical findings. See the [operations guide](docs/runbooks/operations.md) for troubleshooting and cleanup.

## Repository Structure

| Path | Purpose |
| --- | --- |
| [`src/flow/`](src/flow/) | Validation, transformation, storage, API and worker handlers, leases, and telemetry |
| [`clients/`](clients/) | CLI, job history, result retrieval, and monitoring |
| [`scripts/`](scripts/) | Execution harness, dataset generator, benchmark, and package build |
| [`samples/`](samples/) | Equivalent CSV and JSON Lines inputs |
| [`tests/`](tests/) | Unit, contract, and integration tests |
| [`infra/`](infra/) | Terraform roots and reusable AWS module |
| [`docs/`](docs/) | Architecture, API contract, benchmarks, security review, and operations |
| [`.github/workflows/`](.github/workflows/) | Continuous integration |

## License

Transaction Flow is available under the [MIT License](LICENSE).
