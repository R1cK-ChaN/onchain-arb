"""Check the two published market names against public records (PF-14, 94, 95, 492)."""

import argparse
import json
import re
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode

from http_archive import Archive


DATA = Path(__file__).resolve().parent / "data"
GAMMA = "https://gamma-api.polymarket.com"
CLOB = "https://clob.polymarket.com"
START = datetime.fromisoformat("2026-11-30T11:54:07.187+00:00")
END = datetime.fromisoformat("2026-11-30T11:59:10.220+00:00")

# The original report abbreviates the chess market name. Lesson 32's
# November 30 roster suggests this candidate, but cannot establish identity.
EXAMPLES = (
    ("chess", "Javokhir Sindarov", "Will Javokhir Sindarov win the 2026 World Chess Championship?"),
    ("tennis", "Kacper Szymkowiak Christopher Papa", "Soma Bay 2: Kacper Szymkowiak vs Christopher Papa"),
)


def read(source, key, url, payload=None):
    result, meta = source.fetch(url, payload, time.monotonic_ns, key=key)
    if "error" in meta:
        raise ValueError(f"{key}: {meta['error']}")
    return result


def identity(market):
    version = market["version"]
    if version == "v1":
        ids = json.loads(market["clobTokenIds"])
    elif version == "v2":
        ids = market["positionIds"]
    else:
        raise ValueError(f"unknown market version {version!r}")
    labels = json.loads(market["outcomes"])
    if (not re.fullmatch(r"0x[0-9a-fA-F]{64}", market["conditionId"])
            or not isinstance(ids, list) or len(ids) != 2
            or any(not str(token).isdecimal() for token in ids)
            or str(ids[0]) == str(ids[1]) or len(labels) != 2):
        raise ValueError("incomplete binary market identity")
    return dict(question=market["question"], id=market["id"], condition=market["conditionId"],
                version=version, outcomes=labels, token_ids=list(map(str, ids)))


def named_market(source, name, words, title):
    # Only look for the selected question on this page. The name alone may
    # occur in many other chess markets.
    query = urlencode(dict(q=words, limit_per_type=50, keep_closed_markets=1, page=1))
    search = read(source, f"search-{name}-1", f"{GAMMA}/public-search?{query}")
    matches = {m["id"]: m for event in search["events"] for m in event["markets"]
               if m["question"] == title}
    if len(matches) != 1:
        raise ValueError(f"expected one exact question on the search page for {title}")
    listed, = matches.values()
    detail = read(source, f"market-{name}", f"{GAMMA}/markets/{listed['id']}")
    market = identity(detail)
    if market != identity(listed):
        raise ValueError(f"{name}: search and market detail identities differ")
    if datetime.fromisoformat(detail["createdAt"]) > START:
        raise ValueError(f"{name}: market was created after the published window began")
    if detail.get("closedTime") and datetime.fromisoformat(detail["closedTime"]) < END:
        raise ValueError(f"{name}: market closed before the published window ended")
    book_market = read(source, f"clob-market-{name}", f"{CLOB}/markets/{market['condition']}")
    clob_tokens = [(token["outcome"], str(token["token_id"])) for token in book_market["tokens"]]
    if (book_market["condition_id"] != market["condition"]
            or clob_tokens != list(zip(market["outcomes"], market["token_ids"]))):
        raise ValueError(f"{name}: Gamma and CLOB identities differ")
    return market


def check(source):
    markets = {name: named_market(source, name, words, title) for name, words, title in EXAMPLES}
    ids = [m["condition"] for m in markets.values()]
    query = urlencode({"condition": ",".join(ids)})
    rows = read(source, "resolutions", "https://data-api.polymarket.com/v2/resolutions?" + query)["data"]
    if sorted(row["condition_id"] for row in rows) != sorted(ids):
        raise ValueError("resolution rows differ from the requested conditions")
    by_condition = {row["condition_id"]: row for row in rows}
    tokens = [token for m in markets.values() for token in m["token_ids"]]
    body = dict(markets=tokens, start_ts=int(START.timestamp()), end_ts=int(END.timestamp()), fidelity=1)
    series = read(source, "history", CLOB + "/batch-prices-history", body)["history"]
    if set(series) != set(tokens):
        raise ValueError("chart series differ from the requested token IDs")
    for market in markets.values():
        row = by_condition[market["condition"]]
        market["resolution"] = {k: row[k] for k in ("status", "resolved_at", "resolved_block", "payouts")
                                if k in row}
        market["chart"] = []
        for token in market["token_ids"]:
            points = series[token]
            inside = [p for p in points if START <= datetime.fromtimestamp(p["t"], START.tzinfo) <= END]
            market["chart"].append({"in_window": inside, "outside_window": len(points) - len(inside)})
    source.finish()
    return markets


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="only read the archived responses")
    parser.add_argument("--archive", type=Path, default=DATA / "metadata.raw",
                        help="directory for this set of reads (default: data/metadata.raw)")
    args = parser.parse_args()
    print(json.dumps(check(Archive(args.archive, args.offline)), indent=2))


if __name__ == "__main__":
    main()
