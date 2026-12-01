"""Compare a rebuilt 500-block recording with the published tables, text and SVG."""

import argparse
import csv
import sys
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
from itertools import accumulate
from pathlib import Path

from figures import FIRST_BLOCK, LAST_BLOCK, direct_share
from recording import read_rows
from summarize import eth, local_candidate, pct, ratio, statistics

LESSON = Path(__file__).resolve().parent
DRAWS, SEED = 2000, 19
BUILDER_PLUS = "Builder+ www.btcs.com/builder"
FEES = ("burned", "priority", "direct")


def published_table(markdown, first_column):
    """Read the cells directly from the English observation."""
    header = markdown.index("\n| " + first_column + " |")
    table = markdown[header + 1:].split("\n\n", 1)[0]
    return [[cell.strip().strip("`") for cell in line.strip("|").split("|")]
            for line in table.splitlines()[2:]]


def compare_recording(data, markdown):
    blocks = read_rows(data.splitlines())
    if blocks[0]["number"] != FIRST_BLOCK or blocks[-1]["number"] != LAST_BLOCK:
        raise ValueError(f"comparison requires blocks {FIRST_BLOCK}–{LAST_BLOCK} inclusive")
    for block in blocks:
        if block["status"] != "ok" or "blob_burned" not in block:
            raise ValueError(f"missing complete measurement at block {block['number']}")

    checks = []

    def check(field, published, rebuilt):
        checks.append((field, str(published), str(rebuilt)))

    stats = statistics(blocks, DRAWS, SEED)
    low, high, kept = stats["bootstrap"]
    q1, median, q3 = stats["quartiles"]
    check("JSONL SHA-256", "ff094294a848cc368693c13df8f3c115578dc6f97c07b08ef6f0d0337a95569e",
          sha256(data).hexdigest())
    for end, block, height, stamp in (("first", blocks[0], FIRST_BLOCK, "2026-11-30 10:53:35"),
                                      ("last", blocks[-1], LAST_BLOCK, "2026-11-30 12:33:35")):
        check(end + " height", height, block["number"])
        time = datetime.fromtimestamp(block["timestamp"], timezone.utc)
        check(end + " UTC", stamp, time.strftime("%Y-%m-%d %H:%M:%S"))
    check("measured blocks", 500, len(blocks))
    check("positive-income blocks", 500, stats["defined"])
    check("retained bootstrap draws", 2000, kept)
    check("recipient income ETH", "11.234243872215434926", eth(stats["priority"] + stats["direct"]))
    check("remainder share", "41.65%", pct(stats["share"]))
    check("bootstrap low", "28.69%", pct(low))
    check("bootstrap high", "54.12%", pct(high))
    check("block share Q1", "1.41%", pct(q1))
    check("block share median", "11.70%", pct(median))
    check("block share Q3", "36.74%", pct(q3))
    combined = sum(stats[key] for key in FEES)
    three_way = published_table(markdown, "Across the 500 blocks")
    for key, (_, amount, share) in zip(FEES, three_way):
        check(key + " ETH", amount, eth(stats[key]))
        check(key + " / three amounts", share, pct(ratio(stats[key], combined)))

    labels = defaultdict(list)
    recipients = defaultdict(list)
    for block in blocks:
        labels[block["label"]].append(block)
        if block["label"] == BUILDER_PLUS:
            recipients[block["recipient"]].append(block)
    check("distinct labels", 21, len(labels))
    check("distinct recipients", 38, len({b["recipient"] for b in blocks}))
    label_table = published_table(markdown, "extraData text")
    check("labels with 10+ blocks", sorted(row[0] for row in label_table),
          sorted(name for name, group in labels.items() if len(group) >= 10))
    for name, count, burned, priority, direct, share, middle, interval in label_table:
        group = labels[name]
        group_stats = statistics(group, DRAWS, SEED)
        check(name + " / blocks", count, len(group))
        for key, expected in zip(FEES, (burned, priority, direct)):
            check(name + " / " + key + " ETH", expected, f"{Decimal(eth(group_stats[key])):.6f}")
        check(name + " / share", share, pct(group_stats["share"]))
        check(name + " / median", middle, pct(group_stats["quartiles"][1]))
        bottom, top = interval.split("–")
        check(name + " / bootstrap low", bottom, pct(group_stats["bootstrap"][0]))
        check(name + " / bootstrap high", top, pct(group_stats["bootstrap"][1]))

    address_table = published_table(markdown, "Fee recipient with the Builder+ label")
    check("Builder+ addresses", 3, len(recipients))
    check("Builder+ recipient set", sorted(row[0] for row in address_table), sorted(recipients))
    for address, count, share in address_table:
        group = recipients[address]
        remainder = sum(b["direct"] for b in group)
        income = sum(b["direct"] + b["priority"] for b in group)
        check(address + " / Builder+ blocks", count, len(group))
        check(address + " / Builder+ share", share, pct(ratio(remainder, income)))

    positive = sorted((b for b in blocks if b["direct"] > 0), key=lambda b: (-b["direct"], b["number"]))
    check("positive remainders", 450, len(positive))
    check("zero remainders", 50, sum(b["direct"] == 0 for b in blocks))
    check("negative remainders", 0, sum(b["direct"] < 0 for b in blocks))
    candidates = [b for b in blocks if local_candidate(b["label"], set(), b["extra_data"])]
    check("local-build candidates", 30, len(candidates))
    check("candidates with zero remainder", 30, sum(b["direct"] == 0 for b in candidates))

    positive_total = sum(b["direct"] for b in positive)
    cumulative = accumulate(b["direct"] for b in positive)
    halfway = next((n for n, amount in enumerate(cumulative, 1) if amount * 2 >= positive_total), None)
    check("blocks to half of positive remainders", 14, halfway)
    for count, expected in ((1, "12.10%"), (5, "32.18%"), (10, "44.15%")):
        check(f"top {count} / positive remainders", expected,
              pct(ratio(sum(b["direct"] for b in positive[:count]), positive_total)))
    for key, number, amount in (("direct", 26527992, "0.566034862996293417"),
                                ("priority", 26527647, "1.564291303162905614")):
        peak = max(blocks, key=lambda b: b[key])
        check("largest " + key + " / height", number, peak["number"])
        # The amounts and leave-one-out statements refer to these named heights.
        named = blocks[number - FIRST_BLOCK]
        check(f"block {number} / {key} ETH", amount, eth(named[key]))
        others = statistics([b for b in blocks if b["number"] != number], draws=0, seed=SEED)
        if key == "direct":
            check(f"without {number} / share", "38.57%", pct(others["share"]))
            check(f"without {number} / median", "11.67%", pct(others["quartiles"][1]))
        else:
            check(f"block {number} / remainder ETH", "0", eth(named["direct"]))
            check(f"without {number} / share", "48.39%", pct(others["share"]))

    def figure_percent(value):
        return float(pct(value).removesuffix("%"))

    svg = direct_share(first_block=blocks[0]["number"], last_block=blocks[-1]["number"],
                       window_share=figure_percent(stats["share"]),
                       interval=tuple(map(figure_percent, (low, high))),
                       quartiles=tuple(map(figure_percent, stats["quartiles"]))).encode("utf-8")
    expected_svg = (LESSON / "figures/direct-share.svg").read_bytes()
    check("direct-share.svg SHA-256", sha256(expected_svg).hexdigest(), sha256(svg).hexdigest())
    return checks, svg


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path)
    parser.add_argument("--figure", required=True, type=Path, help="destination for the recomputed SVG")
    args = parser.parse_args()
    if args.figure.resolve() in (args.recording.resolve(), (LESSON / "figures/direct-share.svg").resolve()):
        parser.error("choose a figure output separate from the recording and published SVG")
    try:
        observed = (LESSON / "README.md").read_text(encoding="utf-8").split("\n## Observed ", 1)[1]
        checks, svg = compare_recording(args.recording.read_bytes(), observed)
        args.figure.write_bytes(svg)
    except (OSError, ValueError) as error:
        parser.exit(2, f"comparison failed: {error}\n")

    out = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    out.writerow(("field", "published", "rebuilt", "status"))
    for field, expected, actual in checks:
        out.writerow((field, expected, actual, "match" if expected == actual else "mismatch"))
    return int(any(expected != actual for _, expected, actual in checks))


if __name__ == "__main__":
    sys.exit(main())
