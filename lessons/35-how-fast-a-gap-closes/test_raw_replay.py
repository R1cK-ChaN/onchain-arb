"""Run a two-block measurement from hand-made HTTP replies, then disable HTTP."""

import io
import json
import unittest
import urllib.error
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import chain
from measure import measure
from test_evidence import Reply
from test_pools import address_word, reserve_words
from test_replay import address, log


def aggregate(items):
    offset = 32 * len(items)
    offsets, tuples = [], []
    for data in items:  # All three getter replies consist of whole ABI words.
        offsets.append(chain.word(offset))
        entry = chain.word(1) + chain.word(64) + chain.word(len(data)) + data.hex()
        tuples.append(entry)
        offset += len(entry) // 2
    return "0x" + chain.word(32) + chain.word(len(items)) + "".join(offsets + tuples)


class TwoBlockProvider:
    def __init__(self, defect=None):
        self.defect = defect
        self.header_batches = 0
        self.factories, self.opening, self.closing, self.logs = [], [], [], []
        for symbol, token in chain.TOKENS.items():
            for venue in chain.FACTORIES:
                pool = chain.USDC_POOLS[venue] if symbol == "USDC" else address(100 + len(self.factories))
                self.factories.append(address_word(pool))
                tokens = sorted((token, chain.WETH))
                initial = [chain.MIN_WETH if t == chain.WETH else 1000 for t in tokens]
                self.opening.extend([*map(address_word, tokens), reserve_words(initial)])
                final = initial
                if symbol == "USDC":
                    # Each venue takes ten USDC units and pays one WETH. The first
                    # swap opens the gap in block 10. The other closes it in 11.
                    block = 10 if venue == "Uniswap V2" else 11
                    final = (1010, 99 * 10**18)
                    self.logs.extend([
                        dict(log(pool, block, 2, 4, chain.SYNC_TOPIC, final), blockHash=hex(block)),
                        dict(log(pool, block, 2, 5, chain.SWAP_TOPIC, (10, 0, 0, 10**18)),
                             blockHash=hex(block)),
                    ])
                self.closing.append(reserve_words(final))

    def __call__(self, request, timeout):
        payload = json.loads(request.data)
        batch = isinstance(payload, list)
        messages = payload if batch else [payload]
        if messages[0]["method"] == "eth_chainId":
            self.header_batches += 1
        replies = [{"id": m["id"], "jsonrpc": "2.0",
                    "result": self.result(m["method"], m["params"], request.full_url)} for m in messages]
        return Reply(json.dumps(list(reversed(replies)) if batch else replies[0], indent=1).encode())

    def result(self, method, params, url):
        if method == "eth_chainId":
            return "0x1"
        if method == "eth_getBlockByNumber":
            n = 12 if params[0] == "finalized" else int(params[0], 16)
            timestamp = 1 if self.defect == "header" and self.header_batches == 2 else n
            return {"number": hex(n), "hash": hex(n), "parentHash": hex(n - 1), "timestamp": hex(timestamp)}
        if method == "eth_call":
            data = params[0]["data"]
            if chain.GET_PAIR in data:
                raw = aggregate(self.factories)
                if self.defect == "offset":
                    return raw[:130] + chain.word(0) + raw[194:]
                return raw
            return aggregate(self.opening if chain.TOKEN0 in data else self.closing)
        if method == "eth_getLogs":
            if self.defect == "logs" and url == chain.CHECK_RPC:
                return self.logs[:-1]
            return self.logs
        if method != "eth_getTransactionReceipt" or params != [self.logs[-1]["transactionHash"]]:
            raise AssertionError(f"unexpected call {method} {params}")
        bloom = 0 if self.defect == "bloom" and url == chain.CHECK_RPC else 1
        return {"transactionHash": params[0], "blockNumber": "0xb", "blockHash": "0xb",
                "transactionIndex": "0x2", "status": "0x1", "from": address(1), "to": address(2),
                "logsBloom": "0x" + f"{bloom:0512x}", "logs": self.logs[-2:]}


@patch("evidence.time.sleep")
class RawReplayTests(unittest.TestCase):
    def test_report_and_boundary_recheck(self, _sleep):
        with TemporaryDirectory() as directory, patch("chain.DATA", Path(directory)):
            provider = TwoBlockProvider()
            with patch("urllib.request.urlopen", side_effect=provider) as send:
                online = measure(10, 11, False)
                self.assertEqual(send.call_count, 9)  # 2 headers + 3 eth_call + 2 logs + 2 receipts.
                self.assertEqual((online["logs"], online["receipts"]), (4, 1))
                episode, = online["episodes"]
                self.assertEqual((episode["opening"]["block"], episode["closing"]["block"]), (10, 11))
                self.assertEqual(episode["closing"]["classification"], "one_pool")
                self.assertEqual(measure(10, 11, False), online)
                self.assertEqual(send.call_count, 10)  # A fresh boundary check on a warm cache.
            with patch("urllib.request.urlopen", side_effect=AssertionError("network access")):
                self.assertEqual(measure(10, 11, True), online)
            self.assertEqual(len(list(Path(directory).rglob("reply.body"))), 10)
            self.assertEqual(len(list(Path(directory).rglob("request.json"))), 10)

    def test_resume_throttled_boundary_recheck(self, sleep):
        provider = TwoBlockProvider()
        limited = False
        clock = 2000.0

        def interrupt_retry(delay):
            nonlocal clock
            if delay > 0.3:
                raise KeyboardInterrupt
            clock += delay

        def send(request, timeout):
            nonlocal limited
            # On the first closing recheck the provider asks us to wait.
            if not limited and provider.header_batches == 1 and b"eth_chainId" in request.data:
                limited = True
                raise urllib.error.HTTPError(request.full_url, 429, "busy", {"Retry-After": "60"}, io.BytesIO(b"busy"))
            return provider(request, timeout)

        def wait(delay):
            nonlocal clock
            clock += delay

        with TemporaryDirectory() as directory, patch("chain.DATA", Path(directory)), \
                patch("evidence.time.time", side_effect=lambda: clock), patch("urllib.request.urlopen", side_effect=send):
            sleep.side_effect = interrupt_retry
            with self.assertRaises(KeyboardInterrupt):
                measure(10, 11, False)
            sleep.reset_mock()
            sleep.side_effect = wait
            online = measure(10, 11, False)
            self.assertAlmostEqual(sleep.call_args_list[0].args[0], 60)
            with patch("urllib.request.urlopen", side_effect=AssertionError("network access")):
                self.assertEqual(measure(10, 11, True), online)
            check, = Path(directory).glob("raw-10-11/boundary-checks/check-*")
            self.assertEqual(len(list(check.rglob("request.json"))), 2)

    def test_offline_repeats_failures_in_saved_replies(self, _sleep):
        for defect, message in (("offset", "Multicall3 item offset"), ("header", "boundary header"),
                                ("logs", "window logs"), ("bloom", "receipt bloom")):
            with self.subTest(defect=defect), TemporaryDirectory() as directory, patch("chain.DATA", Path(directory)):
                with patch("urllib.request.urlopen", side_effect=TwoBlockProvider(defect)):
                    with self.assertRaisesRegex(ValueError, message):
                        measure(10, 11, False)
                with patch("urllib.request.urlopen", side_effect=AssertionError("network access")):
                    with self.assertRaisesRegex(ValueError, message):
                        measure(10, 11, True)


if __name__ == "__main__":
    unittest.main()
