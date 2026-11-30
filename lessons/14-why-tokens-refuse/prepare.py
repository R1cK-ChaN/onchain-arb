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


def prepare(candidates, output, rpc):
    block = candidates["block"]
    tokens = candidates["tokens"]
    if not (len(set(tokens)) == len(tokens) == len(candidates["inputs"]) == len(candidates["predicted"])):
        raise ValueError("candidate arrays must match and tokens must be unique")
    if output.exists():
        cached = json.loads(output.read_text())
        same_input = all(cached.get(key) == candidates[key] for key in ("block", "tokens", "inputs", "predicted"))
        if same_input and all(len(cached.get(venue, [])) == len(tokens) for venue in ("sushi", "uni")):
            return
    factories = (SUSHISWAP_FACTORY, UNISWAP_FACTORY)
    calls = [(factory, GET_PAIR + word(token) + word(WETH)) for token in tokens for factory in factories]
    results = rpc.eth_calls(calls, block)
    if len(results) != len(calls) or any(not result or len(result) != 66 for result in results):
        raise ValueError("incomplete factory response")
    pairs = [decode_address(result) for result in results]
    if ZERO_ADDRESS in pairs:
        raise ValueError("missing candidate pool")
    output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=output.parent, delete=False) as temporary:
        json.dump(dict(candidates, sushi=pairs[::2], uni=pairs[1::2]), temporary, indent=1)
        temporary.write("\n")
    Path(temporary.name).replace(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidates", type=Path, nargs="?", default=DATA / "candidates.json")
    args = parser.parse_args()
    candidates = json.loads(args.candidates.read_text())
    prepare(candidates, DATA / "sample.json", Rpc("https://eth.drpc.org"))
    print(f"Prepared {len(candidates['tokens'])} tokens at block {candidates['block']} in data/sample.json")


if __name__ == "__main__":
    main()
