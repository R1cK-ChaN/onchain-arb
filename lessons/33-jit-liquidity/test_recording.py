"""Replay only the evidence kept by the original single-provider recording."""

import gzip
import hashlib
import io
import json
import unittest
from collections import Counter, defaultdict
from contextlib import redirect_stderr
from unittest.mock import patch

from chain import DATA, CacheMiss, Rpc, checked_logs, decode_batch, log_identity, read_logs
from costs import check_final_log
from events import SWAP
from figures import position_outcomes
from ledger import render
from scan import FIRST, LAST, TOP, scan


class NumberedRecording(Rpc):
    """Look up the original numbered requests without claiming they used hash selectors."""

    def __init__(self):
        super().__init__(offline=True)
        self.directory = DATA / "rpc"
        self.heights = {}
        self.range_swaps = defaultdict(Counter)
        self.receipt_swaps = {}

    def call(self, method, params, *, anchor=None, **options):
        if options.get("independent"):
            raise CacheMiss("the original recording has no independent provider")
        if method in ("eth_call", "eth_getBalance"):
            params = [*params[:-1], self.heights[params[-1]["blockHash"]]]
        elif method == "eth_getBlockReceipts":
            params = [self.heights[params[0]]]
        query = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        key = hashlib.sha256(json.dumps(query, sort_keys=True).encode()).hexdigest()
        path = self.directory / f"{method}-{key}.json.gz"
        if not path.exists():
            failure = path.with_suffix(".error.json")
            if failure.exists():
                raise RuntimeError(json.loads(failure.read_text()))
            raise CacheMiss(f"missing original request {path.name}")
        with gzip.open(path, "rt") as src:
            result = json.load(src)
        if options.get("decode"):
            return options["decode"](result)
        if method == "eth_getBlockByNumber":
            self.heights[result["hash"]] = result["number"]
            self.heights[result["parentHash"]] = hex(int(result["number"], 16) - 1)
        elif method == "eth_getLogs" and params[0]["topics"] == [SWAP]:
            for log in result:
                self.range_swaps[log["blockNumber"]][log_identity(log)] = 1
        elif method == "eth_getBlockReceipts":
            self.receipt_swaps[params[0]] = Counter(
                log_identity(log) for receipt in result for log in receipt["logs"]
                if log["topics"] and log["topics"][0].lower() == SWAP
            )
        return result


class RecordingTest(unittest.TestCase):
    def test_available_inputs_reproduce_published_window(self):
        saved = DATA / f"report-{FIRST}-{LAST}-top{TOP}.json"
        rpc = NumberedRecording()
        if not saved.is_file() or not any(rpc.directory.glob("eth_getLogs-*.json.gz")):
            self.skipTest("the original numbered RPC recording is not installed")
        missing_ranges = []
        missing_tails = []

        def recorded_logs(rpc, first, last, topics, addresses=None, *, anchor):
            try:
                return checked_logs(rpc, first, last, topics, addresses, anchor=anchor)
            except CacheMiss:
                missing_ranges.append(topics)
                return read_logs(rpc, first, last, topics, addresses, anchor=anchor)

        def recorded_tail(rpc, block, indexed):
            try:
                check_final_log(rpc, block, indexed)
            except CacheMiss:
                missing_tails.append(block["number"])

        with (patch("scan.checked_logs", recorded_logs), patch("costs.check_final_log", recorded_tail),
              redirect_stderr(io.StringIO())):
            report = scan(rpc, FIRST, LAST, TOP)
        self.assertEqual(rpc.requests, 0)
        self.assertEqual(report, json.loads(saved.read_text()))
        self.assertEqual(render(report).encode(), (DATA.parent / "observations.md").read_bytes())
        self.assertEqual(position_outcomes().encode(), (DATA.parent / "figures/position-outcomes.svg").read_bytes())
        self.assertEqual(len(missing_ranges), 2)
        self.assertEqual(set(missing_tails), set(rpc.receipt_swaps))
        for height, swaps in rpc.receipt_swaps.items():
            self.assertEqual(swaps, rpc.range_swaps[height], f"all Swap emitters at {height}")
        for path in rpc.directory.glob("eth_call-*.json.gz"):
            with gzip.open(path, "rt") as stream:
                batch = json.load(stream)
            with self.subTest(batch=path.name):
                decode_batch(batch, int(batch[66:130], 16))
