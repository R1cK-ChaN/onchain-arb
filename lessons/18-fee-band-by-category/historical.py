"""Re-read public metadata and chart history for events named in the November 30 records."""

import argparse
import json
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode

from book_evidence import Evidence
from collect_books import (MICRO, as_list, fee_rate, is_complete, is_tradable,
                           to_micro, yes_token)

DATA = Path(__file__).resolve().parent / "data" / "historical"
SEARCH = "https://gamma-api.polymarket.com/public-search"
RESOLUTIONS = "https://data-api.polymarket.com/v2/resolutions"
TRADE_SCHEMA = "https://data-api.polymarket.com/v2/openapi.json"
HISTORY = "https://clob.polymarket.com/batch-prices-history"

TITLES = {
    "bank": "Bank of England decision in December?",
    "match": "FC Dunav Ruse vs. PFC CSKA Sofia",
    "tweets": "Elon Musk # tweets November 28 - November 30, 2026?",
    "fed": "Fed Decision in January?",
    "pgl": "PGL Major Singapore 2026: Winner",
}
ORIGINAL_EVENT_IDS = {"bank": "1193553", "match": "1457381", "pgl": "1314910"}
# The original per-poll output also names the Fed in the later window.
WINDOWS = {
    "early": ("2026-11-30T10:04:16.857Z", "2026-11-30T10:14:23.856Z", ("bank", "fed", "pgl")),
    "late": ("2026-11-30T11:51:14.883Z", "2026-11-30T11:53:26.346Z", ("bank", "match", "tweets", "fed")),
}


def utc(value):
    # datetime.fromisoformat before Python 3.11 does not accept Z.
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def match_event(reply, title, observed_at):
    if reply["pagination"]["hasMore"]:
        raise ValueError(f"Incomplete Gamma search for {title}")
    matches = [
        event for event in reply.get("events", [])
        if event["title"] == title and event.get("negRisk") is True
        and utc(event["startDate"]) <= observed_at
        and (event.get("closed") is False
             or (event.get("closedTime") and utc(event["closedTime"]) >= observed_at))
    ]
    if len(matches) != 1:
        raise ValueError(f"Expected one exact dated match for {title}, got {len(matches)}")
    return matches[0]


def named_events(source):
    events = {}
    for key, title in TITLES.items():
        query = urlencode({"q": title, "limit_per_type": 50, "keep_closed_markets": 1,
                           "search_profiles": "false", "search_tags": "false"})
        reply = source.request_json("search-" + key, SEARCH + "?" + query)
        when = next(start for start, _, names in WINDOWS.values() if key in names)
        event = match_event(reply, title, utc(when))
        if key in ORIGINAL_EVENT_IDS and str(event["id"]) != ORIGINAL_EVENT_IDS[key]:
            raise ValueError(f"{title}: event ID differs from the preserved run output")
        events[key] = event
    return events


def batches(items):
    for start in range(0, len(items), 20):
        yield items[start:start + 20]


def market_identity(event, market):
    condition = market.get("conditionId")
    yes = yes_token(market)
    if not (condition and yes and event.get("negRiskMarketID")
            and market.get("negRiskMarketID") == event["negRiskMarketID"]
            and market.get("negRisk") is True and as_list(market["outcomes"]) == ["Yes", "No"]):
        raise ValueError(f"Invalid binary market or negative-risk group in event {event['id']}")
    return condition, yes


def resolution_rows(source, conditions):
    resolved = {}
    for index, group in enumerate(batches(conditions)):
        url = RESOLUTIONS + "?" + urlencode({"condition": ",".join(group)})
        reply = source.request_json(f"resolutions-{index}", url)
        for row in reply["data"]:
            key = row["condition_id"]
            if key not in group or key in resolved:
                raise ValueError("Unexpected or duplicate condition in resolution response")
            payouts = row.get("payouts")
            if payouts is not None and (not isinstance(payouts, list) or len(payouts) != 2
                    or any(type(p) is not int or p < 0 for p in payouts) or sum(payouts) != MICRO):
                raise ValueError(f"Invalid binary payout for {key}")
            resolved[key] = row
    return resolved


def markets_report(events, resolutions):
    result = {}
    for name, event in events.items():
        markets = event["markets"]
        rates = set()
        minimums = set()
        closed_outcomes = []
        for market in markets:
            rates.add(fee_rate(market))
            minimums.add(to_micro(market["orderMinSize"]))
            if not market.get("closed"):
                continue
            gamma_prices = [to_micro(p) for p in as_list(market["outcomePrices"])]
            row = resolutions.get(market["conditionId"], {})
            payouts = row.get("payouts")
            closed_outcomes.append({
                "condition_id": market["conditionId"], "leg": market["groupItemTitle"],
                "gamma_prices_millionths": gamma_prices, "gamma_closed": market["closedTime"],
                "data_api_status": row.get("status"), "data_api_payouts_millionths": payouts,
                "resolved_block": row.get("resolved_block"), "resolved_at": row.get("resolved_at"),
                "payouts_agree": (gamma_prices == payouts if payouts is not None else None),
            })
        result[name] = {
            "title": event["title"], "event_id": event["id"], "group_id": event["negRiskMarketID"],
            "listed_markets": len(markets), "tradable_now": sum(map(is_tradable, markets)),
            "rates_millionths": sorted(rates, key=lambda rate: -1 if rate is None else rate),
            "minimum_shares_millionths": sorted(minimums),
            "passes_market_completeness_test_now": is_complete(event),
            "closed_markets": closed_outcomes,
        }
    return result


def chart_counts(history, request_tokens, start, end):
    if not isinstance(history, dict) or set(history) - set(request_tokens):
        raise ValueError("Unexpected chart history keys")
    counts = {}
    for token in request_tokens:
        points = {}
        series = history.get(token, [])
        if not isinstance(series, list):
            raise ValueError("Invalid chart series")
        for row in series:
            stamp, price = row["t"], to_micro(row["p"])
            if type(stamp) is not int or not 0 <= price <= MICRO:
                raise ValueError("Invalid chart observation")
            if start <= stamp <= end and points.setdefault(stamp, price) != price:
                raise ValueError("Conflicting chart prices at the same second")
        counts[token] = len(points)
    return counts


def read_charts(source, events):
    result = {}
    for window, (first, last, names) in WINDOWS.items():
        # The chart endpoint uses whole seconds. Include only times inside the poll window.
        first_time = utc(first)
        start = int(first_time.timestamp()) + int(bool(first_time.microsecond))
        end = int(utc(last).timestamp())
        owners = {yes_token(market): name for name in names for market in events[name]["markets"]}
        totals = {name: {"requested_yes_tokens": 0, "tokens_with_points": 0,
                         "distinct_token_seconds": 0} for name in names}
        for index, group in enumerate(batches(list(owners))):
            body = {"markets": group, "start_ts": start, "end_ts": end, "fidelity": 1}
            reply = source.request_json(f"chart-{window}-{index}", HISTORY, body)
            for token, count in chart_counts(reply["history"], group, start, end).items():
                totals[owners[token]]["requested_yes_tokens"] += 1
                totals[owners[token]]["tokens_with_points"] += count > 0
                totals[owners[token]]["distinct_token_seconds"] += count
        result[window] = {"window_utc": [first, last], "events": totals}
    return result


def report(source):
    events = named_events(source)
    pairs = [market_identity(e, m) for e in events.values() for m in e["markets"]]
    if any(len(set(column)) != len(pairs) for column in zip(*pairs)):
        raise ValueError("Repeated condition or YES token among named events")
    resolutions = resolution_rows(source, [condition for condition, _ in pairs])
    schema = source.request_json("trades-schema", TRADE_SCHEMA)
    filters = schema["paths"]["/v2/trades"]["get"]["parameters"]
    return {
        "events": markets_report(events, resolutions),
        "chart_points": read_charts(source, events),
        "conditions_queried": len(pairs), "resolution_rows_returned": len(resolutions),
        "trade_time_filters": {p["name"]: p["description"] for p in filters
                               if p["name"] in ("start", "end")},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="read only saved responses")
    parser.add_argument("--data-dir", type=Path, default=DATA)
    args = parser.parse_args()
    print(json.dumps(report(Evidence(args.data_dir, args.offline)), indent=2, sort_keys=True))
