"""Resolve the two pools for a saved lesson 9 sample in one pinned Multicall3 batch."""

import argparse
import json
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
sys.path.insert(0, str(ROOT.parent / "09-long-tail-census"))
bytecode_setting = sys.dont_write_bytecode
sys.dont_write_bytecode = True
from census import (
    GET_PAIR, SUSHISWAP_FACTORY, UNISWAP_FACTORY, WETH, ZERO_ADDRESS,
    Rpc, decode_address, word,
)
sys.dont_write_bytecode = bytecode_setting
sys.path.pop(0)


def resolve_pairs(tokens, block, rpc):
    factories = (SUSHISWAP_FACTORY, UNISWAP_FACTORY)
    calls = [(factory, GET_PAIR + word(token) + word(WETH)) for token in tokens for factory in factories]
    results = rpc.eth_calls(calls, block)
    if len(results) != len(calls) or any(not result or len(result) != 66 for result in results):
        raise ValueError("incomplete factory response")
    if any(not result.startswith("0x" + "00" * 12) for result in results):
        raise ValueError("invalid padding in factory address")
    pairs = [decode_address(result) for result in results]
    if ZERO_ADDRESS in pairs:
        raise ValueError("missing candidate pool")
    return pairs[::2], pairs[1::2]


def prepare(candidates, output, rpc, gas_units=None):
    block = candidates["block"]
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
    cached = json.loads(output.read_text()) if output.exists() else {}
    same_input = all(cached.get(key) == sample[key] for key in ("block", "tokens", "inputs", "predicted"))
    if same_input and all(venue in cached and len(cached[venue]) == len(tokens) for venue in ("sushi", "uni")):
        sample.update(sushi=cached["sushi"], uni=cached["uni"])
        if sample == cached:
            return
    else:
        sample["sushi"], sample["uni"] = resolve_pairs(tokens, block, rpc)
    output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=output.parent, delete=False) as temporary:
        json.dump(sample, temporary, indent=1)
        temporary.write("\n")
    Path(temporary.name).replace(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidates", type=Path, nargs="?", default=DATA / "candidates.json")
    parser.add_argument("--gas-units", type=int, help="gas units used to select the candidates in lesson 9")
    args = parser.parse_args()
    candidates = json.loads(args.candidates.read_text())
    prepare(candidates, DATA / "sample.json", Rpc("https://eth.drpc.org"), args.gas_units)
    print(f"Prepared {len(candidates['tokens'])} tokens at block {candidates['block']} in data/sample.json")


if __name__ == "__main__":
    main()
