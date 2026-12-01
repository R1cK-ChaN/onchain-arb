import unittest
from unittest.mock import Mock, patch

import measure
from rpc import ReadError
from test_state import make_log


def client(replies, url="primary"):
    replies = iter(replies)

    def read(method, params, *, fresh=False, decode=lambda value: value):
        return decode(next(replies))

    return Mock(url=url, side_effect=read)


class ScanTest(unittest.TestCase):
    def test_empty_object_is_not_a_log_page(self):
        heads = [{"number": hex(measure.LAST)}] + [
            {"number": hex(height), "hash": block_hash} for height, block_hash in measure.ANCHORS.items()]
        primary = client(["0x1", *heads, {}, {}, {}, {}])
        secondary = client(["0x1", *heads, [], [], [], []], "secondary")
        with self.assertRaisesRegex(ValueError, "log|page"):
            measure.measure(primary, secondary)

    def test_scan_checks_chain_finality_and_both_boundaries(self):
        bounds = {100: "0x" + "ab" * 32, 150: "0x" + "ef" * 32}
        with (patch.object(measure, "FIRST", 100), patch.object(measure, "LAST", 150),
              patch.object(measure, "ANCHORS", bounds)):
            heads = [{"number": hex(150)}, {"number": hex(100), "hash": bounds[100]},
                     {"number": hex(150), "hash": bounds[150]}]
            for replies in (["0x2"], ["0x1", {"number": hex(149)}],
                            ["0x1", heads[0], {**heads[1], "hash": "wrong"}],
                            ["0x1", *heads[:2], {**heads[2], "hash": "wrong"}]):
                with self.subTest(replies=replies), self.assertRaises(ValueError):
                    measure.collect_events(client(replies))
            logs = [{**make_log(), "blockNumber": hex(b), "blockHash": bounds[b]} for b in bounds]
            endpoint = client(["0x1", *heads, [logs[0]], [logs[1]]])
            self.assertEqual([e["block"] for e in measure.collect_events(endpoint)], [100, 150])
            queries = [call.args[1][0] for call in endpoint.call_args_list
                       if call.args[0] == "eth_getLogs"]
            self.assertEqual([(q["fromBlock"], q["toBlock"]) for q in queries],
                             [(hex(100), hex(149)), (hex(150), hex(150))])

    def test_second_scan_must_agree_before_reporting_two_sources(self):
        primary, secondary = Mock(url="first"), Mock(url="second")
        with patch.object(measure, "collect_events", side_effect=[[], []]) as scan:
            report = measure.measure(primary, secondary)
            self.assertEqual([args[0] for args, _ in scan.call_args_list], [primary, secondary])
            self.assertEqual(report["log_sources"], ["first", "second"])
        event = measure.decode_event(make_log())
        different_position = {**event, "tx_index": event["tx_index"] + 1}
        with (patch.object(measure, "collect_events", side_effect=[[event], [different_position]]),
              self.assertRaisesRegex(ValueError, "disagree")):
            measure.measure(primary, secondary)
        with patch.object(measure, "collect_events", side_effect=[[], ReadError("unavailable")]):
            report = measure.measure(primary, secondary)
            self.assertEqual(report["log_sources"], ["first"])
            self.assertEqual(report["log_check_error"], "unavailable")
