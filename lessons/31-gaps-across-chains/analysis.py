"""Gap, fixed-size inventory trade and duration estimates at matched times."""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from fractions import Fraction
from itertools import combinations
from math import ceil


def price_atoms(pool, field="sqrt_price_x96"):
    """USDC atoms per WETH wei, using the V3 raw price (PF-56)."""
    if field not in pool:
        raise ValueError(f"rerun gaps.py for this window to supply the missing {field}")
    ratio = Fraction(pool[field] ** 2, 2**192)
    return ratio if pool["weth_is_token0"] else 1 / ratio


def gap_bps(low, high, buy_fee, sell_fee):
    """Raw and fee-adjusted marginal returns per unit of USDC spent."""
    ratio = Fraction(high, low)
    retained = Fraction((10**6 - buy_fee) * (10**6 - sell_fee), 10**12)
    return (ratio - 1) * 10_000, (ratio * retained - 1) * 10_000


@dataclass(frozen=True)
class PairQuote:
    spot_buy: str
    raw_bps: Fraction
    net_bps: Fraction
    size_buy: str
    before_gas: int
    after_gas: int


def compare(chains, a, b):
    """Try both directions to buy and sell the same WETH quantity."""
    prices = {name: price_atoms(chains[name]) for name in (a, b)}
    low, high = sorted((a, b), key=lambda name: (prices[name], name))
    raw = (prices[high] / prices[low] - 1) * 10_000

    def net_bps(buy, sell):
        cost = price_atoms(chains[buy], "buy_sqrt_price_x96")
        proceeds = price_atoms(chains[sell], "sell_sqrt_price_x96")
        return gap_bps(cost, proceeds, chains[buy]["fee"], chains[sell]["fee"])[1]

    net_low, net_high = net_bps(low, high), net_bps(high, low)
    spot_buy, net = (low, net_low) if net_low >= net_high else (high, net_high)

    buy_low = chains[high]["sell_usdc"] - chains[low]["buy_usdc"]
    buy_high = chains[low]["sell_usdc"] - chains[high]["buy_usdc"]
    size_buy, before_gas = (low, buy_low) if buy_low >= buy_high else (high, buy_high)
    # Gas uses the same scenario in either direction. Mark each leg at its
    # local midpoint and round each cost up to a whole USDC atom.
    gas = sum(ceil(prices[name] * chains[name]["gas_wei"]) for name in (a, b))
    return PairQuote(spot_buy, raw, net, size_buy, before_gas, before_gas - gas)


def positive_runs(times_and_buys, step):
    """Return (buy chain, first positive target, last positive target)."""
    runs = []
    previous_buy = None
    for target, buy in times_and_buys:
        if buy is not None:
            if buy == previous_buy and target == runs[-1][2] + step:
                runs[-1] = (buy, runs[-1][1], target)
            else:
                runs.append((buy, target, target))
        previous_buy = buy
    return runs


def distribution(values, format_value):
    """Min / nearest-rank p50 / nearest-rank p95 / max."""
    ordered = sorted(values)
    n = len(ordered)
    indices = (0, (50 * n - 1) // 100, (95 * n - 1) // 100, n - 1)
    return " / ".join(format_value(ordered[i]) for i in indices)


def usdc(atoms):
    whole, part = divmod(abs(atoms), 10**6)
    return f"{'-' if atoms < 0 else ''}{whole}.{part:06d}"


def utc(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def pair_report(samples, a, b, step):
    quotes = [compare(row["chains"], a, b) for row in samples]
    targets = [row["target"] for row in samples]
    runs = positive_runs(
        ((t, q.spot_buy if q.net_bps > 0 else None) for t, q in zip(targets, quotes)), step
    )
    positive = sum(q.net_bps > 0 for q in quotes)
    best_index = max(range(len(quotes)), key=lambda i: quotes[i].after_gas)
    best = quotes[best_index]
    sell = b if best.size_buy == a else a
    best_chains = samples[best_index]["chains"]

    def bps(value):
        return f"{float(value):.3f}"

    lines = [
        f"{a}/{b} -- min / p50 / p95 / max",
        "  raw gap (bp)          " + distribution((q.raw_bps for q in quotes), bps),
        "  after pool fees (bp)  " + distribution((q.net_bps for q in quotes), bps),
        f"  above fees {positive}/{len(quotes)} ({positive / len(quotes):.1%}), "
        f"{len(runs)} same-direction positive runs",
    ]
    if runs:
        buy, start, end = max(runs, key=lambda run: run[2] - run[1])
        spans = Counter(end - start for _, start, end in runs)
        lines.append("  sampled span x runs  " + ", ".join(
            f"{span}s x {count}" for span, count in sorted(spans.items())
        ))
        lines.append(f"  longest run: buy {buy}, {utc(start)} to {utc(end)}")
    lines.extend([
        "  before gas (USDC)     " + distribution((q.before_gas for q in quotes), usdc),
        "  after gas (USDC)      " + distribution((q.after_gas for q in quotes), usdc),
        f"  positive after gas {sum(q.after_gas > 0 for q in quotes)}/{len(quotes)}",
        f"  best at {utc(targets[best_index])}: buy {best.size_buy} for "
        f"{usdc(best_chains[best.size_buy]['buy_usdc'])} USDC, sell {sell} for "
        f"{usdc(best_chains[sell]['sell_usdc'])} USDC, "
        f"both gas costs {usdc(best.before_gas - best.after_gas)} USDC, "
        f"net {usdc(best.after_gas)} USDC",
    ])
    for i in sorted({0, len(quotes) // 2, len(quotes) - 1}):
        lines.append(f"  {utc(targets[i])}  net spot {bps(quotes[i].net_bps)} bp, "
                     f"buy {quotes[i].spot_buy}")
    return lines


def report(samples, step):
    """Summarize a nonempty series of matched three-chain snapshots."""
    if not samples or step <= 0:
        raise ValueError("supply at least one sample and a positive step")
    targets = [row["target"] for row in samples]
    if any(t <= previous for previous, t in zip(targets, targets[1:])):
        raise ValueError("targets must be in strictly increasing order")
    names = ("ethereum", "base", "arbitrum")
    lines = [f"{len(samples)} matched targets, {utc(targets[0])} to {utc(targets[-1])}, "
             f"sampling step {step}s"]
    for a, b in combinations(names, 2):
        lines.extend(["", *pair_report(samples, a, b, step)])
    return "\n".join(lines)
