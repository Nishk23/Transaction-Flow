# Architecture and execution boundaries

## Local implementation

```mermaid
flowchart LR
 CLI -->|synthetic identity| API[Python API handler]
 API --> D[(Moto DynamoDB)]
 CLI -->|versioned upload| I[(Moto S3 input)]
 I -->|constructed event| Q[Moto SQS]
 Q --> W[Worker thread]
 W --> D
 W --> O[(Moto S3 results)]
 Q -->|five failed receives| DLQ[Moto DLQ]
 DLQ --> F[Failure handler]
 F --> D
 O -->|authorized retrieval| CLI
 CLI --> Disk[Local snapshots]
 Disk --> Monitor[CLI monitor]
```

Each submission owns a fresh in-memory sandbox. The harness directly invokes the same Python handlers as the Lambda reference. It supplies simulated Gateway claims for alice, uses a versioned PutObject in place of a signed form submission, constructs an S3 notification and sends it through Moto SQS. A worker thread consumes the message while the CLI waits. The harness uses immediate retries and copies exhausted messages to a simulated DLQ. It reads authorized object paths directly from Moto. No HTTP listener, AWS credential files, hosted service or external authentication is needed.

After completion, only the job snapshot and three output files persist on disk. Failed jobs retain only status metadata. The archive is local to the current working directory. History and monitoring summarize final snapshots. Application authorization and idempotency operate within a sandbox. Unit and integration tests exercise multiple users, messages and jobs inside one sandbox. Different CLI invocations do not share DynamoDB or a running worker.

## AWS reference only

The following service, identity, data flow and recovery diagrams describe a design. Nothing was provisioned or live-validated. CloudWatch resources are static Terraform examples. The state machine and conditional publication logic also run locally. Continuous integration performs checks only.

```mermaid
flowchart TD
    Client[Client / Python CLI]
    Cognito[Amazon Cognito]
    API[API Gateway HTTP API]
    ApiLambda[API Lambda]
    DDB[(DynamoDB: job metadata and status)]
    Input[(Private S3 input bucket)]
    Queue[SQS processing queue]
    Worker[Processing Lambda]
    Result[(Private S3 results bucket)]
    DLQ[SQS dead-letter queue]
    Fail[Failure-handler Lambda]
    CW[CloudWatch logs, metrics and alarms]

    Client <-->|Authentication| Cognito
    Client -->|Bearer access token| API
    API --> ApiLambda
    ApiLambda -->|Job metadata and status| DDB
    ApiLambda -->|Issue constrained presigned POST| Client
    Client -->|Direct secure upload| Input
    Input -->|Object-created event| Queue
    Queue --> Worker
    Worker -->|Read input version| Input
    Worker -->|Conditional job updates| DDB
    Worker -->|Attempt-specific results| Result
    Queue -->|Retries exhausted| DLQ
    DLQ --> Fail
    Fail -->|Conditional failure transition| DDB
    Fail -->|Sanitized failure archive| Result
    ApiLambda -->|Authorize download| Result
    ApiLambda -.-> CW
    Worker -.-> CW
    Fail -.-> CW
    API -.-> CW
    Queue -.-> CW
```

## Data flow
```mermaid
sequenceDiagram
 Client->>API: POST /jobs + idempotency key
 API->>DynamoDB: TransactWrite job and key
 API-->>Client: Fixed-key POST policy
 Client->>S3: Multipart form
 S3->>SQS: Versioned creation
 SQS->>Worker: Batch
 Worker->>DynamoDB: Claim version and lease
 Worker->>S3: Read version and write private attempt
 Worker->>DynamoDB: Compare owner and version, publish
 Client->>API: GET status then result
 API-->>Client: Signed GETs
```
## Identity
```mermaid
sequenceDiagram
 CLI->>Cognito: Browser authorize with S256 and state
 Cognito-->>CLI: Loopback redirect with code
 CLI->>Cognito: Redeem with verifier
 Cognito-->>CLI: Access token
 CLI->>Gateway: Bearer
 Gateway->>API: Verified JWT claims and scope
 API->>DynamoDB: Partition by subject
```
## State machine
```mermaid
stateDiagram-v2
 [*] --> AWAITING_UPLOAD
 AWAITING_UPLOAD --> PROCESSING
 PROCESSING --> PROCESSING: expired takeover
 PROCESSING --> RETRYING: retryable
 RETRYING --> PROCESSING
 PROCESSING --> COMPLETED
 PROCESSING --> FAILED: invalid or exhausted after expiry
 RETRYING --> FAILED: exhausted
 AWAITING_UPLOAD --> FAILED: exhausted before claim
```
## Recovery
```mermaid
sequenceDiagram
 Worker->>S3: Write attempt A
 Note over Worker: Crash before publication
 SQS->>Worker: Redeliver after lease
 Worker->>S3: Write isolated attempt B
 Worker->>DynamoDB: Publish only B if current
 SQS->>DLQ: On repeated failure
 DLQ->>Handler: Batch
 Handler->>S3: Archive diagnostics
 Handler->>DynamoDB: Fail matching inactive job
```
## Continuous integration
```mermaid
flowchart LR
 PushOrPR --> LockedSetup --> Checks --> TestAndDemo --> Security --> ValidateTerraform
```

## Access patterns
On-demand encrypted table. PK USER#sub, SK JOB#uuid or IDEMP#sha256(key).
Strong GetItem for status, replay and worker. Query prefix with exclusive job cursor
for lists in lexical ID order. No scans. Job holds request fields, job_id, owner_id,
input_bucket/key/version, status, created_at, upload_expires_at, attempt_count,
processing_started_at, processing_owner, lease_expires_at, completed_at, result_key
(attempt prefix), summary or error_code, expires_at. Times are Unix seconds.
The paired mapping holds job_id, request fingerprint and same TTL. Check logical
expiry on reads. Expired mappings can be replaced atomically. Upload expiry
ends POST authority only. Retain metadata 30 days by default for late notifications.
