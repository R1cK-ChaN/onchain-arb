#!/usr/bin/env python3
"""Count and account for historical same-block V3 liquidity. Read-only."""

import argparse
import json
import sys
from collections import Counter, defaultdict
from dataclasses import asdict

from chain import DATA, WETH, BlockState, Rpc, checked_logs, log_identity, pool_ranking
from costs import fetch_cost_block, swap_call, trace_frames, transaction_costs
from events import (
    BURN, COLLECT, INITIALIZE, LAYOUT, MINT, SWAP, completed_cycle, decode_log,
    external_swaps, find_candidates, position_account, position_states, swept_collections,
)
from recording import atomic_write
from replay import compare_episode

FIRST, LAST, TOP = 20_000_000, 20_002_047, 5


def mark(amounts, price, token):
    """Value a signed two-token balance once, flooring to a raw token unit (PF-56)."""
    if token == 1:
        return amounts[1] + amounts[0] * price**2 // (1 << 192)
    return amounts[0] + amounts[1] * (1 << 192) // price**2


def marked_result(account, price, meta, costs):
    numeraire = 0 if meta["token0"] == WETH else 1
    denomination = meta[f"token{numeraire}"]
    fees, principal = account["fees"], account["principal_delta"]
    gross = None
    if fees is not None and principal is not None:
        gross = mark([f + p for f, p in zip(fees, principal)], price, numeraire)
    net = None
    if denomination == WETH and gross is not None and costs["cost_wei"] is not None:
        net = gross - costs["cost_wei"]
    return dict(token=denomination, sqrt_price_x96=price,
                fees=None if fees is None else mark(fees, price, numeraire),
                inventory_change=None if principal is None else mark(principal, price, numeraire),
                gross=gross, remainder_wei=net)


def analyze_block(rpc, number, raw, candidates, pools):
    events = sorted(map(decode_log, raw), key=lambda e: e.index)
    required = {e.tx for e in events}
    header, receipts, residual = fetch_cost_block(rpc, number, required)
    # Cross-check the log filter against receipts before using the event ordering.
    from_receipts = Counter(
        log_identity(log) for r in receipts.values() for log in r["logs"]
        if log["address"].lower() in pools and log["topics"] and log["topics"][0].lower() in LAYOUT
    )
    if from_receipts != Counter(map(log_identity, raw)):
        raise ValueError(f"pool log scan and receipts disagree at {number}")
    senders = {h: r["from"].lower() for h, r in receipts.items()}
    selected = [(c, external_swaps(c, senders)) for c in candidates]
    selected = [(c, outside) for c, outside in selected if outside]
    if not selected:
        return []
    mints = [c.mint for c, _ in selected]
    state = BlockState(rpc, header)

    def states(block):
        try:
            return position_states(state, block, mints)
        except RuntimeError:
            return [None] * len(mints)

    # One owner can close a range, then reuse exactly the same key later in the block.
    cycles = [
        (c, outside, before, after)
        for (c, outside), before, after in zip(selected, states(number - 1), states(number), strict=True)
        if completed_cycle(c, events, before, after)
    ]
    prior_collect_txs = {e.tx for c, _, _, _ in cycles for e in events
                         if e.kind == "Collect" and e.position == c.mint.position and e.index < c.mint.index}
    swept = swept_collections(events, {h: trace_frames(rpc, receipts[h])[0] for h in prior_collect_txs})
    selected = [(c, outside) for c, outside, _, _ in cycles]
    accounting = [position_account(c, events, before, after, swept) for c, _, before, after in cycles]
    tx_groups = []
    for (c, _), account in zip(selected, accounting):
        # A zero-liquidity Burn can credit fees in its own transaction (PF-271).
        txs = {e.tx for e in events if e.position == c.mint.position and e.kind in ("Mint", "Burn")
               and c.mint.index <= e.index <= c.burn.index}
        txs.update(e.tx for e in account["collects"])
        tx_groups.append(txs)
    shared = {h for h, n in Counter(h for group in tx_groups for h in group).items() if n > 1}
    by_tx_pool = defaultdict(list)
    for e in events:
        if e.kind == "Swap":
            by_tx_pool[e.tx, e.pool].append(e.index)
    rows = []
    for (c, outside), a, transactions in zip(selected, accounting, tx_groups):
        costs = transaction_costs(rpc, header, receipts, sorted(transactions), shared)
        args = {}
        for s in c.swaps:
            indices = by_tx_pool[s.tx, s.pool]
            args[s.index] = swap_call(rpc, receipts[s.tx], s.pool, indices.index(s.index), len(indices))
        compared = compare_episode(state, events, c.mint, c.swaps, args)
        swaps = [dict(event=asdict(s), tx_sender=senders[s.tx], outside_lp_senders=s in outside,
                      comparison=compared[s.index]) for s in c.swaps]
        a["collects"] = [asdict(e) for e in a["collects"]]
        lp_swaps = [e.index for e in events if e.pool == c.mint.pool and e.kind == "Swap"
                    and e.tx in transactions]
        rows.append(dict(block=number, block_hash=header["hash"], fee_recipient=header["miner"],
                         pool=c.mint.pool, mint=asdict(c.mint), burn=asdict(c.burn),
                         mint_tx_sender=senders[c.mint.tx], burn_tx_sender=senders[c.burn.tx],
                         swaps=swaps, lp_tx_same_pool_swap_logs=lp_swaps,
                         position=a, costs=costs, block_residual_wei=residual,
                         marked=marked_result(a, c.swaps[-1].sqrt_price, pools[c.mint.pool], costs)))
    return rows


def distribution(values):
    if not values:
        return {"count": 0}
    ordered = sorted(values)

    def rank(p):
        return ordered[(len(ordered) * p + 99) // 100 - 1]

    return dict(count=len(values), negative=sum(v < 0 for v in values),
                zero=values.count(0), positive=sum(v > 0 for v in values),
                minimum=ordered[0], p25=rank(25), p50=rank(50), p75=rank(75), maximum=ordered[-1])


def shared_accounts(rows):
    """Count each receipt once across all positions linked by a shared transaction."""
    by_hash = defaultdict(list)
    for i, row in enumerate(rows):
        for h in row["costs"]["shared_hashes"]:
            by_hash[h].append(i)
    remaining = {i for indices in by_hash.values() for i in indices}
    groups = []
    while remaining:
        pending = [min(remaining)]
        members = []
        while pending:
            i = pending.pop()
            if i in remaining:
                remaining.remove(i)
                members.append(rows[i])
                for h in rows[i]["costs"]["shared_hashes"]:
                    pending.extend(by_hash[h])
        receipts = {t["hash"]: t for member in members for t in member["costs"]["txs"]}
        gas = sum(t["gas_wei"] for t in receipts.values())
        direct = None
        if all(t["direct_wei"] is not None for t in receipts.values()):
            direct = sum(t["direct_wei"] for t in receipts.values())
        net = None
        if direct is not None and all(m["marked"]["token"] == WETH and m["marked"]["gross"] is not None
                                      for m in members):
            net = sum(m["marked"]["gross"] for m in members) - gas - direct
        groups.append(dict(block=members[0]["block"], mint_logs=sorted(m["mint"]["index"] for m in members),
                           transaction_count=len(receipts), gas_wei=gas, direct_wei=direct, remainder_wei=net))
    return groups


def summarize(rows):
    net = [r["marked"]["remainder_wei"] for r in rows if r["marked"]["remainder_wei"] is not None]
    external = {(r["pool"], r["block"], s["event"]["index"])
                for r in rows for s in r["swaps"] if s["outside_lp_senders"]}
    verified_positions = 0
    outcomes = Counter()
    mixed_remainders = []
    for row in rows:
        remainder = row["marked"]["remainder_wei"]
        if remainder is not None and row["lp_tx_same_pool_swap_logs"]:
            mixed_remainders.append(remainder)
        swaps = [s for s in row["swaps"] if s["outside_lp_senders"]]
        if any(step["share"][0] for s in swaps for step in s["comparison"]["steps"]):
            verified_positions += 1
        for swap in swaps:
            comparison = swap["comparison"]
            cases = comparison["comparisons"]
            if (comparison["mode_source"] != "pool call" or comparison["path_reason"]
                    or len(cases) != 1 or "no_jit_input" not in cases[0]):
                outcomes["unverified or conditional"] += 1
                continue
            case = cases[0]
            exact_input = case["mode"] == "exact input"
            benefit = case["extra_output"] if exact_input else case["input_saved"]
            if benefit is None:
                label = "different fills"
            elif benefit == 0:
                label = "equal"
            else:
                label = "better with mint" if benefit > 0 else "worse with mint"
            outcomes[f"{case['mode']}, {label}"] += 1
    return dict(episodes=len(rows), blocks=len({r["block"] for r in rows}),
                pools=len({r["pool"] for r in rows}), unique_external_swaps=len(external),
                positions_active_in_verified_paid_steps=verified_positions,
                external_swap_position_comparisons=dict(outcomes),
                episodes_by_pool=dict(Counter(r["pool"] for r in rows).most_common()),
                episodes_by_mint_tx_sender=dict(Counter(r["mint_tx_sender"] for r in rows).most_common()),
                same_mint_burn_sender=sum(r["mint_tx_sender"] == r["burn_tx_sender"] for r in rows),
                distinct_position_owners=len({r["mint"]["owner"] for r in rows}),
                unknown_remainders=len(rows) - len(net), remainder_wei=distribution(net),
                remainders_with_same_pool_swap=dict(count=len(mixed_remainders),
                                                   negative=sum(v < 0 for v in mixed_remainders)),
                shared_transaction_groups=shared_accounts(rows))


def scan(rpc, first, last, top):
    finalized = rpc.call("eth_getBlockByNumber", ["finalized", False])
    if not 0 < first <= last <= int(finalized["number"], 16) or top < 1:
        raise ValueError("need a positive pool count and an inclusive, finalized block range")
    endpoints = [rpc.call("eth_getBlockByNumber", [hex(b), False]) for b in (first, last)]
    if [int(h["number"], 16) for h in endpoints] != [first, last]:
        raise ValueError("mismatched start or end block")
    hashes = {}

    def remember(height, block_hash):
        if hashes.setdefault(height, block_hash.lower()) != block_hash.lower():
            raise ValueError(f"conflicting block hashes at {height}")

    for header in [finalized, *endpoints]:
        height = int(header["number"], 16)
        remember(height, header["hash"])
        remember(height - 1, header["parentHash"])
    anchor = endpoints[1]["hash"]
    swaps = checked_logs(rpc, first, last, [SWAP], anchor=anchor)
    for log in swaps:
        remember(int(log["blockNumber"], 16), log["blockHash"])
    counts = Counter(r["address"].lower() for r in swaps)
    pools = pool_ranking(rpc, anchor, counts, top)
    raw = [r for r in swaps if r["address"].lower() in pools]
    if pools:
        raw += checked_logs(rpc, first, last, [[MINT, BURN, COLLECT, INITIALIZE]], pools, anchor=anchor)
    by_block, pairs = defaultdict(list), defaultdict(list)
    for r in raw:
        height = int(r["blockNumber"], 16)
        remember(height, r["blockHash"])
        by_block[height].append(r)
    for c in find_candidates(map(decode_log, raw)):
        pairs[c.mint.block].append(c)
    rows = []
    for i, (b, cs) in enumerate(pairs.items(), 1):
        rows.extend(analyze_block(rpc, b, by_block[b], cs, pools))
        if i % 10 == 0:
            print(f"Checked {i}/{len(pairs)} candidate blocks", file=sys.stderr)
    return dict(first=first, last=last, first_hash=endpoints[0]["hash"], last_hash=endpoints[1]["hash"],
                first_timestamp=int(endpoints[0]["timestamp"], 16), last_timestamp=int(endpoints[1]["timestamp"], 16),
                finalized_at_scan=dict(number=int(finalized["number"], 16), hash=finalized["hash"]),
                swap_topic_logs=len(swaps), swap_topic_emitters=len(counts), ranked_pools=pools,
                candidate_pairs_before_sender_check=sum(map(len, pairs.values())),
                summary=summarize(rows), episodes=rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first", type=int, default=FIRST)
    parser.add_argument("--last", type=int, default=LAST)
    parser.add_argument("--top", type=int, default=TOP)
    parser.add_argument("--offline", action="store_true", help="rebuild the report from this window's saved RPC replies")
    args = parser.parse_args(argv)
    directory = DATA / f"rerun-{args.first}-{args.last}-top{args.top}"
    rpc = Rpc(args.offline, directory=directory)
    try:
        result = scan(rpc, args.first, args.last, args.top)
    finally:
        print(f"{rpc.requests} network requests this invocation", file=sys.stderr)
    path = directory / ("report-offline.json" if args.offline else "report.json")
    atomic_write(path, (json.dumps(result, indent=2) + "\n").encode())
    print(json.dumps(result["summary"], indent=2))
    print(path.relative_to(DATA.parent))


if __name__ == "__main__":
    main()
