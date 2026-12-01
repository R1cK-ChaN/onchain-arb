import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import roster_check
from test_fee_band import event, market


class RosterCheckTest(unittest.TestCase):
    def test_changed_minimum_and_missing_event_survive_replay(self):
        first = event([market(11, orderMinSize=5), market(21, orderMinSize=5)])
        second = event([market(31), market(41)], id="2")
        changed = event([market(11, orderMinSize=10), market(21, orderMinSize=5)])

        def reply(request, attempt):
            attempt["http_status"] = 200
            rows = [first, second] if "active=true" in request.full_url else [changed]
            return json.dumps(rows).encode()

        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "run.json").write_text(json.dumps({
                "events": 2, "complete": True, "polls": [{"ended_ms": 1}],
            }))
            with patch("book_evidence.read_body", side_effect=reply) as http:
                roster_check.books.listed_page(0, roster_check.Evidence(directory))
                live = roster_check.check(directory, False)
                self.assertEqual(http.call_count, 2)
            self.assertEqual(live["changed_fields"], {"1": ["minima"], "2": ["event missing"]})
            self.assertEqual(live["matching_events"], 0)
            with patch("book_evidence.open_request", side_effect=AssertionError):
                self.assertEqual(roster_check.check(directory, True), live)


if __name__ == "__main__":
    unittest.main()
