import csv
import io
import json
import sys

from flow.engine import columns


def dataset(n: int, kind: str = "csv") -> bytes:
    f = io.StringIO()
    w = csv.writer(f)
    if kind == "csv":
        w.writerow(columns)
    for i in range(n):
        row = [
            f"T{i}",
            "2026-01-02",
            "C1",
            "P1",
            3,
            "0.10",
            "USD" if i % 2 else "EUR",
            "paid",
        ]
        if kind == "csv":
            w.writerow(row)
        else:
            print(json.dumps(dict(zip(columns, row, strict=True))), file=f)
    return f.getvalue().encode()


if __name__ == "__main__":
    sys.stdout.buffer.write(dataset(int(sys.argv[1]), *sys.argv[2:]))
