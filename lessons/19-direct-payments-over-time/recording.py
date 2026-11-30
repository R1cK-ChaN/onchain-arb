"""File format shared by the recorder and the offline report."""

import json
from pathlib import Path

DEFAULT_FILE = Path(__file__).parent / "data" / "blocks.jsonl"


def validate_row(row, previous=None, *, allow_legacy=False):
    if not isinstance(row, dict) or type(row.get("number")) is not int or row["number"] < 0:
        raise ValueError("expected a block number")
    if previous and row["number"] != previous["number"] + 1:
        raise ValueError(f"expected block {previous['number'] + 1}, got {row['number']}")
    if row.get("status") == "missing":
        if not isinstance(row.get("error"), str) or not row["error"]:
            raise ValueError("missing block needs an error")
    elif row.get("status") == "ok":
        for key in ("timestamp", "transactions", "burned", "priority",
                    "balance_before", "balance_after", "withdrawn", "recipient_spent", "direct"):
            if type(row.get(key)) is not int or (key != "direct" and row[key] < 0):
                raise ValueError(f"invalid integer {key}")
        if "blob_burned" in row:
            blob_burned = row["blob_burned"]
            if type(blob_burned) is not int or not 0 <= blob_burned <= row["burned"]:
                raise ValueError("invalid blob_burned")
        elif not allow_legacy:
            raise ValueError("missing blob_burned: record to a new file for execution and blob burn")
        remainder = (row["balance_after"] - row["balance_before"] - row["priority"]
                     - row["withdrawn"] + row["recipient_spent"])
        if row["direct"] != remainder:
            raise ValueError("direct does not reconcile with saved balances, fees and spending")
        for key in ("hash", "parent_hash", "recipient", "extra_data", "label"):
            if not isinstance(row.get(key), str) or (key != "label" and not row[key]):
                raise ValueError(f"invalid {key}")
    else:
        raise ValueError("unknown status")
    if previous and previous.get("hash") and row.get("parent_hash"):
        if previous["hash"] != row["parent_hash"]:
            raise ValueError(f"parent hash mismatch at block {row['number']}")


def read_rows(stream):
    rows = []
    burn_includes_blobs = None
    for line_number, line in enumerate(stream, start=1):
        try:
            row = json.loads(line)
            validate_row(row, rows[-1] if rows else None, allow_legacy=True)
            if row["status"] == "ok":
                includes_blobs = "blob_burned" in row
                if burn_includes_blobs is not None and includes_blobs != burn_includes_blobs:
                    raise ValueError("mixed burn definitions in one recording")
                burn_includes_blobs = includes_blobs
        except ValueError as error:
            raise ValueError(f"line {line_number}: {error}") from error
        rows.append(row)
    if not rows:
        raise ValueError("empty recording")
    return rows
