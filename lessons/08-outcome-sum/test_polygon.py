import unittest
from unittest.mock import patch

import polygon


def abi(*values):
    return "0x" + "".join(map(polygon.word, values))


class PolygonTests(unittest.TestCase):
    def test_multicall_requires_each_exact_word_from_its_own_result(self):
        encoded = abi(32, 2, 64, 192, 1, 64, 32, 413, 1, 64, 32, 908)
        self.assertEqual(polygon.single_words(encoded, 2), [413, 908])
        for broken in [encoded[:-2], encoded + "00",
                       abi(32, 2, 64, 64, 1, 64, 32, 413, 1, 64, 32, 908),
                       abi(32, 2, 64, 192, 1, 64, 32, 413, 0, 64, 32, 0)]:
            with self.assertRaises(ValueError):
                polygon.single_words(broken, 2)

    def test_getter_arguments_and_hash_pinning(self):
        group = "0x" + polygon.word(256)
        question = "0x" + polygon.word(257)
        condition = "0x" + polygon.word(999)
        block_hash = "0x" + "7" * 64
        event = {
            "id": "123", "title": "Example", "negRisk": True, "negRiskMarketID": group,
            "markets": [{"id": "12", "questionID": question, "conditionId": condition,
                         "negRiskMarketID": group, "version": "v1", "outcomes": ["No", "Yes"],
                         "clobTokenIds": ["1234", "896"]}],
        }

        def fake_rpc(store, label, method, params):
            if method == "eth_getBlockByNumber":
                self.assertEqual(params, ["0x37", False])
                return {"number": "0x37", "hash": block_hash, "timestamp": "0x0"}
            self.assertEqual(method, "eth_call")
            call, pin = params
            self.assertEqual(call["to"], polygon.MULTICALL)
            self.assertEqual(pin, {"blockHash": block_hash, "requireCanonical": True})
            if "events" in label:
                self.assertIn("2582cb5e" + group[2:], call["data"])
                values = [int(v, 16) if isinstance(v, str) else v for _, _, _, v in polygon.WIRING]
                values += [2, 7, 1]
            elif "payouts" in label:
                self.assertIn("0504c814" + condition[2:] + polygon.word(1), call["data"])
                values = [0, 1]
            else:
                self.assertIn("752b5ba5" + question[2:] + polygon.word(1), call["data"])
                self.assertIn("dd34de67" + condition[2:], call["data"])
                values = [999, 899, 1]  # Deliberately disagree with the Gamma YES ID.
            offsets = [32 * (len(values) + 4 * i) for i in range(len(values))]
            return abi(32, len(values), *offsets, *(v for n in values for v in [1, 64, 32, n]))

        with patch("polygon.rpc", side_effect=fake_rpc):
            result = polygon.state_at(None, 55, [event])
        row, = result["identifiedEvents"]
        self.assertEqual(row["feeBps"], 7)
        self.assertEqual(row["resolvedQuestions"], [{"index": 1, "numerators": [0, 1], "denominator": 1}])
        self.assertEqual((row["matchingConditions"], row["matchingYesIds"]), (1, 0))
        self.assertEqual(row["identifierDifferences"][0]["adapterYes"], "899")
        event["markets"][0]["questionID"] = "0x" + polygon.word(513)
        with self.assertRaises(ValueError):
            polygon.event_questions(event)
