import json
import re
import time
from urllib.parse import unquote_plus

from flow.service import handle
from flow.store import Store, digest
from flow.telemetry import count, logger


def parse(record: dict, bucket: str) -> tuple[str, str, str, str]:
    obj = record["s3"]["object"]
    path = unquote_plus(obj["key"], errors="strict")
    match = re.fullmatch(
        r"inputs/([A-Za-z0-9-]{1,64})/([a-f0-9]{32})\.(csv|jsonl)", path
    )
    version = obj["versionId"]
    if (
        not match
        or record["s3"]["bucket"]["name"] != bucket
        or record["eventSource"] != "aws:s3"
        or not record["eventName"].startswith("ObjectCreated:")
        or not isinstance(version, str)
        or not version
        or version == "null"
    ):
        raise ValueError()
    return match[1], match[2], path, version


def archive(store: Store, mid: str, index: int, jid: str, reason: str) -> None:
    store.write(
        f"diagnostics/{digest(mid)}/{index}.json",
        json.dumps(
            dict(
                job_id=jid,
                reason=reason,
                message_hash=digest(mid),
                index=index,
                observed_at=int(time.time()),
            )
        ).encode(),
    )


def message(store: Store, msg: dict, dead: bool) -> bool:
    mid = msg["messageId"]
    if dead:
        count("DeadLetters")
    try:
        body = json.loads(msg["body"])
        if body.get("Event") == "s3:TestEvent":
            return True
        records = body["Records"]
        if not isinstance(records, list) or not records:
            raise ValueError()
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        if dead:
            archive(store, mid, 0, "", "malformed")
        return dead
    ok = True
    for i, record in enumerate(records):
        try:
            user, jid, path, version = parse(record, store.input)
        except (ValueError, TypeError, KeyError, AttributeError):
            if dead:
                archive(store, mid, i, "", "invalid_event")
            else:
                ok = False
            continue
        try:
            if dead:
                archive(store, mid, i, jid, "exhausted_delivery")
            logger.info("delivery", message_id=mid, job_id=jid, dead=dead)
            job = store.get(user, "JOB#" + jid)
            if job and job["input_key"] == path and job["input_bucket"] == store.input:
                handle(
                    store, job, version, dead, int(msg["attributes"]["SentTimestamp"])
                )
        except Exception as exc:
            logger.warning(
                "retry", message_id=msg["messageId"], exception_type=type(exc).__name__
            )
            ok = False
    return ok


def batch(event: dict, dead: bool) -> dict:
    store = Store()
    failures = []
    for msg in event["Records"]:
        try:
            ok = message(store, msg, dead)
        except Exception as exc:
            logger.warning(
                "retry", message_id=msg["messageId"], exception_type=type(exc).__name__
            )
            ok = False
        if not ok:
            count("Retry")
            failures.append({"itemIdentifier": msg["messageId"]})
    return {"batchItemFailures": failures}


def handler(event, context):
    logger.info(
        "batch",
        invocation=getattr(context, "aws_request_id", None),
        messages=[m["messageId"] for m in event["Records"]],
    )
    return batch(event, False)


def failure(event, context):
    return batch(event, True)
