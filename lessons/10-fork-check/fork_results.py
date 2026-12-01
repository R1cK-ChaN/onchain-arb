"""Read the two LongTailTest runs and compare the measurements in the lesson."""

from collections import Counter
import re


CANDIDATE_TEST = "test_Candidates_RoundTripsFromTheCensus()"
CONTROL_TEST = "test_PlainToken_ProbeReturnsExactlyThePrediction()"
GROUPS = {
    "as predicted": "as predicted",
    "other gain": "a gain, but not the predicted one",
    "break even": "break even",
    "loss": "a loss",
    "buy reverts": "buy reverts",
    "sell reverts": "sell reverts",
}
TRANSFER_ERROR = "UniswapV2: TRANSFER_FAILED"
FORWARD_ERROR = "token would not move on to the second pool"
REFLECTION_ERROR = "Amount must be less than total reflections"
OVERFLOW_ERROR = "UniswapV2: OVERFLOW"
ZERO_OUTPUT_ERROR = "UniswapV2: INSUFFICIENT_OUTPUT_AMOUNT"
FLOKI = "0xb1f4b66104353ec63d8d59d3da42c0b4fb06e7f3"
SHORT_INPUT_TOKEN = "0xe253a8c7ace13be372f3934addec95faf61aa5ef"


def units(value, places=18):
    """Parse Forge's fixed-point display without losing a wei."""
    if not re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]{1," + str(places) + r"})?", value):
        raise ValueError(f"invalid decimal amount {value!r}")
    whole, _, fraction = value.lstrip("+-").partition(".")
    n = int(whole) * 10**places + int(fraction.ljust(places, "0"))
    return -n if value.startswith("-") else n


def named(logs, name):
    prefix = name + ": "
    matches = [line[len(prefix):] for line in logs if line.startswith(prefix)]
    if len(matches) != 1:
        raise ValueError(f"expected one log for {name!r}, found {len(matches)}")
    return matches[0]


def candidate_row(line, token, amount, quote):
    fields = line.split(" | ")
    if not (6 <= len(fields) <= 8 and fields[0].lower() == token and units(fields[4]) == quote):
        raise ValueError(f"candidate and logged row disagree for {token}")
    _, held, route, outcome, _, result, *shares = fields
    if route not in ("direct", "via probe") or outcome not in GROUPS:
        raise ValueError(f"invalid route or outcome for {token}")
    row = dict(input_wei=amount, quoted_wei=quote, first_pool_share=held, route=route, outcome=outcome)
    if outcome == "buy reverts":
        if route != "via probe" or shares not in ([], ["a small buy works"]):
            raise ValueError(f"invalid buy retry record for {token}")
        row.update(reason=result, small_buy_worked=bool(shares))
    elif outcome == "sell reverts":
        if len(shares) != 1:
            raise ValueError(f"missing sell arrival share for {token}")
        row.update(reason=result, arrival_share=shares[0])
    else:
        if len(shares) != 2:
            raise ValueError(f"missing transfer shares for {token}")
        change = units(result)
        if change < 0:
            kind = "loss"
        elif change == 0:
            kind = "break even"
        else:
            kind = "as predicted" if change == quote else "other gain"
        if outcome != kind or amount + change < 0:
            raise ValueError(f"inconsistent measured WETH change for {token}")
        row.update(change_wei=change, arrival_share=shares[0], excess_share=shares[1])
    return row


def parse_forge(output, candidates):
    """Check the block, ordered census inputs, per-token logs and Forge totals."""
    tests = output["test/LongTail.t.sol:LongTailTest"]["test_results"]
    block = candidates["block"]
    for name in (CANDIDATE_TEST, CONTROL_TEST):
        result = tests[name]
        if result["status"] != "Success":
            raise ValueError(f"Forge failed {name}: {result.get('reason')}")
        if int(named(result["decoded_logs"], "fork block")) != block:
            raise ValueError(f"wrong fork block in {name}")

    control = tests[CONTROL_TEST]["decoded_logs"]
    logs = tests[CANDIDATE_TEST]["decoded_logs"]
    lines = [line for line in logs if re.match(r"^0x[0-9a-fA-F]{40} \|", line)]
    tokens = [token.lower() for token in candidates["tokens"]]
    rows = {}
    if len(tokens) != len(set(tokens)) or int(named(logs, "candidates")) != len(tokens):
        raise ValueError("duplicate or missing census candidates")
    for token, amount, quote, line in zip(tokens, candidates["inputs"], candidates["predicted"], lines, strict=True):
        rows[token] = candidate_row(line, token, int(amount), int(quote))

    groups = {}
    for key, label in GROUPS.items():
        members = [row for row in rows.values() if row["outcome"] == key]
        prediction = sum(row["quoted_wei"] for row in members)
        match = re.fullmatch(r"([0-9]+), predicted ([0-9.]+) WETH", named(logs, label))
        if not match or (int(match[1]), units(match[2])) != (len(members), prediction):
            raise ValueError(f"Forge subtotal disagrees with rows for {key}")
        changes = [row["change_wei"] for row in members if "change_wei" in row]
        groups[key] = dict(count=len(members), quoted_wei=prediction, change_wei=sum(changes) if changes else None)

    changes = [row["change_wei"] for row in rows.values() if "change_wei" in row]
    gains = sum(n for n in changes if n > 0)
    losses = -sum(n for n in changes if n < 0)
    small_buys = sum(row.get("small_buy_worked", False) for row in rows.values())
    if (gains != units(named(logs, "WETH actually gained, all candidates"))
            or losses != units(named(logs, "WETH actually lost, all candidates"))
            or small_buys != int(named(logs, "buy reverts, but a buy 1000 times smaller goes through"))):
        raise ValueError("Forge WETH or small-buy totals disagree with the token rows")
    return {
        "block": block, "rows": rows, "groups": groups, "net_wei": gains - losses,
        "total_quote_wei": sum(group["quoted_wei"] for group in groups.values()),
        "control_input_wei": int(named(control, "USDC control input (wei)")),
        # This test asserts that the realized profit is exactly the quote before emitting it.
        "control_profit_wei": units(named(control, "USDC control: predicted and actual profit (WETH)")),
        "usdc_per_weth_micro": units(named(logs, "1 WETH in USDC at the Uniswap price"), 6),
    }


def compare_published(runs, allowances):
    """Compare the supplied runs, keyed by block and (for 26503367) search revision."""
    report = {}

    def check(label, published, observed):
        report[label] = {"published": published, "observed": observed}

    for key, run in runs.items():
        block = int(key.split("-")[0])
        if run["block"] != block:
            raise ValueError(f"run {key} contains block {run['block']}")
        rows = run["rows"]
        groups = run["groups"]
        gains = [row for row in rows.values() if row.get("change_wei", 0) > 0]
        buy_failures = [row for row in rows.values() if row["outcome"] == "buy reverts"]
        errors = Counter(row["reason"] for row in buy_failures)
        if key in ("26499575", "26527251"):
            prefix = key + " "
            check(prefix + "matched reserve quotes", 28 if key == "26499575" else 29, len(rows))
            check(prefix + "gaining candidates", 0, len(gains))
            check(prefix + "full-size buy failures after retry", 21, len(buy_failures))
            check(prefix + "full-size transfer failures", 16, errors[TRANSFER_ERROR])
            check(prefix + "smaller buy attempts", 21, len(buy_failures))
            check(prefix + "smaller buys completed", int(key == "26499575"),
                  sum(row["small_buy_worked"] for row in buy_failures))

        if key == "26527251":
            check(prefix + "USDC control input (wei)", 4_406_750_204_680_007_518, run["control_input_wei"])
            check(prefix + "USDC control quoted and realized gain (wei)", 320_953_710_553_343_641,
                  run["control_profit_wei"])
            expected = {
                "as predicted": (0, 0, None), "other gain": (0, 0, None), "break even": (0, 0, None),
                "loss": (6, 2_666_747_665_033_075, -682_714_027_822_631),
                "buy reverts": (21, 2_316_513_046_721_232_771, None),
                "sell reverts": (2, 120_121_516_497_856_799, None),
            }
            for outcome, values in expected.items():
                for field, published in zip(("count", "quoted_wei", "change_wei"), values):
                    check(prefix + outcome + " " + field, published, groups[outcome][field])
            check(prefix + "all quoted gains (wei)", 2_439_301_310_884_122_645, run["total_quote_wei"])
            check(prefix + "net WETH (wei)", -682_714_027_822_631, run["net_wei"])
            # Absolute net WETH change at the pinned price, rounded to the nearest USDC cent.
            numerator = -run["net_wei"] * run["usdc_per_weth_micro"]
            check(prefix + "loss (USDC cents)", 113, (numerator + 5 * 10**21) // 10**22)
            completed = [r for r in rows.values() if "change_wei" in r]
            check(prefix + "completed round trips", 6, len(completed))
            check(prefix + "completed via direct route", 6, sum(r["route"] == "direct" for r in completed))
            check(prefix + "direct buy failures", 21, sum(r["route"] == "via probe" for r in rows.values()))
            check(prefix + "forward failures", 4, errors[FORWARD_ERROR])
            check(prefix + "reflection failures", 1, errors[REFLECTION_ERROR])
            floki = rows.get(FLOKI, {})
            check(prefix + "FLOKI final reason", REFLECTION_ERROR, floki.get("reason"))
            check(prefix + "FLOKI first pool balance share", "unavailable", floki.get("first_pool_share"))
            sells = [r for r in rows.values() if r["outcome"] == "sell reverts"]
            check(prefix + "sell failures with direct buy and no retry", 2, sum(r["route"] == "direct" for r in sells))
            check(prefix + "sell overflow failures", 1, sum(r["reason"] == OVERFLOW_ERROR for r in sells))
            check(prefix + "sell insufficient output arrival shares", ["0.00%"],
                  [r["arrival_share"] for r in sells if r["reason"] == ZERO_OUTPUT_ERROR])
            short = rows.get(SHORT_INPUT_TOKEN, {})
            for field, value in (("input_wei", 55), ("change_wei", -34), ("arrival_share", "214.78%"),
                                 ("excess_share", "90.00%")):
                check(prefix + SHORT_INPUT_TOKEN + " " + field, value, short.get(field))
            back = short["input_wei"] + short["change_wei"] if "change_wei" in short else None
            check(prefix + SHORT_INPUT_TOKEN + " WETH returned (wei)", 21, back)
            check(prefix + "figure (buy reverts, sell reverts, losses, break even, gains)", [21, 2, 6, 0, 0],
                  [len(buy_failures), len(sells), groups["loss"]["count"], groups["break even"]["count"], len(gains)])

        if key == "26503367-old":
            check(key + " candidates", 36, len(rows))
            check(key + " gains", 3, len(gains))
            allowance = allowances[key]
            check(key + " census gas allowance (wei)", 7_784_352_059_135, allowance)
            check(key + " gains above gas allowance", 1, sum(r["change_wei"] > allowance for r in gains))
            smaller = [r for r in gains if r["change_wei"] <= allowance]
            check(key + " other gains", 2, len(smaller))
            check(key + " other gains with 100.00% arrival and 85.00% excess", 1,
                  sum((r["arrival_share"], r["excess_share"]) == ("100.00%", "85.00%") for r in smaller))

        if key.startswith("26503367-"):
            old = key == "26503367-old"
            check(key + " all quoted gains (wei)", 2_443_671_513_009_286_577 if old else 2_443_671_513_009_287_195,
                  run["total_quote_wei"])
            check(key + " net loss (wei)", 659_645_878_371_539 if old else 659_645_878_371_535, -run["net_wei"])

    if {"26527251", "26503367-old"} <= runs.keys():
        overlap = runs["26527251"]["rows"].keys() & runs["26503367-old"]["rows"].keys()
        check("26527251 tokens also present at 26503367", 28, len(overlap))
    if {"26503367-old", "26503367-new"} <= runs.keys():
        before, after = (runs[key]["rows"] for key in ("26503367-old", "26503367-new"))
        shared = before.keys() & after.keys()
        check("26503367 tokens in both input sets", 36, len(shared))
        check("26503367 tokens only in one set", 0, len(before.keys() ^ after.keys()))
        paired = [(before[token], after[token]) for token in sorted(shared)]
        check("26503367 changed inputs", 35, sum(a["input_wei"] != b["input_wei"] for a, b in paired))
        repriced = [(a, b) for a, b in paired if a["quoted_wei"] != b["quoted_wei"]]
        check("26503367 changes in quotes (wei)", [94, 524],
              sorted(b["quoted_wei"] - a["quoted_wei"] for a, b in repriced))
        check("26503367 changed quotes with both buys reverted", 2,
              sum(a["outcome"] == b["outcome"] == "buy reverts" for a, b in repriced))
        check("26503367 unchanged outcome categories", 36, sum(a["outcome"] == b["outcome"] for a, b in paired))
        changes = sorted(b["change_wei"] - a["change_wei"] for a, b in paired
                         if a["outcome"] == b["outcome"] == "loss" and a["change_wei"] != b["change_wei"])
        check("26503367 reductions in losing trades (wei)", [1, 1, 1, 1], changes)
    return report
