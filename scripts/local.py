import json
import os
from contextlib import contextmanager
from unittest.mock import patch

from moto import mock_aws

from flow.api import handler
from flow.store import Store


@contextmanager
def sandbox():
    # Never consult real profiles or let an unmocked SDK request leave this process.
    clean = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("AWS_", "MOTO_", "POWERTOOLS_")) and k != "INPUT_KMS_KEY"
    }
    with (
        patch.dict(os.environ, clean, clear=True),
        patch(
            "botocore.httpsession.URLLib3Session.send",
            side_effect=RuntimeError("External SDK request blocked"),
        ),
        patch.dict(
            os.environ,
            dict(
                AWS_CONFIG_FILE=os.devnull,
                AWS_SHARED_CREDENTIALS_FILE=os.devnull,
                AWS_EC2_METADATA_DISABLED="true",
                AWS_DEFAULT_REGION="eu-central-1",
                TABLE="jobs",
                INPUT="flow-local-input",
                OUTPUT="flow-local-results",
            ),
        ),
        mock_aws(),
    ):
        s = Store()
        for b in [s.input, s.output]:
            s.s3.create_bucket(
                Bucket=b,
                CreateBucketConfiguration={"LocationConstraint": "eu-central-1"},
            )
        s.s3.put_bucket_versioning(
            Bucket=s.input, VersioningConfiguration={"Status": "Enabled"}
        )
        s.db.create_table(
            TableName=s.table,
            AttributeDefinitions=[
                dict(AttributeName=k, AttributeType="S") for k in ("PK", "SK")
            ],
            KeySchema=[
                dict(AttributeName="PK", KeyType="HASH"),
                dict(AttributeName="SK", KeyType="RANGE"),
            ],
            BillingMode="PAY_PER_REQUEST",
        )
        yield s


def api(
    jid="",
    result=False,
    user="alice",
    token="",
    name="test.csv",
    query=None,
    scope="flow/jobs",
):
    route = (
        ("POST" if token else "GET")
        + " /api/v1/jobs"
        + ("/{job_id}" if jid else "")
        + ("/result" if result else "")
    )
    event = dict(
        version="2.0",
        routeKey=route,
        pathParameters=dict(job_id=jid),
        queryStringParameters=query,
        requestContext=dict(
            authorizer=dict(
                jwt=dict(claims=dict(sub=user, scope=scope, token_use="access"))
            )
        ),
        headers={"idempotency-key": token},
        body=json.dumps(
            dict(
                filename=name,
                file_type=name.split(".")[-1],
                processing_type="transaction_validation",
            )
        ),
    )
    res = handler(event, None)
    return res["statusCode"], json.loads(res["body"])


def upload(s, j, data):
    import time
    from urllib.parse import quote_plus
    from uuid import uuid4

    key = j["upload"]["fields"]["key"]
    v = s.s3.put_object(Bucket=s.input, Key=key, Body=data)["VersionId"]
    record = dict(
        eventSource="aws:s3",
        eventName="ObjectCreated:Post",
        s3=dict(
            bucket=dict(name=s.input), object=dict(key=quote_plus(key), versionId=v)
        ),
    )
    return dict(
        messageId=uuid4().hex,
        eventSource="aws:sqs",
        attributes={"SentTimestamp": str(int(time.time() * 1000))},
        body=json.dumps(dict(Records=[record])),
    )


def deliver(sqs, queue, dead=False):
    from flow.worker import batch

    response = sqs.receive_message(
        QueueUrl=queue,
        VisibilityTimeout=0,
        MessageSystemAttributeNames=["SentTimestamp"],
    )
    if not response.get("Messages"):
        raise RuntimeError("Local queue empty")
    delivery = response["Messages"][0]
    event = dict(
        messageId=delivery["MessageId"],
        attributes=delivery["Attributes"],
        body=delivery["Body"],
        eventSource="aws:sqs",
    )
    if batch({"Records": [event]}, dead)["batchItemFailures"]:
        return False
    sqs.delete_message(QueueUrl=queue, ReceiptHandle=delivery["ReceiptHandle"])
    return True


def consume(queue, body):
    import boto3

    sqs = boto3.client("sqs")
    for _ in range(5):
        if deliver(sqs, queue):
            return
    dlq = sqs.create_queue(QueueName="dead")["QueueUrl"]
    sqs.send_message(QueueUrl=dlq, MessageBody=body)
    if not deliver(sqs, dlq, True):
        raise RuntimeError("Local dead-letter handling failed")


def dispatch(msg):
    from concurrent.futures import ThreadPoolExecutor

    import boto3

    sqs = boto3.client("sqs")
    queue = sqs.create_queue(QueueName="processing")["QueueUrl"]
    sqs.send_message(QueueUrl=queue, MessageBody=msg["body"])
    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(consume, queue, msg["body"]).result()


def demo(s, data, name="demo.csv"):
    from urllib.parse import urlparse
    from uuid import uuid4

    status, created = api(token=uuid4().hex, name=name)
    if status != 201:
        raise ValueError(created["error"]["code"])
    msg = upload(s, created, data)
    dispatch(msg)
    jid = created["job_id"]
    job = api(jid)[1]
    if job["status"] == "FAILED":
        return job, {}
    status, links = api(jid, True)
    if status != 200:
        raise RuntimeError("Results unavailable")
    output = {
        k: s.s3.get_object(Bucket=s.output, Key=urlparse(v).path[1:])["Body"].read()
        for k, v in links.items()
    }
    return job, output


if __name__ == "__main__":
    from scripts.generate import dataset

    with sandbox() as s:
        job, output = demo(s, dataset(4))
        print(json.dumps(job, indent=2), output["processed_data.csv"].decode())
