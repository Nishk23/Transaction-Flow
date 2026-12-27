# Transaction Flow

**A local Python portfolio project for asynchronous transaction processing.**

Transaction Flow validates synthetic CSV and JSON Lines files, removes duplicate transactions and calculates totals separately for each currency. A queue separates submission from processing. The worker can retry after interruptions without publishing stale results.

**29 passing tests · 96.94% core statement coverage · 80 local benchmark jobs · 80 verified duplicate replays**

Everything runs on your computer. Moto simulates S3, SQS and DynamoDB in memory. AWS credentials, a cloud account, Docker and paid services are unnecessary. The [AWS architecture](docs/architecture/design.md) and [Terraform](infra/) are static reference material. No infrastructure was deployed or tested against live AWS.

## Run the demo

From the repository root on macOS or Linux, install Make and uv (tested with 0.14.0). The project uses Python 3.13. uv can install it during setup. Initial package downloads need internet. After setup the demo, CLI, tests and benchmark can run offline.

```bash
make setup
make local
```

Look for COMPLETED, four normalized rows and EUR and USD totals of 0.60 each. This demo is disposable. To save and inspect local jobs, run the CLI.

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

Both [CSV](samples/transactions.csv) and [JSON Lines](samples/transactions.jsonl) contain the same five synthetic rows. Expect three output records, one duplicate, one impossible date and totals of **EUR 0.30** and **USD 26.00** per job. The valid correction for T3 survives because its earlier invalid row never claimed the ID.

|File in downloads/JOB_ID|Contents|
|---|---|
|processed_data.csv|Normalized transactions and calculated transaction_value|
|processing_summary.json|Counts, amounts by currency, quality score and engine time|
|validation_errors.json|One-based record positions and sanitized reasons|

Submit waits for a separate worker thread. Each command reads final snapshots under .local/jobs in the current directory. The monitor sums saved job outcomes, record counts and engine milliseconds. Structured JSON logs and embedded metric events go to the terminal. No telemetry service is required. There is no network server or interactive login.

## How it works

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

- **Job creation** uses a transaction to associate each subject and idempotency key with a request fingerprint. A changed request using the same key returns a conflict.
- **Version binding** keeps the first input version claimed by the worker, even if subsequent notifications arrive out of order.
- **Recovery** uses a time-limited lease. Each attempt writes to its own prefix. A conditional commit verifies the revision, owner, lease and input version. Processing may repeat, while only one attempt becomes visible.
- **Local limits** Each submission creates a separate sandbox. The harness supplies a synthetic identity, constructs S3 notifications, simulates immediate retry and retrieves authorized results. Interrupting the process discards in-flight state. Replays, concurrent claims and owner isolation are tested within a shared sandbox. Local files rely on OS permissions.

See [architecture and state machine](docs/architecture/design.md), [design decisions](docs/adr/decisions.md), [OpenAPI reference](docs/api/openapi.yaml) and [local troubleshooting](docs/runbooks/operations.md). The API handlers receive simulated Gateway events. The OpenAPI paths describe the reference interface.

## Data contract

Use UTF-8 CSV with the header in the sample or one flat JSON object per line. Defaults are 10 MiB and 100,000 rows. IDs begin with an ASCII letter or digit and permit letters, digits, dot, underscore and hyphen. Dates use YYYY-MM-DD. Quantities range from 1 to 9,999,999. Unsigned prices allow ten integer digits and two fractional digits. Supported currencies are USD, EUR, GBP, INR, CAD and AUD. Gross face value includes paid, pending, refunded and failed transactions. Decimal arithmetic preserves cents. No currency conversion is performed.

Empty files, malformed syntax, mismatched CSV widths, duplicate JSON keys, nested values, over 16 fields, lines above 8,192 bytes or values above 256 characters fail the file. Invalid rows are excluded. The first valid occurrence of an ID wins. Total records equal output plus invalid plus duplicate records. The quality score is the output fraction in basis points, rounded down. Error details stop after 100 entries. In-memory output and the ID set are bounded by the input limits.

## Verify the project

```bash
make check
make test
make benchmark
```

Ruff, mypy and OpenAPI validation run under make check. Pytest enforces at least 85% statement coverage for src/flow. The benchmark writes build/benchmark.md and build/benchmark.log without changing the published report. Generate more data with `.venv/bin/python -m scripts.generate 10000 > transactions.csv`.

### Measured locally

Ten jobs per size and process count on macOS arm64 with Python 3.13.18. Each job was replayed once. All 80 jobs succeeded and all 80 duplicate deliveries left the attempt count at one. Median times below use one process.

|CSV rows|Bytes|Engine ms|Creation through completed status ms|
|---:|---:|---:|---:|
|100|3,890|0|43.9|
|1,000|38,990|6|49.0|
|10,000|398,990|69|114.3|
|100,000|4,088,990|664|725.1|

Engine time is truncated to milliseconds. Zero indicates less than one millisecond. [Full local measurements](docs/benchmarks/local.md) include percentiles, rates and two-process results. The benchmark uses Locust statistics and separate Moto processes. Timing excludes file generation, sandbox setup, replay verification and download from the completion interval. Throughput includes setup and replay. The queue interval measures simulated enqueue to claim. These numbers characterize one machine and synthetic fixtures.

## CI and infrastructure checks

The [CI workflow](.github/workflows/check.yml) runs on pushes, pull requests and manual dispatch with read-only repository access. It checks the code, tests, demo, package integrity, secrets, dependencies and Terraform. There is no deployment job, cloud login or publishing step. The workflow was linted locally. See [CI runs](https://github.com/Nishk23/Transaction-Flow/actions/workflows/check.yml) for hosted results.

```bash
make security
make infrastructure
```

Scans and tool downloads require internet. Infrastructure checks additionally require Terraform 1.14.5 and Trivy 0.77.0 on PATH. The target builds a Linux x86_64 reference archive, checks formatting, initializes providers with the backend disabled, validates both roots and rejects high or critical Trivy findings. Linux runners additionally test archive imports. No plan, apply or provisioning occurs. CloudWatch dashboards, alarms and log groups are reference configurations only.

[Security review and 11 low findings](docs/security.md) · [Acceptance criteria](docs/acceptance.md) · [Progress](PROGRESS.md) · [Readiness report](docs/readiness.md)

## Repository guide

|Directory|Purpose|
|---|---|
|src/flow|Pydantic schema, transformation engine, Boto3 store, API, worker, lease logic and Powertools|
|clients|Local CLI, snapshot history and monitor|
|scripts|Moto harness, synthetic generator, benchmark and reference build|
|samples, tests|Example inputs, unit, contract and integration tests|
|infra|Terraform reference roots and reusable AWS module|
|docs|Design, decisions, operations and evidence|

Potential local extensions include a persistent queue simulator, additional validation rules and richer field-level error reporting. See the [MIT license](LICENSE).
