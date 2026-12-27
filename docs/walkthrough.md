# Five-minute interview walkthrough

1. Submit samples/transactions.csv. Explain why the invalid T3 does not block its corrected version. Verify EUR 0.30 and USD 26.00 independently.
2. Run platform monitor and inspect the three exported artifacts. Show the difference between durable local snapshots and the temporary Moto queue.
3. Open store.py. Explain how the request fingerprint prevents reusing an idempotency key for a changed request.
4. Run `.venv/bin/pytest -q tests/integration/test_processing.py -k crash`. Show the uncommitted attempt, expired lease, successful retry and stale write rejection.
5. Compare the one- and two-process benchmark tables. Explain why a local simulation cannot predict AWS latency. Show the Terraform dashboard as a reference design only.
