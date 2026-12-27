import hashlib
import io
import os
import time
from uuid import uuid4

import boto3
from boto3.dynamodb.types import TypeDeserializer, TypeSerializer
from botocore.config import Config


def now() -> int:
    return int(time.time())


def digest(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def encode(obj: dict) -> dict:
    return {k: TypeSerializer().serialize(v) for k, v in obj.items()}


def decode(obj: dict) -> dict:
    return {k: TypeDeserializer().deserialize(v) for k, v in obj.items()}


def key(user: str, sort: str) -> dict:
    return {"PK": "USER#" + user, "SK": sort}


class Conflict(Exception):
    pass


class Store:
    def __init__(self):
        self.db = boto3.client("dynamodb")
        self.table = os.environ["TABLE"]
        self.input = os.environ["INPUT"]
        self.output = os.environ["OUTPUT"]
        self.maximum = int(os.getenv("MAX_BYTES", "10485760"))
        self.s3 = boto3.client(
            "s3",
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "virtual"},
                region_name=self.db.meta.region_name,
            ),
        )

    def get(self, user: str, sort: str) -> dict:
        item = decode(
            self.db.get_item(
                TableName=self.table, Key=encode(key(user, sort)), ConsistentRead=True
            ).get("Item", {})
        )
        return item if item.get("expires_at", 0) > now() else {}

    def create(
        self, user: str, token: str, fingerprint: str, params: dict
    ) -> tuple[dict, bool]:
        t = now()
        jid = uuid4().hex
        expiry = t + 86400 * int(os.getenv("DAYS", "30"))
        mapping = dict(
            **key(user, "IDEMP#" + digest(token)),
            job_id=jid,
            fingerprint=fingerprint,
            expires_at=expiry,
        )
        job = dict(
            **key(user, "JOB#" + jid),
            **params,
            job_id=jid,
            owner_id=user,
            input_bucket=self.input,
            input_key=f"inputs/{user}/{jid}.{params['file_type']}",
            status="AWAITING_UPLOAD",
            created_at=t,
            upload_expires_at=t + 900,
            expires_at=expiry,
            attempt_count=0,
            revision=0,
        )
        try:
            self.db.transact_write_items(
                TransactItems=[
                    {
                        "Put": dict(
                            TableName=self.table,
                            Item=encode(item),
                            ConditionExpression="attribute_not_exists(PK) OR expires_at <= :t",
                            ExpressionAttributeValues=encode({":t": t}),
                        )
                    }
                    for item in (mapping, job)
                ]
            )
        except self.db.exceptions.TransactionCanceledException:
            prior = self.get(user, mapping["SK"])
            if not prior:
                raise
            if prior["fingerprint"] != fingerprint:
                raise Conflict() from None
            return self.get(user, "JOB#" + prior["job_id"]), False
        return job, True

    def page(self, user: str, limit: int, cursor: str) -> tuple[list[dict], str | None]:
        start = (
            {"ExclusiveStartKey": encode(key(user, "JOB#" + cursor))} if cursor else {}
        )
        res = self.db.query(
            TableName=self.table,
            KeyConditionExpression="PK = :p AND begins_with(SK,:s)",
            FilterExpression="expires_at > :t",
            ExpressionAttributeValues=encode(
                {":p": "USER#" + user, ":s": "JOB#", ":t": now()}
            ),
            Limit=limit,
            ConsistentRead=True,
            **start,
        )
        last = res.get("LastEvaluatedKey")
        return [decode(x) for x in res["Items"]], decode(last)["SK"][
            4:
        ] if last else None

    def upload(self, job: dict) -> dict:
        mime = "text/csv" if job["file_type"] == "csv" else "application/x-ndjson"
        fields = {"Content-Type": mime, "x-amz-server-side-encryption": "AES256"}
        if kms_key := os.getenv("INPUT_KMS_KEY"):
            fields["x-amz-server-side-encryption"] = "aws:kms"
            fields["x-amz-server-side-encryption-aws-kms-key-id"] = kms_key
        return self.s3.generate_presigned_post(
            self.input,
            job["input_key"],
            Fields=fields.copy(),
            Conditions=[{k: v} for k, v in fields.items()]
            + [["content-length-range", 1, self.maximum]],
            ExpiresIn=max(1, int(job["upload_expires_at"]) - now()),
        )

    def download(self, path: str) -> str:
        return self.s3.generate_presigned_url(
            "get_object", Params={"Bucket": self.output, "Key": path}, ExpiresIn=300
        )

    def change(self, job: dict, updates: dict, fence: bool = False) -> dict:
        """Revision protects every transition. Publication also verifies the lease."""
        values = {":r": job["revision"], ":t": now()}
        guard = "revision = :r AND expires_at > :t"
        if fence:
            guard += " AND processing_owner = :o AND input_version = :v AND lease_expires_at > :t AND #s = :s"
            values.update(
                {
                    ":o": job["processing_owner"],
                    ":v": job["input_version"],
                    ":s": "PROCESSING",
                }
            )
        next_job = {**job, **updates, "revision": job["revision"] + 1}
        if next_job["status"] != "PROCESSING":
            for k in ("processing_owner", "lease_expires_at"):
                next_job.pop(k, None)
        self.db.put_item(
            TableName=self.table,
            Item=encode(next_job),
            ConditionExpression=guard,
            ExpressionAttributeValues=encode(values),
            **({"ExpressionAttributeNames": {"#s": "status"}} if fence else {}),
        )
        return next_job

    def read(self, job: dict):
        from flow.engine import InvalidFile

        obj = self.s3.get_object(
            Bucket=self.input, Key=job["input_key"], VersionId=job["input_version"]
        )
        if not 0 < obj["ContentLength"] <= self.maximum:
            obj["Body"].close()
            raise InvalidFile()
        return io.BufferedReader(obj["Body"], buffer_size=65536)

    def write(self, path: str, data: bytes) -> None:
        self.s3.put_object(
            Bucket=self.output,
            Key=path,
            Body=data,
            ContentType="text/csv" if path.endswith(".csv") else "application/json",
        )
