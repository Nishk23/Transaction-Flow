import json

from flow.telemetry import count


def test_metric(capsys):
    count("DeadLetters")
    msg = json.loads(capsys.readouterr().out)
    assert msg["DeadLetters"] == [1] or msg["DeadLetters"] == 1
    assert msg["_aws"]["CloudWatchMetrics"][0]["Dimensions"] == [["Application"]]
