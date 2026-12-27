import base64
import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from flow.engine import files
from flow.store import Conflict, Store, digest, now
from flow.telemetry import logger


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")
    filename: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,119}\.(csv|jsonl)$")
    file_type: Literal["csv", "jsonl"]
    processing_type: Literal["transaction_validation"]


def public(job: dict) -> dict:
    return {
        k: job[k]
        for k in (
            "job_id",
            "filename",
            "file_type",
            "processing_type",
            "created_at",
            "upload_expires_at",
            "expires_at",
            "processing_started_at",
            "completed_at",
            "attempt_count",
            "status",
            "summary",
            "error_code",
            "queue_wait_ms",
        )
        if k in job
    }


def error(code: int, name: str) -> tuple[int, dict]:
    return code, {"error": {"code": name}}


def route(event: dict) -> tuple[int, dict]:
    claims = (
        event.get("requestContext", {})
        .get("authorizer", {})
        .get("jwt", {})
        .get("claims", {})
    )
    user = claims.get("sub", "")
    if (
        not re.fullmatch("[a-zA-Z0-9-]{1,64}", user)
        or claims.get("token_use") != "access"
    ):
        return error(401, "unauthorized")
    if "flow/jobs" not in claims.get("scope", "").split():
        return error(403, "forbidden")
    store = Store()
    path = event.get("routeKey")
    if path == "POST /api/v1/jobs":
        token = {k.lower(): v for k, v in (event.get("headers") or {}).items()}.get(
            "idempotency-key", ""
        )
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", token):
            raise ValueError()
        body = event.get("body") or ""
        req = Request.model_validate_json(
            base64.b64decode(body, validate=True)
            if event.get("isBase64Encoded")
            else body
        )
        if not req.filename.endswith("." + req.file_type):
            raise ValueError()
        job, new = store.create(
            user, token, digest(req.model_dump_json()), req.model_dump()
        )
        result = public(job)
        if job["status"] == "AWAITING_UPLOAD" and now() < job["upload_expires_at"]:
            result["upload"] = store.upload(job)
        return 201 if new else 200, result
    if path == "GET /api/v1/jobs":
        q = event.get("queryStringParameters") or {}
        cursor = q.get("cursor", "")
        limit = int(q.get("limit", "20"))
        if not 1 <= limit <= 100 or (
            cursor and not re.fullmatch("[a-f0-9]{32}", cursor)
        ):
            raise ValueError()
        items, last = store.page(user, limit, cursor)
        return 200, {
            "jobs": [public(x) for x in items],
            **({"cursor": last} if last else {}),
        }
    jid = (event.get("pathParameters") or {}).get("job_id", "")
    if not re.fullmatch("[a-f0-9]{32}", jid):
        return error(404, "not_found")
    job = store.get(user, "JOB#" + jid)
    if not job:
        return error(404, "not_found")
    if path == "GET /api/v1/jobs/{job_id}/result":
        if job["status"] != "COMPLETED":
            return error(409, "not_ready")
        return 200, {name: store.download(job["result_key"] + name) for name in files}
    if path == "GET /api/v1/jobs/{job_id}":
        return 200, public(job)
    return error(404, "not_found")


def handler(event: dict, context) -> dict:
    try:
        status, data = route(event)
    except Conflict:
        status, data = error(409, "key_conflict")
    except ValueError:
        status, data = error(400, "bad_request")
    except Exception:
        status, data = error(500, "internal")
    logger.info(
        "request",
        request_id=event.get("requestContext", {}).get("requestId"),
        job_id=data.get("job_id"),
        status=status,
    )
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json", "cache-control": "no-store"},
        "body": json.dumps(data, default=int),
    }
