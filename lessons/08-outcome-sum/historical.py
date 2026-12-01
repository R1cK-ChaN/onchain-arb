"""Re-read the named events in the published windows from public Polymarket APIs."""

import argparse
import json
from collections import Counter
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode

from evidence import Evidence
from outcome_sum import GAMMA_URL, CLOB_URL, binary_pair, fee_rate, is_tradable, yes_index, yes_token

HISTORICAL = Path(__file__).resolve().parent / "data" / "historical"
DATA_API = "https://data-api.polymarket.com"
NBA = "NBA: 2027 Champion"
PGL = "PGL Major Singapore 2026: Winner"
# The November 30 09:41 recording names both events (revision 7b347df).
# Only NBA is named for the 12:05 window. No event is named for November 26.
WINDOWS = {
    "0941": ("2026-11-30T09:41:52Z", "2026-11-30T09:42:54Z"),
    "1205": ("2026-11-30T12:05:44Z", "2026-11-30T12:06:45Z"),
}


def exact_event(candidates, title):
    matches = [event for event in candidates if event["title"] == title]
    if len(matches) != 1 or not str(matches[0]["id"]).isascii() or not str(matches[0]["id"]).isdecimal():
        raise ValueError(f"expected one numeric event ID for {title}")
    return str(matches[0]["id"])


def named_events(store):
    # PF-249 provides a published market ID independent of the title search.
    boston = store.json("boston-market", GAMMA_URL + "/markets/2243297")
    if str(boston["id"]) != "2243297":
        raise ValueError("unexpected Boston market ID")
    events = {}
    for key, title in (("nba", NBA), ("pgl", PGL)):
        query = urlencode(dict(q=title, limit_per_type=10, search_profiles="false", search_tags="false"))
        search = store.json(key + "-search", GAMMA_URL + "/public-search?" + query)
        event_id = exact_event(search["events"], title)
        event = store.json(key + "-event", GAMMA_URL + "/events/" + event_id)
        if str(event["id"]) != event_id or event["title"] != title or event["negRisk"] is not True:
            raise ValueError(f"wrong event metadata for {title}")
        events[key] = event
    if (events["nba"]["negRiskMarketID"] != boston["negRiskMarketID"]
            or not any(str(row["id"]) == "2243297" for row in events["nba"]["markets"])):
        raise ValueError("Boston market missing from parent event")
    return events


def bounds(window):
    return tuple(int(datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp())
                 for stamp in WINDOWS[window])


def chart_counts(store, key, tokens, window):
    """PF-94. An omitted token has no returned series. Ignore points outside the window."""
    start, end = bounds(window)
    counts = Counter()
    for offset in range(0, len(tokens), 20):
        batch = tokens[offset:offset + 20]
        payload = {"markets": batch, "start_ts": start, "end_ts": end, "fidelity": 1}
        history = store.json(f"{key}-chart-{window}-{offset}", CLOB_URL + "/batch-prices-history",
                             payload)["history"]
        if not isinstance(history, dict) or history.keys() - set(batch):
            raise ValueError("chart returned an unexpected token")
        for token, points in history.items():
            for point in points:
                if type(point["t"]) is not int or not 0 <= point["p"] <= 1:
                    raise ValueError("invalid chart timestamp or price")
                if start <= point["t"] <= end:
                    counts[token] += 1
    return counts


def trade_counts(store, key, event, windows):
    """Walk the descending event feed until it spans the windows or the read budget is spent."""
    ranges = {window: bounds(window) for window in windows}
    oldest_start = min(start for start, _ in ranges.values())
    query = {"event_id": event["id"], "limit": 1000}
    conditions = {market["conditionId"] for market in event["markets"]}
    seen_cursors = set()
    counts = Counter()
    last_timestamp = None
    for page in range(1, 11):
        url = DATA_API + "/v2/trades?" + urlencode(query)
        reply = store.json(f"{key}-trades-{page}", url)
        for row in reply["data"]:
            timestamp = row["timestamp"]
            if (type(timestamp) is not int or row["condition_id"] not in conditions
                    or (last_timestamp is not None and timestamp > last_timestamp)):
                raise ValueError("unexpected trade condition or timestamp order")
            for window, (start, end) in ranges.items():
                if start <= timestamp <= end:
                    counts[window] += 1
            last_timestamp = timestamp
        paging = reply["pagination"]
        cursor = paging["next_cursor"]
        if paging["has_more"] is not bool(cursor) or (cursor and not reply["data"]):
            raise ValueError("inconsistent trade pagination")
        if cursor is None or last_timestamp < oldest_start:
            return {window: counts[window] for window in ranges}
        if cursor in seen_cursors:
            raise ValueError("trade feed repeated a cursor")
        seen_cursors.add(cursor)
        query["cursor"] = cursor
    # Event feed pages do not honor start/end. Do not infer zero for an uncovered window.
    return {window: counts[window] if last_timestamp < start else None
            for window, (start, _) in ranges.items()}


def event_report(store, key, event, windows):
    markets = event["markets"]
    conditions = {market["conditionId"] for market in markets}
    token_ids = [yes_token(market) for market in markets]
    if (not markets or len(conditions) != len(markets) or None in token_ids
            or len(set(token_ids)) != len(markets) or any(
                market["negRiskMarketID"] != event["negRiskMarketID"] for market in markets)):
        raise ValueError("missing or inconsistent market identifiers")
    resolved_url = DATA_API + "/v2/resolutions?" + urlencode({"event_id": event["id"]})
    resolutions = store.json(key + "-resolutions", resolved_url)["data"]
    resolved_ids = {row["condition_id"] for row in resolutions}
    if resolved_ids != conditions or len(resolved_ids) != len(resolutions):
        raise ValueError("resolution coverage differs from the Gamma listing")

    tradable = [market for market in markets if is_tradable(market)]
    closed = [market for market in markets if market["closed"] is True]
    tradable_tokens = {yes_token(market) for market in tradable}
    trades = trade_counts(store, key, event, windows)
    result = {
        "event": event["title"], "event_id": event["id"], "group": event["negRiskMarketID"],
        "metadata_read_utc": store.window(key + "-event", GAMMA_URL + "/events/" + event["id"])[1],
        "listed_now": len(markets), "tradable_now": len(tradable), "augmented_now": event["negRiskAugmented"],
        "tradable_other_now": sum(market.get("negRiskOther") is True for market in tradable),
        "versions_now": dict(Counter(market["version"] for market in markets)),
        "rates_per_million_on_tradable_legs_now": sorted({fee_rate(market) for market in tradable}),
        "closed_now": len(closed),
        "closed_with_gamma_winner_no_now": sum(
            binary_pair(market["outcomePrices"]) == (["0", "1"] if yes_index(market) == 0 else ["1", "0"])
            for market in closed
        ),
        "data_api_status_now": dict(Counter(row["status"] for row in resolutions)),
        "windows": {},
    }
    for window in windows:
        start, end = WINDOWS[window]
        end_time = datetime.fromisoformat(end.replace("Z", "+00:00"))
        closed_later = {yes_token(market) for market in closed
                        if datetime.fromisoformat(market["closedTime"]) > end_time}
        points = chart_counts(store, key, sorted(token_ids), window)
        result["windows"][window] = {
            "start_utc": start, "end_utc": end, "event_trade_rows": trades[window],
            "gamma_close_times_after_window": len(closed_later),
            "tokens_queried": len(token_ids), "tokens_with_points": len(points),
            "in_window_points": sum(points.values()),
            "tokens_with_points_tradable_now": len(tradable_tokens.intersection(points)),
            "tokens_with_points_closed_later": len(closed_later.intersection(points)),
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="use saved replies only")
    args = parser.parse_args()
    store = Evidence(HISTORICAL, offline=args.offline)
    events = named_events(store)
    reports = [event_report(store, "nba", events["nba"], ["0941", "1205"]),
               event_report(store, "pgl", events["pgl"], ["0941"])]
    print(json.dumps(reports, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
