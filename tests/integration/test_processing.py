import json
from unittest.mock import patch

import pytest

from flow.store import Store
from flow.worker import failure, handler
from scripts.generate import dataset
from scripts.local import api, demo, upload


def run(*msgs, dead=False):
    return (failure if dead else handler)({"Records": msgs}, None)["batchItemFailures"]


def setup_job(s, data=None):
    j = api(token="job")[1]
    return j, upload(s, j, dataset(2) if data is None else data)


def test_e2e(store):
    job, files = demo(store, dataset(4))
    assert job["summary"]["currency_totals"] == {"USD": "0.60", "EUR": "0.60"}
    assert json.loads(files["processing_summary.json"]) == job["summary"]
    assert files["processed_data.csv"].count(b",0.30") == 4


def test_versions(store):
    j, m = setup_job(store)
    newer = upload(store, j, dataset(7))
    assert not run(m, newer, m) and not run(m, dead=True)
    job = api(j["job_id"])[1]
    assert job["attempt_count"] == 1 and job["summary"]["output_records"] == 2
    assert "upload" not in api(token="job")[1]
    assert api(j["job_id"], True, user="bob")[0] == 404


def test_crash(store):
    j, m = setup_job(store)
    sk = "JOB#" + j["job_id"]
    change = Store.change

    def crash(self, job, updates, fence=False):
        if fence:
            raise RuntimeError()
        return change(self, job, updates, fence)

    with patch.object(Store, "change", crash):
        assert run(m)
    stale = store.get("alice", sk)
    assert stale["status"] == "PROCESSING" and run(m) and run(m, dead=True)
    assert (
        store.s3.list_objects_v2(Bucket=store.output, Prefix="results/")["KeyCount"]
        == 3
    )
    store.change(stale, {"lease_expires_at": 0})
    assert not run(m)
    with pytest.raises(store.db.exceptions.ConditionalCheckFailedException):
        store.change(stale, {"status": "COMPLETED", "result_key": "bad"}, True)
    job = store.get("alice", sk)
    assert (
        job["attempt_count"] == 2 and stale["processing_owner"] not in job["result_key"]
    )


@pytest.mark.parametrize("dead", [True, False])
def test_transient(store, dead):
    j, m = setup_job(store)
    with patch.object(Store, "read", side_effect=TimeoutError()):
        assert run(m)
    assert api(j["job_id"])[1]["status"] == "RETRYING"
    assert not run(m, dead=dead)
    assert api(j["job_id"])[1]["status"] == ("FAILED" if dead else "COMPLETED")


def test_batch(store):
    j, m = setup_job(store, b"broken")
    bad = dict(m, messageId="bad", body="bad")
    test = dict(m, body=json.dumps({"Event": "s3:TestEvent"}))
    assert run(bad, m, test) == [{"itemIdentifier": "bad"}]
    assert not run(bad, dead=True)
    assert api(j["job_id"])[1]["error_code"] == "invalid_file"
    assert (
        store.s3.list_objects_v2(Bucket=store.output, Prefix="diagnostics/")["KeyCount"]
        == 1
    )


def test_multi(store, monkeypatch):
    monkeypatch.setenv("MAX_BYTES", "30")
    j, m = setup_job(store)
    m["body"] = json.dumps({"Records": [{}, *json.loads(m["body"])["Records"]]})
    assert run(m)
    assert api(j["job_id"])[1]["status"] == "FAILED"
    assert not run(m, dead=True)


def test_racing_claims(store):
    j, m = setup_job(store)
    snapshot = store.get("alice", "JOB#" + j["job_id"])
    store.change(
        snapshot,
        dict(status="PROCESSING", lease_expires_at=9999999999, processing_owner="one"),
    )
    with pytest.raises(store.db.exceptions.ConditionalCheckFailedException):
        store.change(snapshot, dict(status="PROCESSING", processing_owner="two"))
    assert run(m)


def test_expiry(store):
    j, m = setup_job(store)
    sk = "JOB#" + j["job_id"]
    store.change(store.get("alice", sk), {"upload_expires_at": 0})
    assert "upload" not in api(token="job")[1]
    assert not run(m)
    assert api(j["job_id"])[1]["status"] == "COMPLETED"
    store.change(store.get("alice", sk), {"expires_at": 1})
    assert api(j["job_id"], True)[0] == 404


def test_mismatched_event(store):
    j, m = setup_job(store)
    m["body"] = m["body"].replace(store.input, "wrong")
    assert run(m) and not run(m, dead=True)
    assert api(j["job_id"])[1]["status"] == "AWAITING_UPLOAD"


def test_moto_queue_delivery(store):
    import boto3

    sqs = boto3.client("sqs")
    url = sqs.create_queue(QueueName="processing")["QueueUrl"]
    j, m = setup_job(store)
    sqs.send_message(QueueUrl=url, MessageBody=m["body"])
    received = sqs.receive_message(
        QueueUrl=url, MessageSystemAttributeNames=["SentTimestamp"]
    )["Messages"][0]
    event = dict(
        messageId=received["MessageId"],
        attributes=received["Attributes"],
        body=received["Body"],
    )
    assert not run(event)
    assert api(j["job_id"])[1]["status"] == "COMPLETED"
