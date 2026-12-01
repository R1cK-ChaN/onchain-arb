"""Offline checks for following a head, reopening the journal and RPC retries."""

import io
import json
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from record import Rpc, follow, record_file
from rpc_evidence import EvidenceError


def block_hash(number):
    return f"0x{number:064x}"


class Chain:
    def __init__(self):
        self.hashes = {}
        self.parents = {}
        self.unavailable = set()
        self.measured = []

    def call(self, method, params):
        if method == "eth_chainId":
            return "0x1"
        if method == "eth_blockNumber":
            return hex(120)
        if method == "eth_getBlockByNumber":
            height, full = params
            number = int(height, 16)
            if full:
                self.measured.append(number)
            return {
                "number": height, "hash": self.hashes.get(number, block_hash(number)),
                "parentHash": self.parents.get(number, block_hash(number - 1)),
                "timestamp": hex(1_700_000_000 + number * 12), "miner": "0x" + "11" * 20,
                "baseFeePerGas": "0x1", "extraData": "0x", "gasUsed": "0x0",
                "transactions": [], "withdrawals": [],
            }
        raise AssertionError(f"unexpected method {method}")

    def batch(self, calls):
        result = []
        for method, params in calls:
            if method == "eth_getBlockByNumber":
                result.append(self.call(method, params))
            elif method == "eth_getBlockReceipts":
                result.append([])
            elif method == "eth_getBalance":
                if int(params[1]["blockHash"], 16) in self.unavailable:
                    raise RuntimeError("historical balance unavailable")
                result.append("0x0")
            else:
                raise AssertionError(f"unexpected method {method}")
        return result


class RecorderTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "blocks.jsonl"
        self.rpc = Chain()

    def follow(self, total, *, require_complete=False):
        with self.path.open("a+b") as f, patch("record.time.sleep"), \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            follow(self.rpc, f, start=100, blocks=total, require_complete=require_complete)

    def rows(self):
        return [json.loads(line) for line in self.path.read_bytes().splitlines()]

    def test_resume_after_torn_tail_and_rerun_completed_window(self):
        self.follow(2)
        prefix = self.path.read_bytes()
        with self.path.open("ab") as f:
            f.write(b'{"number":102,"status":')
        self.follow(4)
        finished = self.path.read_bytes()
        self.follow(4)
        self.assertTrue(finished.startswith(prefix))
        self.assertEqual(self.path.read_bytes(), finished)
        self.assertEqual([r["number"] for r in self.rows()], [100, 101, 102, 103])
        self.assertEqual(self.rpc.measured, [100, 101, 102, 103])

    def test_pruned_state_writes_reason_then_measures_next_height(self):
        # State 100 is needed at the end of block 100 and the start of block 101.
        self.rpc.unavailable.add(100)
        self.follow(3)
        rows = self.rows()
        self.assertEqual([(r["number"], r["status"]) for r in rows],
                         [(100, "missing"), (101, "missing"), (102, "ok")])
        self.assertTrue(all("balance unavailable" in r["error"] for r in rows[:2]))
        self.assertTrue(all("direct" not in r for r in rows[:2]))

    def test_resume_detects_changed_canonical_anchor(self):
        self.follow(1)
        prefix = self.path.read_bytes()
        self.rpc.hashes[100] = block_hash(900)
        with self.assertRaises(ValueError):
            self.follow(2)
        self.assertEqual(self.path.read_bytes(), prefix)

    def test_rejects_child_with_different_parent(self):
        self.rpc.parents[101] = block_hash(900)
        with self.assertRaises(ValueError):
            self.follow(2)
        self.assertEqual([r["number"] for r in self.rows()], [100])

    def test_missing_height_inside_file_refuses_resume(self):
        self.follow(3)
        first, _, third = self.path.read_bytes().splitlines(keepends=True)
        self.path.write_bytes(first + third)
        with self.assertRaises(ValueError):
            self.follow(4)
        self.assertEqual(self.path.read_bytes(), first + third)

    def test_complete_invalid_row_is_not_discarded_or_extended(self):
        self.path.write_bytes(b'{"number":100,"status":"ok","hash":"a"}\n')
        with self.assertRaisesRegex(ValueError, "line 1"):
            self.follow(2)
        self.assertEqual(self.rpc.measured, [])
        self.assertEqual(len(self.rows()), 1)

    def test_required_window_stops_at_unavailable_state_and_can_resume(self):
        self.rpc.unavailable.add(102)
        with self.assertRaisesRegex(RuntimeError, "block 102 missing"):
            self.follow(4, require_complete=True)
        self.assertEqual([r["number"] for r in self.rows()], [100, 101])
        self.rpc.unavailable.clear()
        self.follow(4, require_complete=True)
        self.assertEqual([r["number"] for r in self.rows()], [100, 101, 102, 103])

    def test_required_window_refuses_existing_missing_rows_or_longer_file(self):
        self.rpc.unavailable.add(101)
        self.follow(3)
        previous = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "missing block 101"):
            self.follow(3, require_complete=True)
        self.assertEqual(self.path.read_bytes(), previous)
        self.path.unlink()
        self.rpc.unavailable.clear()
        self.follow(3)
        with self.assertRaisesRegex(ValueError, "extends beyond"):
            self.follow(2, require_complete=True)


class RpcTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.evidence = self.root / "rpc"

    def public_reply(self, request, timeout):
        chain = Chain()
        payload = json.loads(request.data)
        batch = isinstance(payload, list)
        items = payload if batch else [payload]
        replies = []
        for call in items:
            method, params = call["method"], call["params"]
            if method in ("eth_getBlockByNumber", "eth_chainId", "eth_blockNumber"):
                value = chain.call(method, params)
            else:
                value = chain.batch([(method, params)])[0]
            replies.append({"id": call["id"], "jsonrpc": "2.0", "result": value})
        body = json.dumps(replies if batch else replies[0]).encode()
        response = io.BytesIO(body)
        response.status, response.headers = 200, {}
        return response

    def test_fills_missing_raw_evidence_for_existing_historical_journal(self):
        online = self.root / "published.jsonl"
        offline = self.root / "replay.jsonl"
        with patch("record.time.sleep"), redirect_stdout(io.StringIO()):
            with online.open("a+b") as f:
                follow(Chain(), f, start=100, blocks=2)
            expected = online.read_bytes()
            self.assertFalse(self.evidence.exists())
            with patch("rpc_evidence.open_rpc", side_effect=self.public_reply):
                record_file(Rpc(self.evidence), online, 100, 2, require_complete=True)
            with patch("rpc_evidence.open_rpc", side_effect=AssertionError("network access")):
                record_file(Rpc(self.evidence, offline=True), offline, 100, 2, require_complete=True)
            self.assertEqual(online.read_bytes(), expected)
            self.assertEqual(offline.read_bytes(), expected)
            # A locally consistent row still has to agree with the source.
            changed = expected.replace(b'"withdrawn":0', b'"withdrawn":1', 1)
            changed = changed.replace(b'"direct":0', b'"direct":-1', 1)
            online.write_bytes(changed)
            with patch("rpc_evidence.open_rpc", side_effect=self.public_reply):
                with self.assertRaisesRegex(ValueError, "row differs.*block 100"):
                    record_file(Rpc(self.evidence), online, 100, 2, require_complete=True)
            self.assertEqual(online.read_bytes(), changed)

    def test_replays_full_rows_after_an_odd_length_extension(self):
        online = self.root / "online.jsonl"
        offline = self.root / "offline.jsonl"
        with patch("rpc_evidence.open_rpc", side_effect=self.public_reply), patch("record.time.sleep"), \
                redirect_stdout(io.StringIO()):
            rpc = Rpc(self.evidence)
            record_file(rpc, online, 100, 1, require_complete=True)
            record_file(rpc, online, 100, 4, require_complete=True)
        offline.write_bytes(b"discard this old output during replay")
        with patch("rpc_evidence.open_rpc", side_effect=AssertionError("network access")), \
                redirect_stdout(io.StringIO()):
            rpc = Rpc(self.evidence, offline=True)
            record_file(rpc, offline, 100, 4, require_complete=True)
            self.assertEqual(online.read_bytes(), offline.read_bytes())
            self.assertEqual(rpc.network_requests, 0)
            with self.assertRaises(EvidenceError):
                record_file(rpc, offline, 100, 6, require_complete=True)
            self.assertEqual(online.read_bytes(), offline.read_bytes())

    def test_429_retry_after_seconds_or_http_date(self):
        for header, expected in (
            ("120", 120),
            ("Thu, 01 Jan 1970 00:02:00 GMT", 120),
            ("Thu, 01 Jan 1970 00:00:00 GMT", 2),
            ("invalid date", 2),
        ):
            with self.subTest(header=header):
                error = urllib.error.HTTPError("", 429, "rate limited", {"Retry-After": header}, None)
                reply = io.BytesIO(b'{"id":0,"result":"0x1"}')
                reply.headers = {}
                reply.status = 200
                with patch("rpc_evidence.open_rpc", side_effect=[error, reply]), \
                        patch("record.time.time", return_value=0), patch("record.time.sleep") as sleep, \
                        redirect_stderr(io.StringIO()):
                    self.assertEqual(Rpc(self.evidence).call("eth_chainId", []), "0x1")
                sleep.assert_called_once_with(expected)

    def test_http_429_retries_after_delay_and_reorders_batch_by_id(self):
        requests = []

        def urlopen(request, timeout):
            calls = json.loads(request.data)
            requests.append(calls)
            if len(requests) == 1:
                raise urllib.error.HTTPError(
                    request.full_url, 429, "rate limited", {"Retry-After": "9"}, None
                )
            items = [
                {"jsonrpc": "2.0", "id": call["id"], "result": call["params"][0]}
                for call in reversed(calls)
            ]
            response = io.BytesIO(json.dumps(items).encode())
            response.headers = {}
            response.status = 200
            return response

        with patch("rpc_evidence.open_rpc", urlopen), patch("record.time.sleep") as sleep, \
                redirect_stderr(io.StringIO()):
            result = Rpc(self.evidence).batch([
                ("eth_getBlockByNumber", ["0x64", False]),
                ("eth_getBlockByNumber", ["0x65", False]),
            ])
        self.assertEqual(result, ["0x64", "0x65"])
        self.assertEqual(len(requests), 2)
        self.assertEqual(requests[0], requests[1])
        sleep.assert_called_once()
        self.assertGreaterEqual(sleep.call_args.args[0], 9)


if __name__ == "__main__":
    unittest.main()
