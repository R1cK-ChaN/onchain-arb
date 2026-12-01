"""Turn a complete Forge run into the lesson's tables. All amounts are integers."""

import argparse
import re
from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
WIDTH = {"sample": 4, "gasUnits": 1, "token": 8, "idle": 8, "payout": 9, "outgoing": 8, "watch": 8, "trip": 7, "control": 3}
LINE = re.compile(r"^\s*(" + "|".join(WIDTH) + r"): 0x([0-9a-fA-F]+)\s*$")


def label(word):
    return word.to_bytes(32, "big").rstrip(b"\0").decode("ascii")


def readings(words):
    return [amount if known else None for known, amount in zip(words[::2], words[1::2])]


def difference(after, before):
    return None if before is None or after is None else after - before


def percent(credit, asked):
    if not asked:
        return "—"
    scaled, remainder = divmod(abs(credit) * 10_000, asked)
    if remainder and scaled == 0:
        return "-0.01% < change < 0%" if credit < 0 else "<0.01%"
    if remainder and scaled == 10_000:
        return "<-100%" if credit < 0 else ">100%"
    sign = "-" if credit < 0 else ""
    return f"{sign}{scaled // 100}.{scaled % 100:02d}%".replace(".00%", "%")


@dataclass
class Leg:
    status: str
    asked: int
    before: int
    after: int

    @classmethod
    def decode(cls, words):
        return cls(label(words[0]), *words[1:])

    def received(self):
        if self.status in ("ok", "zero-credit", "decrease"):
            return percent(self.after - self.before, self.asked)
        return self.status or "—"


@dataclass
class Payout:
    ceiling: int
    largest: int
    sample: int
    failure: str
    uncredited: int
    leg: Leg

    @property
    def outcome(self):
        if self.largest:
            return "top" if self.largest == self.ceiling else "below"
        if self.failure == "empty-domain":
            return "untried"
        if self.failure == "unreadable":
            return "unreadable"
        return "no-credit"

    def bound(self):
        if self.outcome == "untried":
            return "untried (empty-domain)"
        if self.outcome == "unreadable":
            return "unknown (unreadable at one unit)"
        if self.outcome == "no-credit":
            return f"none ({self.failure})"
        return f"{self.largest} ({self.failure or 'top'})"


@dataclass
class Trip:
    size: int
    route: int
    stage: str
    asked: int
    status: str
    usable: int
    back: int

    @property
    def net(self):
        return self.back - self.size


@dataclass
class Case:
    token: str
    sushi_first: bool
    cheap_weth: int
    cheap_token: int
    dear_weth: int
    dear_token: int
    input: int
    predicted: int
    idle: list = field(default_factory=list)
    payouts: list = field(default_factory=list)
    outgoing: dict = field(default_factory=dict)
    watch: tuple = ()
    trips: list = field(default_factory=list)

    def best(self, route):
        completed = [trip for trip in self.trips if trip.route == route and trip.status == "ok"]
        return max(completed, key=lambda trip: (trip.net, -trip.size), default=None)

    def fixed_share_bound(self, route):
        measured = [
            Fraction(trip.usable, trip.asked)
            for trip in self.trips
            if trip.route == route and trip.asked and trip.stage == "sell"
        ]
        if not measured:
            return None
        price = Fraction(997**2 * self.cheap_token * self.dear_weth, 1000**2 * self.cheap_weth * self.dear_token)
        return price * max(measured)

    def validate(self):
        if len(self.payouts) != 2 or len(self.idle) != 4:
            raise ValueError(f"incomplete pool readings for {self.token}")
        funded = any(payout.sample for payout in self.payouts)
        if set(self.outgoing) != ({0, 1, 2} if funded else set()) or bool(self.watch) != funded:
            raise ValueError(f"incomplete wallet readings for {self.token}")
        upper = self.dear_weth - 1
        expected = {1 << exponent for exponent in range(upper.bit_length())}
        expected.update((upper, self.input))
        largest = self.payouts[0].largest
        if largest:
            def cost(tokens):
                return -(-1000 * self.cheap_weth * tokens // (997 * (self.cheap_token - tokens)))

            expected.add(cost(largest))
            if largest + 1 < self.cheap_token:
                boundary = cost(largest + 1)
                expected.update((boundary - 1, boundary))
        expected = {size for size in expected if 0 < size <= upper}
        sizes = [{trip.size for trip in self.trips if trip.route == route} for route in (0, 1)]
        if any(actual != expected for actual in sizes):
            raise ValueError(f"incomplete size sweep for {self.token}")
        if sum(map(len, sizes)) != len(self.trips):
            raise ValueError(f"duplicate or unknown route for {self.token}")


def parse(lines):
    cases = []
    header = control = gas_units = None
    passed = set()
    for line in lines:
        for name in ("test_CensusSample()", "test_USDCControl()"):
            if line.lstrip().startswith(f"[PASS] {name}"):
                passed.add(name)
        match = LINE.fullmatch(line)
        if not match:
            continue
        key, encoded = match.groups()
        if len(encoded) != 64 * WIDTH[key]:
            raise ValueError(f"invalid {key} record")
        words = [int(encoded[pos:pos + 64], 16) for pos in range(0, len(encoded), 64)]
        if key == "control":
            control = words
        elif key == "sample":
            header = words
        elif key == "gasUnits":
            gas_units = words[0]
        elif key == "token":
            cases.append(Case(f"0x{words[0]:040x}", bool(words[1]), *words[2:]))
        elif key == "idle":
            cases[-1].idle = readings(words)
        elif key == "payout":
            cases[-1].payouts.append(Payout(*words[:3], label(words[3]), words[4], Leg.decode(words[5:])))
        elif key == "outgoing":
            cases[-1].outgoing[words[0]] = Leg.decode(words[1:5]), label(words[5])
        elif key == "watch":
            before, after = readings(words[1:5])
            peer_after = readings(words[6:])[0]
            cases[-1].watch = bool(words[0]), difference(after, before), difference(peer_after, after)
        elif key == "trip":
            cases[-1].trips.append(Trip(*words[:2], label(words[2]), words[3], label(words[4]), *words[5:]))
    if (len(passed) != 2 or not control or not header or header[0] != control[0] or control[2] <= control[1]
            or len(cases) != header[3] or len({case.token for case in cases}) != len(cases)):
        raise ValueError("need both passing fork tests and a complete, distinct census sample")
    for case in cases:
        case.validate()
    return [*header, gas_units], control, cases


def signed(value):
    if value is None:
        return "—"
    return f"{value:+d}" if value else "0"


def table(headers, rows):
    yield "| " + " | ".join(headers) + " |"
    yield "|" + "---|" * len(headers)
    for row in rows:
        yield "| " + " | ".join(map(str, row)) + " |"


def pool_rows(cases):
    for index, case in enumerate(cases, 1):
        before_cheap, before_dear, after_cheap, after_dear = case.idle
        gaps = difference(before_cheap, case.cheap_token), difference(before_dear, case.dear_token)
        drift = difference(after_cheap, before_cheap), difference(after_dear, before_dear)
        yield (index, f"`{case.token}`", "Sushi" if case.sushi_first else "Uni",
               " / ".join(map(signed, gaps)), " / ".join(map(signed, drift)),
               *(payout.bound() for payout in case.payouts))


def direction_rows(cases):
    for index, case in enumerate(cases, 1):
        if not case.watch:
            if any(payout.uncredited for payout in case.payouts):
                yield (index, *[payout.leg.received() for payout in case.payouts], "—", "—", "—", "—", "—")
            continue
        cheap_source, during_buy, during_peer = case.watch
        seed = case.payouts[0 if cheap_source else 1].leg
        wallet = seed.after - seed.before

        def outgoing(target):
            leg, sale = case.outgoing[target]
            result = f"{leg.received()} / {sale}" if target != 2 else leg.received()
            return result if leg.asked == wallet else f"{result} @ {leg.asked}"

        yield (index, *[payout.leg.received() for payout in case.payouts], "C" if cheap_source else "D",
               outgoing(0), outgoing(1), outgoing(2), f"{signed(during_buy)} / {signed(during_peer)}")


def route_rows(cases):
    for index, case in enumerate(cases, 1):
        cells = []
        for route in (0, 1):
            attempts = [trip for trip in case.trips if trip.route == route]
            count = sum(trip.status == "ok" for trip in attempts)
            best = case.best(route)
            cells += [f"{count}/{len(attempts)}", f"{signed(best.net)} @ {best.size}" if best else "—"]
        yield index, *cells


def receipt_class(leg, missing):
    if leg is None or not leg.status:
        return missing
    if leg.status not in ("ok", "zero-credit", "decrease"):
        return "unreadable" if leg.status == "unreadable" else "failed"
    credit = leg.after - leg.before
    if credit == leg.asked:
        return "full"
    if credit <= 0:
        return "zero" if credit == 0 else "fell"
    return "short" if credit < leg.asked else "extra"


def receipt_rows(cases):
    classes = ("full", "short", "extra", "zero", "fell", "failed", "unreadable", "unfunded", "untried")
    directions = ("C → buyer", "D → buyer", "Buyer → C", "Buyer → D", "Buyer → peer")
    for column, name in enumerate(directions):
        counts = Counter()
        for case in cases:
            if column < 2:
                payout = case.payouts[column]
                missing = payout.outcome if payout.outcome in ("untried", "unreadable") else "failed"
                counts[receipt_class(payout.leg, missing)] += 1
            else:
                leg, _ = case.outgoing.get(column - 2, (None, None))
                counts[receipt_class(leg, "unfunded")] += 1
        yield name, *(counts[kind] for kind in classes)


def render(header, control, cases):
    block, _, base_fee, _, gas_units = header
    groups = Counter(tuple(bool(payout.largest) for payout in case.payouts) for case in cases
                     if all(payout.outcome not in ("untried", "unreadable") for payout in case.payouts))
    unresolved = len(cases) - sum(groups.values())
    outcomes = Counter("gain" if trip.net > 0 else "even" if trip.net == 0 else "loss"
                       for case in cases for trip in case.trips if trip.status == "ok")
    attempts = sum(len(case.trips) for case in cases)
    gains = sum(any(trip.status == "ok" and trip.net > 0 for trip in case.trips) for case in cases)
    gas_result = "Census gas units were not recorded for this sample."
    if gas_units is not None:
        gas = base_fee * gas_units
        clears_gas = sum(any(trip.status == "ok" and trip.net > gas for trip in case.trips) for case in cases)
        gas_result = f"{clears_gas} cleared the census gas allowance of {gas} wei at this block."
    funded = [case for case in cases if case.watch]
    readable = sum(None not in case.idle for case in cases)
    mismatch = sum(any(value is not None and value != reserve for value, reserve in
                       zip(case.idle[:2], (case.cheap_token, case.dear_token))) for case in cases)
    drift = sum(any(difference(after, before) not in (None, 0) for before, after in
                    zip(case.idle[:2], case.idle[2:])) for case in cases)
    payouts = Counter(payout.outcome for case in cases for payout in case.payouts)
    census_gains = sum(any(trip.size == case.input and trip.status == "ok" and trip.net > 0
                           for trip in case.trips) for case in cases)
    lines = [
        f"## Observed at block {block}", "",
        f"The {len(cases)} rows follow the saved census order. C is the cheaper pool. D is the other pool.",
        "All token amounts are in each token's smallest unit. All WETH amounts are in wei.", "",
        f"- The search observed buyer credits from both pools for {groups[True, True]} tokens, "
        f"only from C for {groups[True, False]}, only from D for {groups[False, True]}, "
        f"and from neither for {groups[False, False]}."
        + (f" For {unresolved}, at least one pool was untried or unreadable." if unresolved else ""),
        f"- {payouts['top']} pools paid at the search ceiling. For {payouts['below']}, the largest request "
        "observed to credit the buyer was below the ceiling. "
        f"{payouts['no-credit']} had no observed credit at the tested sizes."
        + (f" {payouts['untried']} had no positive size to try and {payouts['unreadable']} had an unreadable "
           "one-unit result." if unresolved else ""),
        f"- For {readable} of {len(cases)} tokens all pool balances were readable. {mismatch} tokens showed a reserve "
        f"mismatch and {drift} showed a balance change in the empty local step.",
        f"- Of {len(funded)} funded wallets, {sum(case.outgoing[0][1] == 'ok' for case in funded)} sold to C, "
        f"{sum(case.outgoing[1][1] == 'ok' for case in funded)} sold to D, and "
        f"{sum(case.outgoing[2][0].status == 'ok' for case in funded)} delivered tokens to the peer.",
        f"- At the original input, {census_gains} tokens gained. Across {attempts:,} route and input combinations, "
        f"{outcomes['gain']} gained, {outcomes['even']} broke even, "
        f"and {outcomes['loss']} completed at a loss. {gains} tokens had a gain before gas. {gas_result}",
        f"- In the USDC control, both routes returned {control[2]} wei from {control[1]} wei.", "",
        "### Where the tokens arrived", "",
        "Each column counts tokens. A failed call returned no accepted transfer. An unfunded wallet had no "
        "tokens to send. A zero means a successful call left the recipient's balance unchanged. "
        "Untried means the search ceiling was zero.", "",
    ]
    lines.extend(table(["Direction", "Full", "Short", "Extra", "Zero", "Fell", "Failed", "Unreadable", "Unfunded", "Untried"],
                       receipt_rows(cases)))
    lines += ["", "### Pool inventory and largest payout", "",
        "Gaps are balance minus reserve before any trade. Idle changes are from the empty local step. "
        "Both columns give C / D. `top` reached the search ceiling. Any other label beside a positive amount "
        "is the result at one more raw unit. For `none`, the label is the result at one unit. "
        "A dash marks an unreadable balance.", "",
    ]
    lines.extend(table(["#", "Token", "C", "Reserve gap C / D", "Idle C / D", "Largest C", "Largest D"], pool_rows(cases)))
    lines += ["", "### Receipts and sales", "",
              "Percentages are the change in the recipient's balance divided by the amount requested, "
              "truncated toward zero to two decimal places. Inequality signs distinguish a tiny change from zero "
              "and a small excess from exactly 100%. The two sell columns give the transfer share and sale outcome. "
              "An `@` marks the smaller raw amount used when the full wallet failed. The watch column shows the change "
              "at the untouched pool during the funding buy and across the selected peer transfer attempt. "
              "A dash marks a missing measurement. This table includes tokens with a measured buyer receipt, "
              "including zero or a decrease.", ""]
    lines.extend(table(["#", "C → buyer", "D → buyer", "Funding pool", "Buyer → C / sell", "Buyer → D / sell",
                        "Buyer → peer", "Untouched pool, buy / peer"], direction_rows(cases)))
    lines += ["", "### Round trips by input size", "",
              "Each count gives completed / tried. Best is the largest signed WETH change before gas, followed by "
              "its input. A dash means the route never returned WETH.", ""]
    lines.extend(table(["#", "Direct", "Best wei @ input", "Via buyer", "Best wei @ input"], route_rows(cases)))
    bound_rows = []
    for route in (0, 1):
        below = [str(index) for index, case in enumerate(cases, 1)
                 if (bound := case.fixed_share_bound(route)) is not None and bound <= 1]
        bound_rows.append(", ".join(below) or "none")
    lines += ["", f"The fixed-share upper bound is at most one on direct rows {bound_rows[0]} "
              f"and via-buyer rows {bound_rows[1]}. Its assumptions are in **Reading the result**."]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", nargs="?", type=Path)
    parser.add_argument("--offline", action="store_true", help="read the saved run from the published block")
    parser.add_argument("--check", action="store_true", help="compare the generated tables with the published README")
    args = parser.parse_args()
    log = args.log or (DATA / "online/26527825/fork.log" if args.offline else DATA / "fork.log")
    with log.open() as stream:
        text = render(*parse(stream))
    if args.check:
        if text not in (DATA.parent / "README.md").read_text():
            raise SystemExit("published tables differ from the fork log")
        print("Published tables match the complete fork run.")
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
