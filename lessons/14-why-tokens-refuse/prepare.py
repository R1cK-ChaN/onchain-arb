"""Rebuild a pinned lesson 9 census and resolve the pools from recorded RPC replies."""

import argparse
import json
import math
import re
import sys
import time
from contextlib import closing
from pathlib import Path
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
sys.path.insert(0, str(ROOT.parent / "09-long-tail-census"))
bytecode_setting = sys.dont_write_bytecode
sys.dont_write_bytecode = True
import census
sys.dont_write_bytecode = bytecode_setting
sys.path.pop(0)


class BatchReader:
    def __init__(self, rpc, offline=False):
        self.rpc = rpc
        self.offline = offline

    def header(self, block):
        if type(block) is not int or block < 0:
            raise ValueError("expected a nonnegative block number")
        header = self.rpc.call("eth_getBlockByNumber", [hex(block), False])
        if not isinstance(header, dict) or int(header["number"], 16) != block:
            raise ValueError(f"missing or wrong header at block {block}")
        if not re.fullmatch(r"0x[0-9a-fA-F]{64}", header["hash"]):
            raise ValueError("invalid block hash")
        return header

    def eth_calls(self, calls, block_hash):
        results = []
        for start in range(0, len(calls), census.CALLS_PER_REQUEST):
            batch = calls[start:start + census.CALLS_PER_REQUEST]
            raw = self.rpc.call("eth_call", [
                {"to": census.MULTICALL3, "data": census.encode_aggregate3(batch)},
                {"blockHash": block_hash},
            ])
            decoded = census.decode_aggregate3(raw)
            if len(decoded) != len(batch):
                raise ValueError(f"asked for {len(batch)} calls, got {len(decoded)} results")
            results.extend(decoded)
            if not self.offline:
                time.sleep(census.PAUSE)
        return results


def resolve_pairs(tokens, block_hash, rpc):
    factories = (census.SUSHISWAP_FACTORY, census.UNISWAP_FACTORY)
    calls = [(factory, census.GET_PAIR + census.word(token) + census.word(census.WETH))
             for token in tokens for factory in factories]
    results = rpc.eth_calls(calls, block_hash)
    if len(results) != len(calls) or any(not result or len(result) != 66 for result in results):
        raise ValueError("incomplete factory response")
    if any(not result.startswith("0x" + "00" * 12) for result in results):
        raise ValueError("invalid padding in factory address")
    pairs = [census.decode_address(result, allow_zero=True) for result in results]
    if census.ZERO_ADDRESS in pairs:
        raise ValueError("missing candidate pool")
    return pairs[::2], pairs[1::2]


def write_json(output, data):
    output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=output.parent, delete=False) as temporary:
        json.dump(data, temporary, indent=1)
        temporary.write("\n")
    Path(temporary.name).replace(output)


def prepare(candidates, output, rpc, gas_units=None, *, header=None):
    tokens = candidates["tokens"]
    if not (len(set(tokens)) == len(tokens) == len(candidates["inputs"]) == len(candidates["predicted"])):
        raise ValueError("candidate arrays must match and tokens must be unique")
    sample = dict(candidates)
    if gas_units is not None:
        if "gasUnits" in sample and gas_units != sample["gasUnits"]:
            raise ValueError("--gas-units differs from gasUnits in the candidate file")
        sample["gasUnits"] = gas_units
    if "gasUnits" in sample and (type(sample["gasUnits"]) is not int or not 0 <= sample["gasUnits"] < 2**256):
        raise ValueError("gas units must be an unsigned 256-bit integer")
    if header is None:
        header = rpc.header(sample["block"])
    if "blockHash" in sample and sample["blockHash"] != header["hash"]:
        raise ValueError("candidate block hash differs from the provider header")
    sample["blockHash"] = header["hash"]
    sample["sushi"], sample["uni"] = resolve_pairs(tokens, header["hash"], rpc)
    write_json(output, sample)


def original_quote(buy, sell):
    """The single integer input used at block 26499575 (lesson 9 at 58d903b)."""
    a = census.FEE_NUM ** 2 * sell[0] * buy[1]
    b = census.FEE_DEN ** 2 * buy[0] * sell[1]
    if a <= b:
        return 0, 0
    c = census.FEE_NUM * (census.FEE_DEN * sell[1] + census.FEE_NUM * buy[1])
    dx = (math.isqrt(a * b) - b) // c
    tokens = census.amount_out(dx, *buy)
    gain = census.amount_out(tokens, sell[1], sell[0]) - dx
    return (dx, gain) if gain > 0 else (0, 0)


def run_census(block, gas_units, output_dir, rpc):
    if type(gas_units) is not int or not 0 <= gas_units < 2**256:
        raise ValueError("gas units must be an unsigned 256-bit integer")
    header = rpc.header(block)
    counts, pairs = census.census(rpc, header["hash"])
    base_fee = int(header["baseFeePerGas"], 16)
    gas_cost = base_fee * gas_units
    # The two later publications used lesson 9's revised integer input search.
    quote = original_quote if block == 26_499_575 else census.quote_round_trip
    rows = []
    cheap_venues = {}
    for pair in pairs:
        sushi = pair["sushi_reserves"][:2]
        uni = pair["uni_reserves"][:2]
        if 0 in sushi or 0 in uni:
            continue
        sushi_cheaper = sushi[0] * uni[1] < uni[0] * sushi[1]
        buy, sell = (sushi, uni) if sushi_cheaper else (uni, sushi)
        size, gain = quote(buy, sell)
        token = pair["token"]
        rows.append({"token": token, "input": size, "profit": gain, "net": gain - gas_cost})
        cheap_venues[token] = "Sushi" if sushi_cheaper else "Uni"
    chosen = census.candidates(rows, block)
    prepare(chosen, output_dir / "sample.json", rpc, gas_units, header=header)
    write_json(output_dir / "candidates.json", chosen)
    write_json(output_dir / "census.json", {
        "block": block, "blockHash": header["hash"], "timestamp": int(header["timestamp"], 16),
        "baseFeePerGas": base_fee, "gasUnits": gas_units, "gasAllowanceWei": gas_cost,
        "counts": {**counts, "withReserves": len(rows), "selected": len(chosen["tokens"])},
        "cheapVenue": [cheap_venues[token] for token in chosen["tokens"]],
    })
    return chosen


def main():
    from evidence import Rpc

    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("candidates", type=Path, nargs="?", help="existing lesson 9 candidate file")
    source.add_argument("--block", type=int, help="rebuild the entire census at this height")
    parser.add_argument("--gas-units", type=int, help="gas units used to select the candidates in lesson 9")
    parser.add_argument("--offline", action="store_true", help="rebuild using only the saved raw replies")
    parser.add_argument("--provider", default="eth.drpc.org", help="public RPC provider used for these replies")
    parser.add_argument("--output-dir", type=Path, default=DATA, help="directory for the rebuilt JSON files")
    args = parser.parse_args()
    with closing(Rpc(DATA, provider=args.provider, offline=args.offline)) as transport:
        rpc = BatchReader(transport, args.offline)
        if args.block is None:
            candidates = json.loads((args.candidates or DATA / "candidates.json").read_bytes())
            prepare(candidates, args.output_dir / "sample.json", rpc, args.gas_units)
        else:
            units = census.ROUND_TRIP_GAS if args.gas_units is None else args.gas_units
            candidates = run_census(args.block, units, args.output_dir, rpc)
    print(f"Prepared {len(candidates['tokens'])} tokens at block {candidates['block']}")


if __name__ == "__main__":
    main()
