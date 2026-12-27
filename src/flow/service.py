import os
import time
from contextlib import closing
from uuid import uuid4

from flow.engine import InvalidFile, process
from flow.store import Store, now
from flow.telemetry import count, logger


class Busy(Exception):
    pass


def handle(store: Store, job: dict, version: str, exhausted: bool, sent: int) -> None:
    if (
        job["status"] in ("COMPLETED", "FAILED")
        or job.get("input_version", version) != version
    ):
        return
    if job["status"] == "PROCESSING" and job["lease_expires_at"] > now():
        raise Busy()
    if exhausted:
        store.change(
            job,
            dict(
                status="FAILED",
                input_version=version,
                completed_at=now(),
                error_code="retries_exhausted",
            ),
        )
        count("Failed")
        return
    owner = uuid4().hex
    start = now()
    active = store.change(
        job,
        dict(
            status="PROCESSING",
            processing_owner=owner,
            lease_expires_at=start + 150,
            attempt_count=job["attempt_count"] + 1,
            input_version=version,
            processing_started_at=job.get("processing_started_at", start),
            queue_wait_ms=job.get(
                "queue_wait_ms", max(0, int(time.time() * 1000) - sent)
            ),
        ),
    )
    prefix = f"results/{job['job_id']}/{owner}/"
    try:
        with closing(store.read(active)) as stream:
            summary, outputs = process(
                stream, job["file_type"], int(os.getenv("MAX_ROWS", "100000"))
            )
        for name, data in outputs.items():
            store.write(prefix + name, data)
    except InvalidFile:
        store.change(
            active,
            dict(status="FAILED", completed_at=now(), error_code="invalid_file"),
            True,
        )
        count("Failed")
    except Exception:
        store.change(active, dict(status="RETRYING"), True)
        raise
    else:
        store.change(
            active,
            dict(
                status="COMPLETED",
                completed_at=now(),
                result_key=prefix,
                summary=summary,
            ),
            True,
        )
        count("Completed")
        count("ProcessedRecords", summary["output_records"])
        count("ProcessingDuration", summary["processing_ms"])
        logger.info("published", job_id=job["job_id"], attempt=active["attempt_count"])
