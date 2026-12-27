import base64
import json

import jsonschema
import yaml

from flow.api import handler
from scripts.local import api


def test_contract(store):
    status, j = api(token="k")
    assert status == 201, j
    with open("docs/api/openapi.yaml") as f:
        spec = yaml.safe_load(f)
    jsonschema.validate(j, spec["components"]["schemas"]["Job"])
    fields = j["upload"]["fields"]
    rules = json.loads(base64.b64decode(fields["policy"]))["conditions"]
    assert {"key": fields["key"]} in rules and [
        "content-length-range",
        1,
        10485760,
    ] in rules
    jid = j["job_id"]
    assert api(token="k")[1]["job_id"] == jid
    assert api(token="k", name="other.csv")[0] == 409
    assert api(jid, True)[0] == 409
    assert (
        api(jid, user="bob") == api("0" * 32) == (404, {"error": {"code": "not_found"}})
    )
    assert api(jid)[1]["status"] == "AWAITING_UPLOAD"
    assert handler({}, None)["statusCode"] == 401
    assert api(scope="openid")[0] == 403
    assert api(token="!")[0] == api(token="k", name="../x.csv")[0] == 400
    api(token="b")
    first = api(query={"limit": "1"})[1]
    second = api(query={"cursor": first["cursor"]})[1]
    assert len(second["jobs"]) == 1 and first["jobs"] != second["jobs"]
    assert api(query={"limit": "0"})[0] == 400
    assert api(user="bob")[1] == {"jobs": []}


def test_reference_kms_policy(store, monkeypatch):
    monkeypatch.setenv("INPUT_KMS_KEY", "example")
    fields = api(token="kms")[1]["upload"]["fields"]
    rules = json.loads(base64.b64decode(fields["policy"]))["conditions"]
    assert {"x-amz-server-side-encryption": "aws:kms"} in rules
    assert {"x-amz-server-side-encryption-aws-kms-key-id": "example"} in rules
