import csv
import io
import json
import re
import time
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, BinaryIO, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator


class InvalidFile(ValueError):
    pass


Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")]


class Transaction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    transaction_id: Identifier
    transaction_date: date
    customer_id: Identifier
    product_id: Identifier
    quantity: int
    unit_price: Decimal
    currency: Literal["USD", "EUR", "GBP", "INR", "CAD", "AUD"]
    payment_status: Literal["paid", "pending", "refunded", "failed"]

    @field_validator("quantity", "unit_price", "transaction_date", mode="before")
    @classmethod
    def parse(cls, v, info):
        formats = {
            "quantity": r"[1-9][0-9]{0,6}",
            "unit_price": r"[0-9]{1,10}(?:\.[0-9]{1,2})?",
            "transaction_date": r"[0-9]{4}-[0-9]{2}-[0-9]{2}",
        }
        if not re.fullmatch(formats[info.field_name], str(v), re.ASCII):
            raise ValueError()
        return v


columns = list(Transaction.model_fields)
files = ("processed_data.csv", "processing_summary.json", "validation_errors.json")


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise InvalidFile()
    return obj


def rows(stream: BinaryIO, kind: str, limit: int):
    header = None
    count = 0
    try:
        while line := stream.readline(8193):
            if len(line) > 8192 or b"\0" in line:
                raise InvalidFile()
            s = line.decode("utf-8-sig" if header is None and not count else "utf-8")
            if kind == "csv":
                fields = next(csv.reader([s], strict=True))
                if header is None:
                    if sorted(fields) != sorted(columns):
                        raise InvalidFile()
                    header = fields
                    continue
                obj = dict(zip(header, fields, strict=True))
            else:
                obj = json.loads(
                    s,
                    object_pairs_hook=unique,
                    parse_float=Decimal,
                    parse_constant=lambda _: None,
                )
                if not isinstance(obj, dict):
                    raise InvalidFile()
            count += 1
            if (
                count > limit
                or len(obj) > 16
                or any(
                    len(k) > 128 or isinstance(v, (list, dict)) or len(str(v)) > 256
                    for k, v in obj.items()
                )
            ):
                raise InvalidFile()
            yield obj
        if not count:
            raise InvalidFile()
    except (ValueError, csv.Error, RecursionError, ArithmeticError) as exc:
        raise InvalidFile() from exc


def process(
    stream: BinaryIO, kind: str, limit: int = 100000
) -> tuple[dict[str, Any], dict[str, bytes]]:
    start = time.monotonic()
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow([*columns, "transaction_value"])
    seen: set[str] = set()
    errors: list[dict] = []
    totals: dict[str, Decimal] = {}
    duplicates = invalid = 0
    for i, obj in enumerate(rows(stream, kind, limit), 1):
        try:
            tx = Transaction.model_validate(obj)
        except ValidationError:
            invalid += 1
            reason = "invalid_record"
        else:
            if tx.transaction_id not in seen:
                seen.add(tx.transaction_id)
                value = tx.quantity * tx.unit_price
                totals[tx.currency] = totals.get(tx.currency, Decimal(0)) + value
                writer.writerow(
                    [
                        tx.transaction_id,
                        tx.transaction_date.isoformat(),
                        tx.customer_id,
                        tx.product_id,
                        tx.quantity,
                        f"{tx.unit_price:.2f}",
                        tx.currency,
                        tx.payment_status,
                        f"{value:.2f}",
                    ]
                )
                continue
            duplicates += 1
            reason = "duplicate"
        if len(errors) < 100:
            errors.append(dict(record=i, reason=reason))
    n = len(seen)
    total = n + invalid + duplicates
    summary = dict(
        total_records=total,
        valid_records=n,
        invalid_records=invalid,
        duplicate_records=duplicates,
        output_records=n,
        quality_basis_points=10000 * n // total,
        currency_totals={k: f"{v:.2f}" for k, v in totals.items()},
        processing_ms=int((time.monotonic() - start) * 1000),
        errors_omitted=invalid + duplicates - len(errors),
    )
    return summary, dict(
        zip(
            files,
            [
                out.getvalue().encode(),
                json.dumps(summary).encode(),
                json.dumps(errors).encode(),
            ],
            strict=True,
        )
    )
