"""File format shared by the recorder and the offline report."""

import json
from pathlib import Path

DEFAULT_FILE = Path(__file__).parent / "data" / "blocks.jsonl"


def validate_row(row, previous=None):
    if not isinstance(row, dict) or type(row.get("number")) is not int or row["number"] < 0:
        raise ValueError("expected a block number")
    if previous and row["number"] != previous["number"] + 1:
        raise ValueError(f"expected block {previous['number'] + 1}, got {row['number']}")
    if row.get("status") == "missing":
        if not isinstance(row.get("error"), str) or not row["error"]:
            raise ValueError("missing block needs an error")
    elif row.get("status") == "ok":
        for key in ("timestamp", "burned", "priority", "direct"):
            if type(row.get(key)) is not int or (key != "direct" and row[key] < 0):
                raise ValueError(f"invalid integer {key}")
        for key in ("hash", "parent_hash", "recipient", "label"):
            if not isinstance(row.get(key), str) or (key != "label" and not row[key]):
                raise ValueError(f"invalid {key}")
    else:
        raise ValueError("unknown status")
    if previous and previous.get("hash") and row.get("parent_hash"):
        if previous["hash"] != row["parent_hash"]:
            raise ValueError(f"parent hash mismatch at block {row['number']}")


def read_rows(stream):
    rows = []
    for line_number, line in enumerate(stream, start=1):
        try:
            row = json.loads(line)
            validate_row(row, rows[-1] if rows else None)
        except ValueError as error:
            raise ValueError(f"line {line_number}: {error}") from error
        rows.append(row)
    if not rows:
        raise ValueError("empty recording")
    return rows
