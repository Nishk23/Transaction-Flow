import io
import json

import pytest

from flow.engine import InvalidFile, process
from scripts.generate import dataset


@pytest.mark.parametrize("kind", ["csv", "jsonl"])
def test_quality(kind):
    data = dataset(2, kind)
    row = data.splitlines(True)[-1]
    s, f = process(io.BytesIO(data + row + row.replace(b"T1", b"=1")), kind)
    assert s["currency_totals"] == {"EUR": "0.30", "USD": "0.30"}
    assert (
        s["total_records"],
        s["valid_records"],
        s["invalid_records"],
        s["duplicate_records"],
    ) == (4, 2, 1, 1)
    assert b"=1" not in f["processed_data.csv"]
    assert json.loads(f["validation_errors.json"])[0]["record"] == 3


@pytest.mark.parametrize(
    "data,kind",
    [
        (b"x,y", "csv"),
        (b"[]", "jsonl"),
        (b'{"x":1,"x":2}', "jsonl"),
        (b"", "csv"),
        (b"x" * 8193, "csv"),
        (dataset(2), "csv"),
        (b"\xff", "csv"),
        (b"{}\0", "jsonl"),
    ],
)
def test_structure(data, kind):
    with pytest.raises(InvalidFile):
        process(io.BytesIO(data), kind, 1)


def test_first_valid():
    data = dataset(1)
    row = data.splitlines(True)[-1]
    s, _ = process(io.BytesIO(data.replace(b"01-02", b"02-31") + row * 201), "csv")
    assert s["valid_records"] == 1 and s["errors_omitted"] == 101
