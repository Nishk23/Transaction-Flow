import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from clients.cli import cli
from flow.engine import files
from scripts.local import sandbox


@pytest.mark.parametrize("ext", ["csv", "jsonl"])
def test_workflow(monkeypatch, tmp_path, ext):
    sample = Path("samples", f"transactions.{ext}").resolve()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AWS_PROFILE", "missing-profile")
    monkeypatch.setenv("AWS_ENDPOINT_URL", "https://invalid.invalid")
    runner = CliRunner()

    def invoke(*args):
        result = runner.invoke(cli, args, catch_exceptions=False)
        assert not result.exit_code, result.output
        return result.output

    assert "COMPLETED" in invoke("submit", "--file", str(sample))
    jid = invoke("list").split()[0]
    snapshot = json.loads(invoke("status", "--job-id", jid))
    assert snapshot["summary"]["currency_totals"] == {"USD": "26.00", "EUR": "0.30"}
    assert "upload" not in snapshot
    target = Path(invoke("download", "--job-id", jid).strip())
    assert {f.name for f in target.iterdir()} == set(files)
    assert json.loads((target / files[1]).read_text()) == snapshot["summary"]
    assert json.loads(invoke("monitor"))["duplicate_records"] == 1


def test_failed_job(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    Path("bad.csv").write_text("wrong,header")
    runner = CliRunner()
    assert runner.invoke(cli, ["submit", "--file", "bad.csv"]).exit_code == 1
    assert json.loads(runner.invoke(cli, ["monitor"]).output)["failed"] == 1
    jid = runner.invoke(cli, ["list"]).output.split()[0]
    for key in (jid, "../bad", "0" * 32):
        assert runner.invoke(cli, ["download", "--job-id", key]).exit_code == 1


def test_mock_isolation():
    from botocore.httpsession import URLLib3Session

    with sandbox(), pytest.raises(RuntimeError, match="blocked"):
        URLLib3Session().send(None)
