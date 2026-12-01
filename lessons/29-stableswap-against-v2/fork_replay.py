#!/usr/bin/env python3
"""Run the three published Forge tests, or check their saved fork reads and results."""

import argparse
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from evidence import Evidence
from fork_rpc import check_transcript, fork_endpoint
from snapshot import BLOCK, BLOCK_HASH, CURVE, DAI, RPC, USDC, V2, word

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "fork"
SUITE = "test/SwapGas.t.sol:SwapGasTest"
REFERENCE_INPUT = json.loads((ROOT / "fork-gas.json").read_text())["inputUsdcUnits"]
ROUTES = {"curve_first": "test_curveFirst()", "v2_first": "test_v2First()"}
DUST = "test_v2FirstDustBoundary()"
LABELS = {
    "USDC input (smallest units)": "input",
    "USDC returned (smallest units)": "returned",
    "Curve exchange gas (gross, inside route)": "curve_gas",
    "route gas before refund": "before_refund",
    "applied refund": "refund",
    "route gas including intrinsic, after refunds": "route_gas",
}


def dust_result(test):
    """Read the two V2-first calls and the balance checks that bracket them."""
    execution, = (group["arena"] for phase, group in test["traces"] if phase == "Execution")
    traces = [node["trace"] for node in execution]
    trader = traces[0]["address"]

    def calls(address, prefix, depth):
        return [t for t in traces if t["address"] == address and t["depth"] == depth and t["data"].startswith(prefix)]

    first, second = calls(trader, "0x9e0bec21", 1)  # roundTrip(false, input)
    inputs = []
    for trace in (first, second):
        args = bytes.fromhex(trace["data"][10:])
        if len(args) != 64 or args[:32] != word(0):
            raise ValueError("unexpected dust route")
        inputs.append(int.from_bytes(args[32:]))
    first_input, second_input = inputs
    first_curve, second_curve = calls(CURVE, "0x3df02124", 2)
    reason = "Exchange resulted in fewer coins than expected"
    message = reason.encode()
    error_data = "0x08c379a0" + (word(32) + word(len(message)) + message + bytes(-len(message) % 32)).hex()
    if ([first["success"], first_curve["success"], second["success"], second_curve["success"]] != [False, False, True, True]
            or first["output"] != error_data or first_curve["output"] != error_data):
        raise ValueError("unexpected dust execution or revert reason")
    first_swap, second_swap = calls(V2, "0x022c0d9f", 2)
    outputs = []
    for swap, curve in ((first_swap, first_curve), (second_swap, second_curve)):
        dai = int(swap["data"][10:74], 16)
        expected = "0x3df02124" + (word(0) + word(1) + word(dai) + word(1)).hex()
        if not swap["success"] or curve["data"] != expected:
            raise ValueError("dust trade differs between its V2 and Curve legs")
        outputs.append(dai)
    balance_query = "0x70a08231" + word(int(trader, 16)).hex()
    before, after_first, after_second = (int(t["output"], 16) for t in calls(USDC, balance_query, 1))
    before_dai, first_dai, second_dai = (int(t["output"], 16) for t in calls(DAI, balance_query, 1))
    if ((first_input, second_input) != (1, 2) or before != after_first
            or (before_dai, first_dai) != (first_dai, second_dai)):
        raise ValueError("dust test input or retained balance differs")
    received = after_second - after_first + second_input
    if received != 1:
        raise ValueError("dust payout differs")
    return {"first_input": first_input, "first_retained": after_first - before + first_input,
            "v2_dai_output": outputs[0], "second_input": second_input, "second_returned": received,
            "revert_reason": reason}


def check_forge(raw):
    tests = json.loads(raw)[SUITE]["test_results"]
    if set(tests) != {*ROUTES.values(), DUST}:
        raise ValueError("missing or unexpected Forge test")
    for name, test in tests.items():
        if test["status"] != "Success":
            raise ValueError(f"{name}: {test.get('reason') or test['status']}")
        if test["fork_block_number"] != BLOCK:
            raise ValueError(f"{name}: wrong fork height")
    routes = {}
    for order, name in ROUTES.items():
        fields = {}
        raw_events = []
        for line in tests[name]["decoded_logs"]:
            label, value = line.rsplit(": ", 1)
            field = LABELS[label]
            if field in fields or not value.isdecimal():
                raise ValueError(f"{name}: unexpected log for {label}")
            fields[field] = int(value)
            label_bytes = label.encode()
            raw_events.append("0x" + (word(64) + word(int(value)) + word(len(label_bytes))
                                      + label_bytes + bytes(-len(label_bytes) % 32)).hex())
        topic = "0xb2de2fbe801a0df6c0cbddfd448ba3c41d48a040ca35c56c8196ef0fcae721a8"  # log_named_uint
        if [log["data"] for log in tests[name]["logs"] if log["topics"] == [topic]] != raw_events:
            raise ValueError(f"{name}: decoded values differ from raw events")
        if set(fields) != set(LABELS.values()) or fields["before_refund"] - fields["refund"] != fields["route_gas"]:
            raise ValueError(f"{name}: incomplete or inconsistent gas measurement")
        snapshot = tests[name]["gas_snapshots"]["round-trip"][order.replace("_", "-")]
        if fields["input"] != REFERENCE_INPUT or int(snapshot) != fields["route_gas"]:
            raise ValueError(f"{name}: wrong input or gas snapshot")
        routes[order] = fields
    return {"block": BLOCK, "block_hash": BLOCK_HASH, "dust_passed": True, "dust": dust_result(tests[DUST]), "routes": routes}


def replay(data=DATA):
    run = json.loads((data / "run.json").read_text())
    evidence = Evidence(run["provider"], data / "rpc", offline=True)
    if (run["block"], run["block_hash"]) != (BLOCK, BLOCK_HASH):
        raise ValueError("wrong fork in run record")
    tape = data / "loopback.jsonl.gz"
    if hashlib.sha256(tape.read_bytes()).hexdigest() != run["loopback_sha256"]:
        raise ValueError("saved Forge requests differ from this run")
    check_transcript(tape, evidence)
    raw = gzip.decompress((data / "forge.json.gz").read_bytes())
    if hashlib.sha256(raw).hexdigest() != run["forge_sha256"]:
        raise ValueError("saved Forge output differs from this run")
    return check_forge(raw)


def record(data, provider):
    data.mkdir(parents=True, exist_ok=True)
    evidence = Evidence(provider, data / "rpc")
    forge = shutil.which("forge") or str(Path.home() / ".foundry/bin/forge")
    started = datetime.now(timezone.utc).isoformat()
    version = subprocess.check_output([forge, "--version"], text=True).splitlines()[0]
    with tempfile.TemporaryDirectory(dir=data) as temporary:
        work = Path(temporary)
        command = [forge, "test", "--offline", "--root", str(ROOT), "--threads", "1",
                   "--compute-units-per-second", "100", "--fork-retries", "0",
                   "--no-storage-caching", "--no-cache", "--disable-external-identification",
                   "--gas-snapshot-emit", "false", "--out", str(work / "out"),
                   "--cache-path", str(work / "cache"), "--json", "-vvvv"]
        tape = work / "loopback.jsonl.gz"
        saved_forge = work / "forge.json.gz"
        try:
            with gzip.open(tape, "wt", encoding="utf-8") as stream, fork_endpoint(evidence, stream) as url:
                env = dict(os.environ, RPC_URL=url, INPUT_USDC_UNITS=str(REFERENCE_INPUT))
                proc = subprocess.run(command, env=env, stdout=subprocess.PIPE)
                raw = proc.stdout
                saved_forge.write_bytes(gzip.compress(raw, mtime=0))
            result = check_forge(raw)
            proc.check_returncode()
        except Exception:
            failed = Path(tempfile.mkdtemp(prefix="failed-", dir=data))
            for artifact in (saved_forge, tape):
                if artifact.is_file():
                    artifact.replace(failed / artifact.name)
            print(f"Failed Forge run saved in {failed}", file=sys.stderr)
            raise
        print(f"Public HTTP requests from this invocation: {evidence.network_requests}", file=sys.stderr)
        artifact = json.loads((work / "out" / "SwapGas.t.sol" / "SwapGasTest.json").read_text())
        run = {"provider": provider, "block": BLOCK, "block_hash": BLOCK_HASH, "start_utc": started,
               "forge": version, "solc": artifact["metadata"]["compiler"]["version"],
               "public_http_requests": evidence.network_requests, "forge_sha256": hashlib.sha256(raw).hexdigest(),
               "loopback_sha256": hashlib.sha256(tape.read_bytes()).hexdigest()}
        (work / "run.json").write_text(json.dumps(run, indent=2) + "\n")
        for name in ("forge.json.gz", "loopback.jsonl.gz", "run.json"):
            (work / name).replace(data / name)
    if replay(data) != result:
        raise ValueError("fork evidence differs from the measured result")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="validate the saved fork reads and test results")
    args = parser.parse_args()
    if args.offline:
        output = replay()
    else:
        output = record(DATA, os.environ.get("RPC_URL", RPC))
    report = json.dumps(output, indent=2, sort_keys=True) + "\n"
    if not args.offline:
        (DATA / "online.json").write_text(report)
    sys.stdout.write(report)


if __name__ == "__main__":
    main()
