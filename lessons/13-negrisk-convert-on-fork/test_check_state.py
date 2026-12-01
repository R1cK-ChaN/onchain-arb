"""Check the hash-pinned adapter measurement using hand-built Multicall3 replies."""

import unittest
from unittest.mock import Mock

import check_state


def abi_words(values):
    return "0x" + "".join(f"{value:064x}" for value in values)


class StateTests(unittest.TestCase):
    def test_rejects_wrong_count_offsets_and_failed_subcalls(self):
        # For two one-word results, the two tuples start at bytes 64 and 192.
        words = [32, 2, 64, 192, 1, 64, 32, 17, 1, 64, 32, 29]
        self.assertEqual(check_state.result_words(abi_words(words), 2), [17, 29])
        for index, wrong in ((0, 0), (1, 3), (2, 96), (3, 64), (4, 0), (9, 32), (10, 31)):
            with self.subTest(index=index):
                bad = list(words)
                bad[index] = wrong
                with self.assertRaises(ValueError):
                    check_state.result_words(abi_words(bad), 2)
        with self.assertRaises(ValueError):
            check_state.result_words(abi_words(words[:-1]), 2)

    def test_sends_one_hash_pinned_call_and_compares_all_identifiers(self):
        yes, no = 2**255 + 1, 2**255 + 2
        question = {"questionId": abi_words([256]), "conditionId": abi_words([16]),
                    "yesToken": str(yes), "noToken": str(no)}
        event = {"block": 100, "blockHash": "0x" + "ab" * 32, "eventId": "42",
                 "marketId": abi_words([256]), "questionCount": 1, "questions": [question]}
        # Seven reads: count, determined, fee, condition, YES, NO, denominator.
        words = [32, 7, 224, 352, 480, 608, 736, 864, 992]
        for value in (1, 0, 12, 16, yes, no, 0):
            words.extend([1, 64, 32, value])
        evidence = Mock()
        evidence.request.return_value = ({"jsonrpc": "2.0", "id": 1, "result": abi_words(words)}, "unused timestamp")
        result = check_state.measure(event, evidence, "https://example.org")
        evidence.request.assert_called_once()
        url, request = evidence.request.call_args.args
        self.assertEqual(url, "https://example.org")
        self.assertEqual(request["method"], "eth_call")
        tx, block = request["params"]
        self.assertEqual(block, {"blockHash": event["blockHash"]})
        self.assertEqual(tx["to"], check_state.MULTICALL)
        self.assertTrue(tx["data"].startswith("0x82ad56cb" + abi_words([32, 7])[2:]))
        self.assertEqual(result["questions"], [{**question, "payoutDenominator": 0}])
        self.assertEqual((result["questionCount"], result["determined"], result["feeBips"]), (1, False, 12))
        for field, wrong in (("conditionId", abi_words([17])), ("yesToken", str(no)), ("noToken", str(yes))):
            with self.subTest(field=field):
                candidate = {**event, "questions": [{**question, field: wrong}]}
                with self.assertRaisesRegex(ValueError, "identifiers differ"):
                    check_state.measure(candidate, evidence, "https://example.org")


if __name__ == "__main__":
    unittest.main()
