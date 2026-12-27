# Local troubleshooting

Run commands from the repository root. Start with `make setup`, then `make local`. For persistent history submit a sample with the CLI. The standalone demo and tests use disposable sandboxes.

- **Missing history** Check the current directory and .local/jobs. The monitor counts only completed and failed snapshots saved by submit. It does not poll a cloud service.
- **Invalid file** Inspect the header, UTF-8 encoding and line bounds. Check validation_errors.json for row positions. Fix synthetic data and resubmit as a new job.
- **Worker interruption** A stopped process loses its in-memory queue and table. Start a new submission. To see lease recovery inside one sandbox run `.venv/bin/pytest -q tests/integration/test_processing.py -k crash`.
- **Retries and DLQ** Inspect the structured events by job_id and message_id. Use `.venv/bin/pytest -s tests/integration/test_processing.py -k 'transient or batch'`. Local retries skip visibility delays. Diagnostics disappear with the sandbox.
- **Local cleanup** Inspect .local/jobs, downloads and build before removing your own generated output. No remote resources exist.
- **Tooling** Initial sync, audits and provider downloads may need internet. The application and tests run after setup without a cloud connection. Terraform checks use backend-disabled initialization only.
