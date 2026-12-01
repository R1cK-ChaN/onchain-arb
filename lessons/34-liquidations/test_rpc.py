import gzip
import io
import json
import tempfile
import unittest
from email.utils import formatdate
from http.client import IncompleteRead
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

import measure
import state
from rpc import ReadError, Rpc
from test_state import BLOCK_HASH, DEBT, ORACLE, abi_word


def response(request_id, **fields):
    return io.BytesIO(json.dumps({"jsonrpc": "2.0", "id": request_id, **fields}).encode())


def aggregate(value):
    return "0x" + b"".join(map(abi_word, (32, 1, 32, 1, 64, 32, value))).hex()


def at_height(client, block_hash):
    def read(method, params, **options):
        if method == "eth_getBlockByNumber":
            header = {"number": "0x64", "hash": block_hash}
            return options.get("decode", lambda value: value)(header)
        return client(method, params, **options)
    return state.multicall(read, 100, [(DEBT, state.DECIMALS)])


class CacheTest(unittest.TestCase):
    def test_reject_wrong_boolean_and_missing_id(self):
        for reply in ({"id": 99}, {"id": True}, {}):
            with self.subTest(reply=reply), tempfile.TemporaryDirectory() as tmp, patch("rpc.time.sleep"):
                client = Rpc(directory=Path(tmp))
                body = io.BytesIO(json.dumps({**reply, "result": ["other"]}).encode())
                with patch("rpc.urllib.request.urlopen", return_value=body), self.assertRaisesRegex(
                        (ReadError, ValueError), "(?i)id"):
                    client("eth_getLogs", [{}])
                self.assertEqual(list(client.directory.iterdir()), [])

    def test_repeated_id_for_distinct_requests(self):
        with tempfile.TemporaryDirectory() as tmp, patch("rpc.time.sleep"):
            client = Rpc(directory=Path(tmp))
            replies = [response(1, result=["A"]), response(1, result=["A"])]
            with patch("rpc.urllib.request.urlopen", side_effect=replies) as send:
                self.assertEqual(client("eth_getLogs", [{"fromBlock": "0x1"}]), ["A"])
                with self.assertRaisesRegex((ReadError, ValueError), "(?i)id"):
                    client("eth_getLogs", [{"fromBlock": "0x2"}])
                self.assertEqual([json.loads(call.args[0].data)["id"] for call in send.call_args_list], [1, 2])

    def test_warm_cache_rechecks_chain_and_boundaries(self):
        for change in ("chain", measure.FIRST, measure.LAST):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as tmp, patch("rpc.time.sleep"):
                blocks = dict(measure.ANCHORS)
                chain_id = "0x1"

                def send(request, **kwargs):
                    msg = json.loads(request.data)
                    if msg["method"] == "eth_chainId":
                        result = chain_id
                    elif msg["method"] == "eth_getLogs":
                        result = []
                    else:
                        tag = msg["params"][0]
                        height = measure.LAST + 1 if tag == "finalized" else int(tag, 16)
                        result = {"number": hex(height), "hash": blocks.get(height, "0x" + "ff" * 32)}
                    return response(msg["id"], result=result)

                with patch("rpc.urllib.request.urlopen", side_effect=send):
                    self.assertEqual(measure.collect_events(Rpc(directory=Path(tmp))), [])
                    if change == "chain":
                        chain_id = "0x2"
                    else:
                        blocks[change] = "0x" + "11" * 32
                    with self.assertRaises(ValueError):
                        measure.collect_events(Rpc(directory=Path(tmp)))

    def test_same_height_different_hashes(self):
        first, second = ("0x" + digit * 64 for digit in ("a", "b"))
        with tempfile.TemporaryDirectory() as tmp, patch("rpc.time.sleep"):
            client = Rpc(directory=Path(tmp))
            with patch("rpc.urllib.request.urlopen", side_effect=[
                    response(1, result=aggregate(6)), response(2, result=aggregate(18))]) as send:
                self.assertEqual(at_height(client, first), [abi_word(6)])
                self.assertEqual(at_height(client, second), [abi_word(18)])
                self.assertEqual([json.loads(call.args[0].data)["params"][1] for call in send.call_args_list],
                                 [{"blockHash": block_hash, "requireCanonical": True} for block_hash in (first, second)])

    def test_duplicate_header_never_poisoned_cache(self):
        header = {"number": "0x64", "hash": "0x" + "ab" * 32, "transactions": ["0x" + "11" * 32]}
        duplicate = {**header, "transactions": header["transactions"] * 2}
        with (tempfile.TemporaryDirectory() as tmp, patch("rpc.time.sleep"),
              patch("rpc.urllib.request.urlopen", side_effect=[
                  response(1, result=duplicate), response(2, result=header)])):
            client = Rpc(directory=Path(tmp))
            with self.assertRaisesRegex(ValueError, "(?i)duplicate"):
                state.read_header(client, 100)
            self.assertEqual(state.read_header(client, 100), header)

    def test_validate_before_cache_and_recover_bad_entry(self):
        block_hash = "0x" + "ab" * 32
        with tempfile.TemporaryDirectory() as tmp, patch("rpc.time.sleep"):
            client = Rpc(directory=Path(tmp))
            with patch("rpc.urllib.request.urlopen", side_effect=[
                    response(1, result="0x00"), response(2, result=aggregate(6)),
                    response(3, result=aggregate(6))]) as send:
                with self.assertRaises(ValueError):
                    at_height(client, block_hash)
                with self.subTest(case="invalid result not published"):
                    self.assertEqual(list(client.directory.iterdir()), [])
                self.assertEqual(at_height(client, block_hash), [abi_word(6)])
                path, = client.directory.iterdir()
                with gzip.open(path, "wt") as stream:
                    json.dump("0x00", stream)
                with self.assertRaises(ValueError):
                    at_height(Rpc(directory=Path(tmp), offline=True), block_hash)
                self.assertEqual(at_height(client, block_hash), [abi_word(6)])
                self.assertEqual(send.call_count, 3)

    def test_recovered_oracle_after_valid_abi_with_zero_address(self):
        def batch(values):
            offsets, items = [], []
            offset = 32 * len(values)
            for value in values:
                item = abi_word(value is not None) + abi_word(64)
                item += abi_word(0) if value is None else abi_word(32) + abi_word(value)
                offsets.append(abi_word(offset))
                items.append(item)
                offset += len(item)
            return "0x" + (abi_word(32) + abi_word(len(values)) + b"".join(offsets + items)).hex()

        replies = [response(1, result=batch([0, 18, None])),
                   response(2, result=batch([int(ORACLE, 16), 18, None])),
                   response(3, result=batch([0, 10**8, 7]))]
        with (tempfile.TemporaryDirectory() as tmp, patch("rpc.time.sleep"),
              patch("rpc.urllib.request.urlopen", side_effect=replies)):
            client = Rpc(directory=Path(tmp))
            with self.assertRaisesRegex(ValueError, "oracle"):
                state.read_market(client, BLOCK_HASH, [])
            market = state.read_market(client, BLOCK_HASH, [])
            self.assertEqual((market["oracle"], market["assets"][state.WETH]["price"]), (ORACLE, 7))
            self.assertEqual(client.requests, 3)

    def test_transient_replies_and_retry_after_date(self):
        now = 1_700_000_000
        headers = {"Retry-After": formatdate(now + 120, usegmt=True)}
        cases = [(HTTPError("https://example.invalid", 429, "", headers, None), 120),
                 (response(1, error={"code": -32005, "message": "request quota exceeded"}), 2),
                 (io.BytesIO(b'{"result":'), 2), (IncompleteRead(b"{"), 2)]
        cases.extend((HTTPError("https://example.invalid", code, "", {}, None), 2) for code in (408, 500))
        for first, expected in cases:
            with (self.subTest(first=first), tempfile.TemporaryDirectory() as tmp,
                  patch("rpc.time.time", return_value=now), patch("rpc.time.sleep") as sleep,
                  patch("rpc.urllib.request.urlopen", side_effect=[first, response(1, result=[])])):
                client = Rpc(directory=Path(tmp))
                self.assertEqual(client("eth_getLogs", [{}]), [])
                self.assertEqual(client.requests, 2)
                sleep.assert_any_call(expected)

    def test_interrupted_cache_publication(self):
        with (tempfile.TemporaryDirectory() as tmp, patch("rpc.time.sleep"),
              patch("rpc.urllib.request.urlopen", return_value=response(1, result=[])),
              patch.object(Path, "replace", side_effect=OSError("replace failed"))):
            client = Rpc(directory=Path(tmp))
            with self.assertRaisesRegex(OSError, "replace failed"):
                client("eth_getLogs", [{}])
            self.assertEqual(list(client.directory.iterdir()), [])

    def test_same_log_range_is_cached_separately_for_each_endpoint(self):
        endpoints = ("https://rpc.mevblocker.io/archive", "https://eth.drpc.org")
        params = [{"fromBlock": hex(20_460_000), "toBlock": hex(20_460_049)}]
        replies = [
            response(1, result=[{"transactionIndex": "0x19"}]),
            response(1, result=[{"transactionIndex": "0x1a"}]),
        ]
        with tempfile.TemporaryDirectory() as tmp, patch("rpc.time.sleep"):
            directory = Path(tmp)
            with patch("rpc.urllib.request.urlopen", side_effect=replies) as send:
                first, second = (Rpc(url, directory=directory) for url in endpoints)
                self.assertEqual(first("eth_getLogs", params), [{"transactionIndex": "0x19"}])
                self.assertEqual(second("eth_getLogs", params), [{"transactionIndex": "0x1a"}])
                self.assertEqual([call.args[0].full_url for call in send.call_args_list], list(endpoints))

            for url, index in zip(endpoints, ("0x19", "0x1a")):
                replay = Rpc(url, offline=True, directory=directory)
                self.assertEqual(replay("eth_getLogs", params), [{"transactionIndex": index}])
                self.assertEqual(replay.requests, 0)

    def test_rate_limit_then_cache_replay(self):
        unavailable = HTTPError("https://example.invalid", 429, "Too many requests", {"Retry-After": "4"}, None)
        responses = [unavailable, io.BytesIO(b'{"jsonrpc":"2.0","id":1,"result":[]}')]
        with tempfile.TemporaryDirectory() as tmp, patch("rpc.time.sleep") as sleep:
            directory = Path(tmp)
            params = [{"fromBlock": "0x1", "toBlock": "0x2"}]
            with patch("rpc.urllib.request.urlopen", side_effect=responses):
                live = Rpc(directory=directory)
                self.assertEqual(live("eth_getLogs", params), [])
                self.assertEqual(live.requests, 2)
            sleep.assert_any_call(4)
            replay = Rpc(offline=True, directory=directory)
            self.assertEqual(replay("eth_getLogs", params), [])
            with self.assertRaises(ReadError):
                replay("eth_getLogs", [{"fromBlock": "0x3", "toBlock": "0x4"}])
            self.assertEqual(replay.requests, 0)


if __name__ == "__main__":
    unittest.main()
