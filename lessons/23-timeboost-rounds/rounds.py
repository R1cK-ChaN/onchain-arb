#!/usr/bin/env python3
"""Read the Arbitrum One Timeboost auction. See PF-86 through PF-90."""

import argparse
import hashlib
import json
import sys
import time
import urllib.error
import urllib.request
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from tempfile import NamedTemporaryFile


AUCTION = "0x5fcb496a31b7ae91e7c9078ec662bd7a55cd3079"
WETH = "0x82af49447d8a07e3bd95bd0d56f35241523fbab1"
MULTICALL3 = "0xca11bde05977b3631167028862be2a173976ca11"
RPC_URL = "https://arb1.arbitrum.io/rpc"
STATE_URL = "https://arbitrum.gateway.tenderly.co"
DATA = Path(__file__).resolve().parent / "data"
WINDOWS = {
    "2026-11-30": (528690975, 528801271, 9),
    "2026-09-22": (507605739, 507945587, 24),
    "2026-03-01": (437024755, 437054251, 2),
    "2026-01-18": (422470807, 422816395, 24),
}
CHUNK = 10000
RESOLVED = "0x7f5bdabbd27a8fc572781b177055488d7c6729a2bade4f57da9d200f31c15d47"
CONTROLLER = "0xb59adc820ca642dad493a0a6e0bdf979dcae037dea114b70d5c66b1c0b791c4b"
TIMING = "0x982cfb73783b8c64455c76cdeb1351467c4f1e6b3615fec07df232c1b46ffd47"
GETTERS = (
    (AUCTION, "roundTimingInfo()", "0152682d"),
    (AUCTION, "reservePrice()", "db2e1eed"),
    (AUCTION, "minReservePrice()", "83af0a1f"),
    (AUCTION, "biddingToken()", "639d7566"),
    (AUCTION, "resolvedRounds()", "0d253fbe"),
    (WETH, "decimals()", "313ce567"),
)


def word(value):
    return f"{value:064x}"


def words(encoded, count):
    if not encoded.startswith("0x") or len(encoded) != 2 + 64 * count:
        raise ValueError(f"expected {count} ABI words")
    return tuple(int(encoded[pos:pos + 64], 16) for pos in range(2, len(encoded), 64))


def getter_calldata():
    """PF-22. All six calls have four bytes of calldata and must succeed."""
    offsets, elements = [], []
    for index, (target, _, selector) in enumerate(GETTERS):
        offsets.append(word(32 * len(GETTERS) + 160 * index))
        elements.append(word(int(target, 16)) + word(0) + word(96) + word(4) + selector.ljust(64, "0"))
    return "0x82ad56cb" + word(32) + word(len(GETTERS)) + "".join(offsets + elements)


@dataclass(frozen=True)
class Settings:
    offset: int
    duration: int
    reserve: int
    min_reserve: int
    resolved_rounds: tuple[int, int]


def decode_settings(encoded):
    raw = bytes.fromhex(encoded.removeprefix("0x"))

    def number(pos):
        if pos < 0 or pos + 32 > len(raw):
            raise ValueError("incomplete Multicall3 result")
        return int.from_bytes(raw[pos:pos + 32], "big")

    sizes = (4, 1, 1, 1, 4, 1)
    if number(0) != 32 or number(32) != len(sizes):
        raise ValueError("unexpected Multicall3 result")
    values = []
    for index, size in enumerate(sizes):
        item = 64 + number(64 + index * 32)
        payload = item + number(item + 32)
        if number(item) != 1 or number(payload) != size * 32:
            raise ValueError(f"invalid result for {GETTERS[index][1]}")
        values.append([number(payload + 32 * (pos + 1)) for pos in range(size)])
    timing, (reserve,), (minimum,), (token,), resolved, (decimals,) = values
    if token != int(WETH, 16) or decimals != 18 or timing[1] == 0:
        raise ValueError("unexpected bidding token, decimals or round duration")
    offset = int.from_bytes(timing[0].to_bytes(32, "big"), "big", signed=True)
    return Settings(offset, timing[1], reserve, minimum, (resolved[1], resolved[3]))


def check_reply(payload, reply):
    method = payload["method"]
    reply_id = reply.get("id") if isinstance(reply, dict) else None
    if type(reply_id) is not int or reply_id != payload["id"]:
        raise ValueError(f"{method}: response ID does not match request")
    if reply.get("jsonrpc") != "2.0" or ("result" in reply) == ("error" in reply):
        raise ValueError(f"{method}: invalid JSON-RPC response")


def rpc(payload, url):
    method = payload["method"]
    body = json.dumps(payload).encode()
    request = urllib.request.Request(
        url, body, {"Content-Type": "application/json", "User-Agent": "onchain-arb-lesson-23"}
    )
    for attempt in range(5):
        delay = 2 ** (attempt + 1)
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                reply = json.load(response)
            check_reply(payload, reply)
            if "error" not in reply:
                return reply
            error = reply["error"]
            message = str(error).lower()
            limited = error.get("code") == 429 or "rate limit" in message or "too many requests" in message
            if not limited:
                raise ValueError(f"{method}: {error}")
            reason = str(error)
        except urllib.error.HTTPError as error:
            if error.code not in (429, 502, 503, 504):
                raise
            retry_after = error.headers.get("Retry-After", "")
            if retry_after.isdecimal():
                delay = max(delay, int(retry_after))
            elif retry_after:
                try:
                    retry_at = parsedate_to_datetime(retry_after).timestamp()
                except (ValueError, TypeError, OverflowError):
                    pass
                else:
                    delay = max(delay, retry_at - time.time())
            reason = f"HTTP {error.code}"
        except (urllib.error.URLError, ConnectionError, TimeoutError) as error:
            reason = str(error)
        if attempt == 4:
            raise ValueError(f"{method}: {reason}")
        print(f"{method}: {reason}; retrying in {delay}s", file=sys.stderr)
        time.sleep(delay)


class Cache:
    def __init__(self, offline, directory=DATA):
        self.offline = offline
        self.directory = directory
        self.checked_chains = set()

    def get(self, name, method, params, url=RPC_URL):
        if method != "eth_chainId" and url not in self.checked_chains:
            self.get("chain-id", "eth_chainId", [], url)
            self.checked_chains.add(url)

        payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        key = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        digest = hashlib.sha256(key).hexdigest()[:16]
        provider = {RPC_URL: "arb1", STATE_URL: "tenderly"}[url]
        path = self.directory / provider / f"{name}-{digest}.json"
        # Check each live provider's chain once per run, including when resuming a scan.
        cached = path.is_file() and (self.offline or method != "eth_chainId")
        if cached:
            record = json.loads(path.read_text())
            if not isinstance(record, dict) or record.get("endpoint") != url or record.get("request") != payload:
                raise ValueError(f"{path}: cached endpoint or request does not match")
            reply = record.get("response")
            check_reply(payload, reply)
            if "error" in reply:
                raise ValueError(f"{path}: cached RPC error: {reply['error']}")
        else:
            if self.offline:
                raise ValueError(f"missing cached {path}")
            reply = rpc(payload, url)

        result = reply["result"]
        if method == "eth_chainId" and int(result, 16) != 42161:
            raise ValueError("expected Arbitrum One")
        if method == "eth_getBlockByNumber":
            block = int(params[0], 16)
            if not isinstance(result, dict) or not {"number", "hash", "timestamp"} <= result.keys():
                raise ValueError(f"missing block {block}")
            if int(result["number"], 16) != block:
                raise ValueError(f"missing block {block}")
        if method == "eth_getLogs" and not isinstance(result, list):
            raise ValueError(f"no log result for {name}")
        if not cached:
            path.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as temporary:
                json.dump({"endpoint": url, "request": payload, "response": reply},
                          temporary, separators=(",", ":"))
            Path(temporary.name).replace(path)
            if method == "eth_getLogs":
                time.sleep(0.2)
        return result

    def header(self, block):
        return self.get(f"header-{block}", "eth_getBlockByNumber", [hex(block), False])

    def settings(self, block):
        call = {"to": MULTICALL3, "data": getter_calldata()}
        pin = {"blockHash": self.header(block)["hash"], "requireCanonical": True}
        raw = self.get(f"getters-{block}", "eth_call", [call, pin], STATE_URL)
        return decode_settings(raw)

    def logs(self, first, last, cross_check=False):
        url, chunk = (STATE_URL, 50000) if cross_check else (RPC_URL, CHUNK)
        for start in range(first, last + 1, chunk):
            stop = min(start + chunk - 1, last)
            query = {"address": AUCTION, "fromBlock": hex(start), "toBlock": hex(stop),
                     "topics": [[RESOLVED, CONTROLLER, TIMING]]}

            for row in self.get(f"logs-{start}-{stop}", "eth_getLogs", [query], url):
                if not start <= int(row["blockNumber"], 16) <= stop:
                    raise ValueError(f"log outside requested blocks {start} to {stop}")
                yield row


def slot_range(start, stop, first_block_time, last_block_time, settings):
    """Select round starts in [start, stop). Keep their resolution and entire control period."""
    def first_at_or_after(timestamp):
        return (timestamp - settings.offset + settings.duration - 1) // settings.duration

    first = first_at_or_after(start)
    after = first_at_or_after(stop)
    earliest_resolution = settings.offset + (first - 1) * settings.duration
    after_last_round = settings.offset + after * settings.duration
    if first_block_time >= earliest_resolution or last_block_time < after_last_round:
        raise ValueError("block coverage misses part of a settlement or control period")
    return range(first, after)


def address(topic):
    value, = words(topic, 1)
    if value >= 2**160:
        raise ValueError("invalid address topic")
    return f"0x{value:040x}"


@dataclass
class Win:
    bidder: str
    controllers: list[str]
    paid: int
    multi: bool


ZERO = "0x" + "00" * 20


def read_wins(logs, slots, settings):
    """Join settlements to initial assignments, then follow transfers (PF-89, PF-90)."""
    initial, wins = {}, {}
    ordered = sorted(logs, key=lambda row: (int(row["blockNumber"], 16), int(row["logIndex"], 16)))
    for row in ordered:
        if row.get("removed") or row["address"].lower() != AUCTION:
            raise ValueError("removed log or wrong auction address")
        topics = row["topics"]
        if topics[0] == TIMING:
            raise ValueError("round schedule changed inside scan; select a shorter window")
        if len(topics) != 4 or topics[0] not in (CONTROLLER, RESOLVED):
            raise ValueError("unexpected event topics")
        values = words(row["data"], 5 if topics[0] == RESOLVED else 3)
        round_id, event_start, event_end = values[0], values[-2], values[-1]
        if round_id not in slots:
            continue
        start = settings.offset + round_id * settings.duration
        if event_end != start + settings.duration - 1 or not start <= event_start <= event_end:
            raise ValueError(f"round {round_id}: timestamps disagree with contract clock")

        if topics[0] == CONTROLLER:
            previous, new, transferor = map(address, topics[1:])
            if (previous, transferor) == (ZERO, ZERO):
                if round_id in initial or round_id in wins or event_start != start:
                    raise ValueError(f"round {round_id}: invalid initial controller assignment")
                initial[round_id] = (new, row["transactionHash"])
            else:
                if round_id not in wins or wins[round_id].controllers[-1] != previous:
                    raise ValueError(f"round {round_id}: inconsistent controller transfer")
                wins[round_id].controllers.append(new)
        else:
            multi, = words(topics[1], 1)
            bidder, controller = map(address, topics[2:])
            bid, paid = values[1:3]
            if multi not in (0, 1) or paid > bid or event_start != start:
                raise ValueError(f"round {round_id}: invalid settlement")
            if initial.pop(round_id, None) != (controller, row["transactionHash"]):
                raise ValueError(f"round {round_id}: missing or mismatched initial assignment")
            wins[round_id] = Win(bidder, [controller], paid, bool(multi))
    if initial:
        raise ValueError("initial controller assignment without a settlement")
    return wins


def price_stats(wins):
    paid = [win.paid for win in wins]
    if not paid:
        return 0, 0, None, None, None
    total = sum(paid)
    return len(paid), total, total // len(paid), min(paid), max(paid)


def weth(wei):
    if wei is None:
        return "n/a"
    whole, fraction = divmod(wei, 10**18)
    return f"{whole}.{fraction:018d}".rstrip("0").rstrip(".")


def share(count, denominator):
    if not denominator:
        return "n/a"
    hundredths = (10000 * count + denominator // 2) // denominator
    return f"{hundredths // 100}.{hundredths % 100:02d}%"


def utc(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def log_identity(row):
    if row.get("removed"):
        raise ValueError("removed auction log")
    return (int(row["blockNumber"], 16), row["blockHash"], int(row["transactionIndex"], 16),
            row["transactionHash"], int(row["logIndex"], 16),
            row["address"].lower(), tuple(row["topics"]), row["data"])


def report(cache, day, per_round, check_logs):
    first, last, hours = WINDOWS[day]
    start = int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp())
    stop = start + hours * 3600
    settings = cache.settings(last)
    left, right = (int(cache.header(block)["timestamp"], 16) for block in (first, last))
    slots = slot_range(start, stop, left, right, settings)
    logs = list(cache.logs(first, last))
    if check_logs:
        other = cache.logs(first, last, cross_check=True)
        if sorted(map(log_identity, logs)) != sorted(map(log_identity, other)):
            raise ValueError(f"{day}: RPCs disagree on event identities or payloads")
        print(f"{day}: event identities and payloads match across RPCs ({len(logs)} logs)")
    wins = read_wins(logs, slots, settings)
    latest = settings.resolved_rounds[0]
    if wins and max(wins) > latest:
        raise ValueError("a winning round is newer than the contract's last settlement")
    for round_id in settings.resolved_rounds:
        if round_id != 0 and round_id in slots and round_id not in wins:
            raise ValueError(f"round {round_id}: settlement stored at block {last} is missing from logs")

    print(f"\nRound starts [{utc(start)}, {utc(stop)}) UTC | Arbitrum One blocks {first}..{last}")
    print(f"Auction clock slots {len(slots)} ({slots.start}..{slots.stop - 1}) | "
          f"settled {len(wins)} | latest resolved at ending block {latest}")
    print(f"Reserve {weth(settings.reserve)} WETH | minimum {weth(settings.min_reserve)} WETH at {last}")
    count, total, mean, low, high = price_stats(wins.values())
    print(f"Paid {weth(total)} WETH | per settled round (WETH) "
          f"mean {weth(mean)}, min {weth(low)}, max {weth(high)}")
    by_bidder, by_hour = defaultdict(list), defaultdict(list)
    for round_id, win in wins.items():
        by_bidder[win.bidder].append(win)
        slot_start = settings.offset + round_id * settings.duration
        by_hour[(slot_start - start) // 3600].append(win)
    if wins:
        print("Winning bidder | wins | share of settled | share of clock slots | total WETH | mean WETH/win")
        for bidder, bidder_wins in sorted(by_bidder.items(), key=lambda item: (-len(item[1]), item[0])):
            won, spent, average, _, _ = price_stats(bidder_wins)
            print(f"{bidder} | {won} | {share(won, count)} | {share(won, len(slots))} | "
                  f"{weth(spent)} | {weth(average)}")
        designated = sum(win.bidder != win.controllers[0] for win in wins.values())
        changes = [sum(old != new for old, new in zip(win.controllers, win.controllers[1:]))
                   for win in wins.values()]
        print(f"Different controller at award {designated}/{count} | later address changes {sum(changes)} "
              f"across {sum(changed > 0 for changed in changes)} rounds | multi-bid awards "
              f"{sum(win.multi for win in wins.values())}/{count}")
    print("UTC hour | settled | mean WETH | min WETH | max WETH")
    for hour in range(hours):
        won, _, average, low, high = price_stats(by_hour[hour])
        print(f"{hour:02} | {won} | {weth(average)} | {weth(low)} | {weth(high)}")
    if per_round:
        print("Round | start UTC | bidder | initial controller | final controller | paid wei")
        for round_id in slots:
            stamp = utc(settings.offset + round_id * settings.duration)
            win = wins.get(round_id)
            if win:
                print(f"{round_id} | {stamp} | {win.bidder} | {win.controllers[0]} | "
                      f"{win.controllers[-1]} | {win.paid}")
            else:
                print(f"{round_id} | {stamp} | - | - | - | -")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--window", choices=WINDOWS, help="UTC date (default: all pinned windows)")
    parser.add_argument("--rounds", action="store_true", help="also print each clock slot and its price in wei")
    parser.add_argument("--offline", action="store_true", help="use cached reads only")
    parser.add_argument("--check-logs", action="store_true", help="compare event identities and payloads across RPCs")
    args = parser.parse_args()
    cache = Cache(args.offline)
    try:
        for day in [args.window] if args.window else WINDOWS:
            report(cache, day, args.rounds, args.check_logs)
    except (ValueError, OSError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
