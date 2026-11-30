"""Follow the discount on Ethereum Core liquidations in a fixed window on 2024-08-05."""

import argparse
from collections import Counter, defaultdict
import json

from balance_check import check_payment
from flows import actor_flows
from receipts import quantity, receipt_summary
from rpc import DATA, Rpc, ReadError
from state import (
    LIQUIDATION_TOPIC, POOL, WETH, decode_event, format_units, health_history, read_market, value,
)

FIRST = 20_460_000
LAST = 20_460_199
ANCHORS = {
    FIRST: "0x3d4159da8b72271ab64ab68cc16886033aee99169daa82ba375d024b7628b03b",
    LAST: "0x8268fff48648d5f8176fe016140f1965c6f42819bf6d00a73c40ecd9558b85c4",
}
TRACE_RPC = "https://eth.drpc.org"
LOOKBACK = 32
USD = "0x" + "00" * 20


def collect_events(rpc):
    if int(rpc("eth_chainId", []), 16) != 1:
        raise ValueError("Expected Ethereum mainnet")
    finalized = rpc("eth_getBlockByNumber", ["finalized", False])
    if int(finalized["number"], 16) < LAST:
        raise ValueError("Window is above the finalized head")
    for number, expected in ANCHORS.items():
        block = rpc("eth_getBlockByNumber", [hex(number), False])
        if block["hash"] != expected or int(block["number"], 16) != number:
            raise ValueError(f"Unexpected boundary block {number}")

    events = []
    seen = set()
    for start in range(FIRST, LAST + 1, 50):
        end = min(start + 49, LAST)
        query = {"address": POOL, "topics": [LIQUIDATION_TOPIC],
                 "fromBlock": hex(start), "toBlock": hex(end)}
        for log in rpc("eth_getLogs", [query]):
            event = decode_event(log)
            event["block_hash"] = log["blockHash"].lower()
            key = (event["block"], event["log_index"])
            if key in seen or not start <= event["block"] <= end:
                raise ValueError("Duplicate or out-of-range liquidation log")
            seen.add(key)
            events.append(event)
    return sorted(events, key=lambda e: (e["block"], e["log_index"]))


def check_receipt_events(receipt, events):
    """Check both the event payloads and the complete list within each receipt."""
    found = []
    for log in receipt["logs"]:
        if (log["address"].lower() == POOL and log["topics"]
                and log["topics"][0].lower() == LIQUIDATION_TOPIC):
            found.append({**decode_event(log), "block_hash": log["blockHash"].lower()})
    if found != events:
        raise ValueError("Receipt liquidation events disagree with the range scan")
    index = quantity(receipt["transactionIndex"])
    if any(event["tx_index"] != index for event in found):
        raise ValueError("Liquidation event disagrees with receipt transaction index")


def mark_event(event, quotes, history):
    row = dict(event)
    for asset_key, amount_key in (("debt", "debt_repaid"), ("collateral", "collateral_seized")):
        quote = quotes[event[asset_key]]
        amount = event[amount_key]
        row[f"{asset_key}_units"] = format_units(amount, quote["decimals"])
        row[f"{asset_key}_symbol"] = quote["symbol"]
        row[f"{asset_key}_usd8"] = value(amount, quote)
    row["bonus_usd8"] = row["collateral_usd8"] - row["debt_usd8"]
    row["health"] = history[event["block"], event["user"]]
    return row


def measure_transaction(rpc, trace_rpc, block, market, events, history):
    tx_hash = events[0]["tx_hash"]
    receipt = rpc("eth_getTransactionReceipt", [tx_hash])
    if receipt["transactionHash"].lower() != tx_hash:
        raise ValueError("Receipt hash disagrees with the requested transaction hash")
    check_receipt_events(receipt, events)
    if block["hash"].lower() != events[0]["block_hash"]:
        raise ValueError(f"Unexpected block for {tx_hash}")

    missing = []
    try:
        trace = trace_rpc("trace_transaction", [tx_hash])
        if not trace:
            raise ReadError("Empty transaction trace")
    except ReadError as exc:
        trace = None
        missing.append(str(exc))
    summary = receipt_summary(receipt, block, trace)
    balance_checked = False
    if trace:
        try:
            replay = trace_rpc("trace_replayTransaction", [tx_hash, ["stateDiff"]])
            if replay.get("stateDiff") is None:
                raise ReadError("trace_replayTransaction returned no stateDiff")
        except ReadError as exc:
            missing.append(str(exc))
        else:
            check_payment(receipt, block, trace, replay, summary)
            balance_checked = True

    quotes = market["assets"]
    rows = [mark_event(event, quotes, history) for event in events]
    bonus = sum(row["bonus_usd8"] for row in rows)
    burn = value(summary["burn_wei"], quotes[WETH])
    tip = value(summary["tip_wei"], quotes[WETH])
    direct = residual = None
    if summary["direct_wei"] is not None:
        direct = value(summary["direct_wei"], quotes[WETH])
        residual = bonus - burn - tip - direct

    flows = actor_flows(receipt, trace, (e["liquidator"] for e in events), block)
    flow_values = {}
    for asset, amount in flows.items():
        quote = quotes.get(WETH if asset == "ETH" else asset)
        flow_values[asset] = value(amount, quote) if quote and amount is not None else None
    kept = sum(flow_values.values()) if None not in flow_values.values() else None
    return {
        "hash": tx_hash, "block": events[0]["block"], "sender": receipt["from"].lower(),
        "fee_recipient": block["miner"].lower(), **summary, "balance_checked": balance_checked,
        "missing_reads": missing, "bonus_usd8": bonus, "burn_usd8": burn, "tip_usd8": tip,
        "direct_usd8": direct, "residual_usd8": residual, "actor_flows_raw": flows,
        "actor_flows_usd8": flow_values, "actor_net_usd8": kept, "events": rows,
    }


def summarize(transactions):
    events = [event for tx in transactions for event in tx["events"]]
    callers = Counter(e["liquidator"] for e in events)
    bonuses = Counter()
    for event in events:
        bonuses[event["liquidator"]] += event["bonus_usd8"]
    crossings = Counter(e["health"]["delay_blocks"] for e in events
                        if e["health"].get("delay_blocks") is not None)
    callbacks = [tx["v3_swap_callback_liquidation"] for tx in transactions]
    payments = [tx["direct_wei"] for tx in transactions]
    summary = {
        "events": len(events), "transactions": len(transactions),
        "event_blocks": len({e["block"] for e in events}),
        "distinct_borrowers": len({e["user"] for e in events}),
        "distinct_senders": len({tx["sender"] for tx in transactions}),
        "callers_by_event_count": dict(callers.most_common()),
        "callers_by_bonus_usd8": dict(bonuses.most_common()),
        "explicit_flash_txs": sum(bool(tx["flash_evidence"]) for tx in transactions),
        "swap_txs": sum(bool(tx["swap_evidence"]) for tx in transactions),
        "v3_swap_callback_txs": sum(callbacks) if None not in callbacks else None,
        "flash_and_swap_txs": sum(bool(tx["flash_evidence"] and tx["swap_evidence"]) for tx in transactions),
        "observed_health_crossings_by_delay": dict(sorted(crossings.items())),
        "health_observation_status": dict(Counter(e["health"]["status"] for e in events)),
        "txs_with_direct_payment": sum(wei > 0 for wei in payments) if None not in payments else None,
        "balance_checks": sum(tx["balance_checked"] for tx in transactions),
        "debt_usd8": sum(e["debt_usd8"] for e in events),
        "collateral_usd8": sum(e["collateral_usd8"] for e in events),
    }
    for key in ("bonus_usd8", "burn_usd8", "tip_usd8", "direct_usd8", "residual_usd8",
                "actor_net_usd8", "gas_fee_wei", "burn_wei", "tip_wei", "direct_wei"):
        amounts = [tx[key] for tx in transactions]
        summary[key] = sum(amounts) if None not in amounts else None
    return summary


def measure(rpc, trace_rpc):
    events = collect_events(rpc)
    log_sources = [rpc.url]
    log_check_error = None
    if trace_rpc.url != rpc.url:
        try:
            other_events = collect_events(trace_rpc)
        except ReadError as exc:
            log_check_error = str(exc)
        else:
            if other_events != events:
                raise ValueError("The endpoints disagree on the liquidation events")
            log_sources.append(trace_rpc.url)
    history = health_history(rpc, events, LOOKBACK)
    by_block = defaultdict(list)
    for event in events:
        by_block[event["block"]].append(event)
    transactions, markets = [], {}
    for number, block_events in by_block.items():
        block = rpc("eth_getBlockByNumber", [hex(number), False])
        assets = {e[k] for e in block_events for k in ("debt", "collateral")}
        market = read_market(rpc, number, assets)
        if market["base_currency"] != USD or market["base_unit"] != 10**8:
            raise ValueError(f"Unexpected oracle base currency or unit at {number}")
        markets[str(number)] = {"hash": block["hash"], **market}
        by_tx = defaultdict(list)
        for event in block_events:
            by_tx[event["tx_hash"]].append(event)
        for tx_events in by_tx.values():
            transactions.append(measure_transaction(rpc, trace_rpc, block, market, tx_events, history))
    return {"chain_id": 1, "anchors": ANCHORS, "health_lookback": LOOKBACK,
            "log_sources": log_sources, "log_check_error": log_check_error,
            "summary": summarize(transactions), "markets": markets, "transactions": transactions}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="read only the local cache")
    args = parser.parse_args()
    rpc = Rpc(offline=args.offline)
    trace_rpc = Rpc(TRACE_RPC, offline=args.offline)
    report = measure(rpc, trace_rpc)
    path = DATA / "report.json"
    path.write_text(json.dumps(report, indent=2) + "\n")
    summary = report["summary"]
    print(f"Blocks {FIRST}–{LAST}: {summary['events']} liquidations in {summary['transactions']} transactions.")
    print("Log sources:", ", ".join(report["log_sources"]))
    if report["log_check_error"]:
        print("Second log scan unavailable:", report["log_check_error"])
    for label, key in (("Net bonus", "bonus"), ("Burn", "burn"), ("Tips", "tip"),
                       ("Direct payments", "direct"), ("Bonus after payments", "residual"),
                       ("Sender and liquidator net flows", "actor_net")):
        amount = summary[key + "_usd8"]
        print(f"{label}: {format_units(amount, 8) + ' USD' if amount is not None else 'unknown'}")
    print(f"{summary['balance_checks']} payments checked against balance changes. "
          f"{rpc.requests + trace_rpc.requests} network requests. Details: {path}")


if __name__ == "__main__":
    main()
