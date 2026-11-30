#!/usr/bin/env python3
"""Summarize a recording of Ethereum fee-recipient payments offline."""

import argparse
import json
import random
import re
from collections import defaultdict
from fractions import Fraction
from pathlib import Path

from recording import DEFAULT_FILE, read_rows

WEI = 10**18
CLIENT_VERSION = re.compile(r"(?:Geth|Nethermind|Besu|Erigon|Reth)[/ -]+v?\d+\.\d+\b", re.I)
GETH_EXTRA_DATA = re.compile(r"\?+geth\?+go\d+\.\d+\b", re.I)


def encoded_geth(raw):
    """Match the four short RLP strings in Geth's default extraData."""
    if not 1 <= len(raw) <= 32 or raw[0] != 0xc0 + len(raw) - 1:
        return False
    fields = []
    pos = 1
    while pos < len(raw):
        size = raw[pos] - 0x80
        pos += 1
        if not 1 <= size <= len(raw) - pos:
            return False
        fields.append(raw[pos:pos + size])
        pos += size
    return (len(fields) == 4 and len(fields[0]) == 3 and fields[1] == b"geth"
            and re.fullmatch(rb"go\d+\.\d+[.\w-]*", fields[2]) is not None
            and re.fullmatch(rb"[a-z0-9]+", fields[3]) is not None)


def local_candidate(label, extra_labels, extra_data=""):
    """Recognize client signatures independently of the fee recipient's balance."""
    if label in extra_labels or label == "Nethermind" or CLIENT_VERSION.match(label):
        return True
    try:
        raw = bytes.fromhex(extra_data.removeprefix("0x"))
    except ValueError:
        return False
    if raw and raw[0] >= 0xc0:
        return encoded_geth(raw)
    return GETH_EXTRA_DATA.match(label) is not None


def ratio(part, whole):
    return Fraction(part, whole) if whole > 0 else None


def percentile(ordered, numerator, denominator):
    """Linear interpolation between adjacent values in a sorted sample."""
    if not ordered:
        return None
    index, remainder = divmod((len(ordered) - 1) * numerator, denominator)
    value = ordered[index]
    if remainder:
        value += (ordered[index + 1] - value) * Fraction(remainder, denominator)
    return value


def bootstrap(pairs, draws, seed):
    """Resample whole (direct, income) pairs. A one-block group has no interval."""
    ratios = []
    rng = random.Random(seed)
    if len(pairs) >= 2:
        for _ in range(draws):
            direct = income = 0
            for _ in pairs:
                payment, received = rng.choice(pairs)
                direct += payment
                income += received
            if income > 0:
                ratios.append(Fraction(direct, income))
    ratios.sort()
    return percentile(ratios, 1, 40), percentile(ratios, 39, 40), len(ratios)


def statistics(blocks, draws, seed):
    pairs = [(b["direct"], b["priority"] + b["direct"]) for b in blocks]
    shares = sorted(Fraction(direct, income) for direct, income in pairs if income > 0)
    direct = sum(b["direct"] for b in blocks)
    priority = sum(b["priority"] for b in blocks)
    return {
        "burned": sum(b["burned"] for b in blocks),
        "priority": priority,
        "direct": direct,
        "share": ratio(direct, priority + direct),
        "quartiles": [percentile(shares, k, 4) for k in (1, 2, 3)],
        "defined": len(shares),
        "bootstrap": bootstrap(pairs, draws, seed),
    }


def pct(value):
    return f"{float(value):.2%}" if value is not None else "n/a"


def eth(wei):
    whole, fraction = divmod(abs(wei), WEI)
    digits = f"{whole}.{fraction:018d}".rstrip("0").rstrip(".")
    return "-" + digits if wei < 0 else digits


def print_group(name, blocks, draws, seed):
    stats = statistics(blocks, draws, seed)
    amounts = [stats[key] for key in ("burned", "priority", "direct")]
    total = sum(amounts)
    split = [f"{eth(amount)} ({pct(ratio(amount, total))})" for amount in amounts]
    low, high, valid = stats["bootstrap"]
    interval = f"{pct(low)}..{pct(high)}" if low is not None else "n/a"
    if len(blocks) >= 2 and valid != draws:
        interval += f" ({valid}/{draws} positive-income draws)"
    print("\t".join([
        name, str(len(blocks)), *split, pct(stats["share"]), interval,
        "/".join(pct(q) for q in stats["quartiles"]), str(stats["defined"]),
    ]))


def concentration(blocks):
    positive = sorted((b for b in blocks if b["direct"] > 0),
                      key=lambda b: (-b["direct"], b["number"]))
    if not positive:
        print("No positive block remainder to rank.")
        return
    total = sum(b["direct"] for b in positive)
    largest = positive[0]
    print(f"Largest positive block remainder: {eth(largest['direct'])} ETH at block {largest['number']}")
    for count in sorted({min(k, len(positive)) for k in (1, 5, 10)}):
        top = sum(b["direct"] for b in positive[:count])
        print(f"Top {count}: {pct(ratio(top, total))} of positive block remainders")
    cumulative = 0
    for count, block in enumerate(positive, start=1):
        cumulative += block["direct"]
        if 2 * cumulative >= total:
            print(f"Blocks needed for half of positive block remainders: {count} of {len(blocks)} measured")
            break


def report(rows, draws, seed, local_labels):
    blocks = [row for row in rows if row["status"] == "ok"]
    missing = [row for row in rows if row["status"] == "missing"]
    print(f"Blocks {rows[0]['number']}..{rows[-1]['number']} inclusive: {len(rows)} heights, "
          f"{len(blocks)} measured, {len(missing)} missing")
    for row in missing:
        print(f"  Missing {row['number']}: {row['error']}")
    if not blocks:
        print("No measured blocks.")
        return

    fees = "execution and blob fees" if "blob_burned" in blocks[0] else "execution fees only"
    print(f"Amounts in ETH (% of the three amounts). Burn includes {fees}.")
    print("Direct = net balance remainder per block. Recipient income = priority + direct.")
    print(f"95% percentile bootstrap: {draws} independent whole-block resamples per group, seed {seed}.")
    header = ("group\tblocks\tburned\tpriority\tdirect\tdirect/income\t95% interval"
              "\tblock share Q1/median/Q3\tblocks with positive income")
    print(header)
    print_group("All measured blocks", blocks, draws, seed)
    for key, title in (("label", "extraData text"), ("recipient", "Fee recipient")):
        groups = defaultdict(list)
        for block in blocks:
            groups[block[key]].append(block)
        print(f"\n{title}")
        print(header)
        for name, group in sorted(groups.items(), key=lambda item: (-len(item[1]), item[0])):
            print_group(json.dumps(name, ensure_ascii=False), group, draws, seed)

    negative = [b for b in blocks if b["direct"] < 0]
    zero = sum(b["direct"] == 0 for b in blocks)
    print(f"\nRemainders: {len(blocks) - zero - len(negative)} positive, {zero} zero, {len(negative)} negative")
    for block in negative:
        print(f"  Negative remainder at {block['number']}: {block['direct']} wei")
    concentration(blocks)

    candidates = [b for b in blocks if local_candidate(b["label"], local_labels, b["extra_data"])]
    matched = sorted({b["label"] for b in candidates})
    exact = sum(b["direct"] == 0 for b in candidates)
    print(f"Matched local-build candidate labels: {json.dumps(matched, ensure_ascii=False)}")
    print(f"Zero remainder: {exact} of {len(candidates)} matching measured blocks")
    for block in candidates:
        if block["direct"] != 0:
            print(f"  Nonzero candidate at {block['number']}: {block['direct']} wei")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording", nargs="?", type=Path, default=DEFAULT_FILE)
    parser.add_argument("--draws", type=int, default=2000, help="bootstrap replicates (default: 2000)")
    parser.add_argument("--seed", type=int, default=19, help="bootstrap random seed (default: 19)")
    parser.add_argument("--local-label", action="append", default=[], metavar="TEXT",
                        help="add an exact candidate label to the built-in client signatures, repeatable")
    args = parser.parse_args()
    if args.draws <= 0:
        parser.error("--draws must be positive")
    try:
        with args.recording.open(encoding="utf-8") as stream:
            rows = read_rows(stream)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{args.recording}: {error}\n")
    report(rows, args.draws, args.seed, set(args.local_label))


if __name__ == "__main__":
    main()
