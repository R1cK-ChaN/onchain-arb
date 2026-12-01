"""Read public history for the two November 30 windows cited by lesson 32."""

import argparse
import json
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlencode

from http_evidence import Evidence
from recording import DAY_MS, as_array, millionths

DATA = Path(__file__).resolve().parent / "data"
GAMMA = "https://gamma-api.polymarket.com/markets"
DATA_API = "https://data-api.polymarket.com/v2"
HISTORY = "https://clob.polymarket.com/batch-prices-history"
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)

# Header order within the three published time bands, in README.md and its
# November 30 predecessor (4ea19b7). Neither list uses today's market ranking.
EARLY = (
    "3902370 7266275 7288834 6507392 7266277 7350617 7372504 7150681 7266279 7288612 7261158 7372505 4906128",
    "3215008 3215009 3215005 3215007 3215006 7294261 4620900 7217539 7217538 7217546",
    "2772241 559652 4418549 2243322 2243499 679022 1193093 7277654 1447964 1193094 7277464 679051 679028",
)
LATE = (
    "3902370 7288834 7266275 6507392 7266277 7372504 7350617 7288612 7266279 7288606 7372505 7261158 7288616",
    "3215008 3215009 3215005 3215007 3215006 7294261 4620900 7217538 7217539 6367369 7217546",
    "2772241 559652 4418549 2243322 2243499 679022 1193093 7277654 1447964 1193094 7277635 7277464",
)
WINDOWS = (
    (EARLY, "11:32:43.733", "11:32:46.143", "12:02:46.516"),
    (LATE, "12:37:01.859", "12:37:05.219", "13:07:05.463"),
)


def milliseconds(iso):
    stamp = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    if stamp.utcoffset() is None:
        raise ValueError(f"missing timezone: {iso}")
    return (stamp - EPOCH) // timedelta(milliseconds=1)


def utc_ms(value):
    return (EPOCH + timedelta(milliseconds=value)).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def nov30(clock):
    return milliseconds("2026-11-30T" + clock + "Z")


def batches(items):
    for pos in range(0, len(items), 20):
        yield items[pos:pos + 20]


def get_metadata(store):
    ids = sorted({mid for groups in (EARLY, LATE) for group in groups for mid in group.split()})
    query = urlencode([("id", mid) for mid in ids] + [("limit", len(ids))])
    _, _, checked, data = store.request_json(f"{GAMMA}?{query}")
    sources = {str(row["id"]): (store.last_body, utc_ms(checked)) for row in data}
    missing = sorted(set(ids) - {str(row["id"]) for row in data})
    if missing:
        closed = urlencode([("id", mid) for mid in missing] + [("limit", len(missing)), ("closed", "true")])
        _, _, checked, closed_rows = store.request_json(f"{GAMMA}?{closed}")
        sources.update({str(row["id"]): (store.last_body, utc_ms(checked)) for row in closed_rows})
        data += closed_rows
    markets = {}
    for row in data:
        mid = str(row["id"])
        if mid in markets:
            raise ValueError(f"duplicate Gamma market ID {mid}")
        token_field = {"v1": "clobTokenIds", "v2": "positionIds"}[row["version"]]
        tokens = as_array(row[token_field])
        if as_array(row["outcomes"]) != ["Yes", "No"] or len(tokens) != 2:
            raise ValueError(f"unexpected outcomes for {mid}")
        markets[mid] = {"id": mid, "question": row["question"], "end_ms": milliseconds(row["endDate"]),
                        "yes_token": str(tokens[0]), "condition_id": row["conditionId"],
                        "closed": row["closed"], "gamma_body": sources[mid][0], "gamma_read_utc": sources[mid][1],
                        "outcome_prices": as_array(row["outcomePrices"])}
    if set(ids) != markets.keys():
        raise ValueError(f"incomplete Gamma ID query: {set(ids).symmetric_difference(markets)}")
    if any(len({m[key] for m in markets.values()}) != len(ids) for key in ("yes_token", "condition_id")):
        raise ValueError("market IDs do not identify distinct conditions and YES tokens")
    return dict(sorted(markets.items()))


def get_trades(store, markets):
    """Page the two cohorts to before both windows, retaining settlement seconds."""
    by_condition = {m["condition_id"]: m for m in markets.values()}
    start = nov30(WINDOWS[0][2]) // 1000
    # Keep nearby settlements as well, to look up event hashes across window edges.
    stop = nov30(WINDOWS[-1][3]) // 1000 + 120
    rows = []
    for batch in batches(list(by_condition)):
        query = {"condition": ",".join(batch), "limit": 1000, "taker_only": "true"}
        cursors = set()
        previous = None
        while True:
            requests = store.network_requests
            reply = store.request_json(f"{DATA_API}/trades?{urlencode(query)}")[-1]
            if store.network_requests > requests:
                time.sleep(0.5)
            for row in reply["data"]:
                ts = row["timestamp"]
                if row["condition_id"] not in batch or (previous is not None and ts > previous):
                    raise ValueError("unexpected condition or non-descending trade page")
                previous = ts
                market = by_condition[row["condition_id"]]
                if row["token_id"] == market["yes_token"] and start <= ts <= stop:
                    if row["side"] not in ("BUY", "SELL") or row["outcome"] != "Yes":
                        raise ValueError("unexpected side or label on YES settlement")
                    rows.append({**{k: row[k] for k in ("timestamp", "price", "size", "transaction_hash", "side")},
                                 "id": market["id"], "data_api_body": store.last_body})
            cursor = reply["pagination"]["next_cursor"]
            if not cursor or (previous is not None and previous < start):
                break
            if not reply["data"] or cursor in cursors:
                raise ValueError("empty or repeated trade page")
            cursors.add(cursor)
            query["cursor"] = cursor
    return rows


def get_resolutions(store, markets):
    by_condition = {m["condition_id"]: m["id"] for m in markets.values()}
    rows = {}
    for batch in batches(list(by_condition)):
        query = urlencode({"condition": ",".join(batch)})
        _, _, checked, reply = store.request_json(f"{DATA_API}/resolutions?{query}")
        for row in reply["data"]:
            condition = row["condition_id"]
            if condition not in batch or condition in rows:
                raise ValueError("unexpected or duplicate resolution")
            rows[condition] = {**row, "data_api_body": store.last_body, "data_api_read_utc": utc_ms(checked)}
    return {mid: rows.get(condition) for condition, mid in by_condition.items()}


def get_charts(store, selected, start, end):
    by_token = {m["yes_token"]: m["id"] for m in selected}
    charts = {}
    sources = {}
    outside = 0
    for batch in batches(list(by_token)):
        body = {"markets": batch, "start_ts": start // 1000, "end_ts": end // 1000, "fidelity": 1}
        reply = store.request_json(HISTORY, body)[-1]["history"]
        if set(reply) - set(batch):
            raise ValueError("price history includes an unrequested token")
        for token in batch:
            points = [(p["t"], millionths(p["p"])) for p in reply.get(token, [])]
            if any(not 0 <= price <= 1_000_000 for _, price in points):
                raise ValueError("invalid chart price")
            # The endpoint can append today's price even for a historical query.
            inside = [(t, p) for t, p in points if start <= t * 1000 <= end]
            outside += len(points) - len(inside)
            charts[by_token[token]] = inside
            sources[by_token[token]] = store.last_body
    return charts, sources, outside


def compare_header(header, markets):
    differences = []
    counts = Counter()
    for old in header["markets"]:
        mid = old["id"]
        current = markets[mid]
        for key in ("id", "question", "end_ms", "condition_id", "yes_token"):
            if old[key] == current[key]:
                counts[key] += 1
            else:
                differences.append({"id": mid, "field": key, "recorded": old[key], "current": current[key],
                                    "gamma_body": current["gamma_body"], "recording": "../observed.jsonl:1"})
    return {"equal_fields": counts, "differences": differences}


def compare_prices(polls, charts, sources):
    """Compare points strictly between consecutive reads that name the same book."""
    stable = 0
    differences = []
    for mid, points in charts.items():
        for sec, price in points:
            for left, right in zip(polls, polls[1:]):
                if sec * 1000 < left["read_ms"] or sec * 1000 + 999 >= right["start_ms"]:
                    continue
                first = left["books"].get(mid)
                second = right["books"].get(mid)
                if not first or not second or not first.get("hash") or first != second:
                    break
                bid, ask = first["bid"], first["ask"]
                if bid is None or ask is None or bid >= ask or first["book_ms"] > left["read_ms"]:
                    break
                stable += 1
                if price * 2 != bid + ask:
                    differences.append({"id": mid, "chart_second": sec, "book_hash": first["hash"],
                                        "left_read_ms": left["read_ms"], "right_read_ms": right["read_ms"],
                                        "recorded_midpoint_pusd": str(Decimal(bid + ask) / 2_000_000),
                                        "chart_price_pusd": str(Decimal(price) / 1_000_000),
                                        "chart_body": sources[mid], "recording": "../observed.jsonl"})
                break
    return {"bracketed": stable, "equal": stable - len(differences), "differences": differences}


def compare_trades(recorded, trades):
    """Use settlement transaction hashes to compare printed fields without rounding."""
    by_hash = defaultdict(list)
    for t in trades:
        by_hash[t["transaction_hash"]].append(t)
    counts = Counter()
    differences = []
    example = None
    unique_joins = 0
    stream_counts = Counter(row["tx_hash"] for _, row in recorded)
    for line, old in recorded:
        tx = old["tx_hash"]
        matches = by_hash.get(tx, [])
        if stream_counts[tx] != 1 or len(matches) != 1:
            differences.append({"tx": tx, "recording": f"../observed.jsonl:{line}",
                                "settlement_candidates": matches, "reason": "ambiguous or missing join"})
            continue
        unique_joins += 1
        row = matches[0]
        cells = {
            "market_id": (old["market"], row["id"]),
            "side": (old["side"], row["side"]),
            "size_shares": (Decimal(old["size"]) / 1_000_000, Decimal(row["size"])),
            "price_pusd": (Decimal(old["price"]) / 1_000_000, Decimal(row["price"])),
        }
        result = {"tx": tx, "market_id": old["market"], "recording": f"../observed.jsonl:{line}",
                  "data_api_body": row["data_api_body"]}
        changed = {}
        for key, (stream, settled) in cells.items():
            if stream == settled:
                counts[key] += 1
            else:
                changed[key] = {"stream": str(stream), "settlement": str(settled)}
        if changed:
            differences.append({**result, "different_fields": changed})
        if old["market"] == "7217538" and old["timestamp_ms"] == nov30("11:32:54.977"):
            example = {**result, "stream_event_ms": old["timestamp_ms"], "settlement_second": row["timestamp"],
                       "fields": {k: [str(a), str(b)] for k, (a, b) in cells.items()}}
    return {"unique_hash_joins": unique_joins, "equal_fields": counts, "differences": differences, "example": example}


def window_report(store, config, markets, resolutions, trades, recording=None):
    groups, discovery, start_text, end_text = config
    start, end = nov30(start_text), nov30(end_text)
    selected = [markets[mid] for group in groups for mid in group.split()]
    ids = {row["id"] for row in selected}
    if len(ids) != len(selected):
        raise ValueError("duplicate published ID in time bands")
    band_differences = []
    for index, group in enumerate(groups):
        for mid in group.split():
            remaining = markets[mid]["end_ms"] - nov30(discovery)
            actual = 0 if remaining <= DAY_MS else 1 if remaining <= 30 * DAY_MS else 2
            if remaining <= 0 or actual != index:
                band_differences.append({"id": mid, "published_band": index, "remaining_ms": remaining,
                                         "gamma_body": markets[mid]["gamma_body"]})
    settled = [r for r in trades if r["id"] in ids and start <= r["timestamp"] * 1000 <= end]
    charts, sources, outside = get_charts(store, selected, start, end)
    statuses = Counter()
    outcomes = Counter()
    for row in selected:
        resolution = resolutions[row["id"]]
        status = resolution["status"] if resolution else "missing"
        statuses[status] += 1
        if status == "resolved" and row["closed"]:
            winners = {"1,0": "Yes", "0,1": "No"}
            outcomes[winners.get(",".join(row["outcome_prices"]), "other")] += 1
    report = {"window_utc": [start_text, end_text], "market_count": len(selected),
              "band_differences": band_differences, "band_counts": [len(g.split()) for g in groups],
              "resolution_status": statuses, "closed_gamma_outcomes": outcomes,
              "yes_settlement_rows": len(settled),
              "yes_settlement_hashes": len({r["transaction_hash"] for r in settled}),
              "chart_rows": sum(map(len, charts.values())), "chart_skipped_outside_window": outside}
    if recording is not None:
        public_hashes = {r["transaction_hash"] for r in settled}
        stream_hashes = {r["tx_hash"] for r in recording if r["type"] == "trade"}
        report["same_window_hashes"] = {"shared": len(public_hashes & stream_hashes),
                                        "settlement_only": sorted(public_hashes - stream_hashes),
                                        "stream_only": sorted(stream_hashes - public_hashes)}
        polls = [r for r in recording if r["type"] == "poll"]
        report["stable_chart_comparison"] = compare_prices(polls, charts, sources)
    else:
        report["50_share_sale_candidates_in_window"] = [
            r for r in settled if r["id"] == "6507392" and r["side"] == "SELL"
            and Decimal(r["price"]) == Decimal("0.035") and Decimal(r["size"]) == 50
        ]
        # Only the side, market and event time were published for the final fill.
        # A nearby settlement is a candidate, not a transaction-hash match.
        report["6367369_sell_settlements_within_10s_of_final_print"] = [
            r for r in settled if r["id"] == "6367369" and r["side"] == "SELL"
            and abs(r["timestamp"] * 1000 - nov30("13:06:47.594")) <= 10_000
        ]
    return report


def report(store, recording):
    # Keep the schema used to distinguish the settlement clock from the stream's event clock (PF-506).
    schema = store.request_json(DATA_API + "/openapi.json")[-1]
    if "/v2/trades" not in schema["paths"]:
        raise ValueError("missing trade endpoint in the Data API schema")
    markets = get_metadata(store)
    resolutions = get_resolutions(store, markets)
    trades = get_trades(store, markets)
    with recording.open(encoding="utf-8") as stream:
        rows = [json.loads(line) for line in stream]
    header = rows[0]
    if (header.get("type") != "header" or header.get("discovery_ms") != nov30(WINDOWS[0][1])
            or sorted(m["id"] for m in header["markets"]) != sorted(i for g in EARLY for i in g.split())):
        raise ValueError("recording does not have the published cohort and discovery time")
    recorded = [(n, r) for n, r in enumerate(rows, 1) if r["type"] == "trade"]
    return {
        "recording": "../observed.jsonl", "published_date_utc": "2026-11-30", "market_count": len(markets),
        "header": compare_header(header, markets), "early_stream_vs_settlement": compare_trades(recorded, trades),
        "windows": [window_report(store, WINDOWS[0], markets, resolutions, trades, rows),
                    window_report(store, WINDOWS[1], markets, resolutions, trades)],
        "markets": [{**market, "resolution": {k: v for k, v in (resolutions[mid] or {}).items()
                                              if k in ("status", "payouts", "price", "resolved_at", "resolved_block",
                                                       "last_update_timestamp", "data_api_body", "data_api_read_utc")}}
                    for mid, market in markets.items()],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="read only the saved historical responses")
    args = parser.parse_args()
    print(json.dumps(report(Evidence(DATA / "history", args.offline), DATA / "observed.jsonl"),
                     indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
