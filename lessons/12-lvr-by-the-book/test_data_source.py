"""Offline checks for gaps in source data and a rate-limited request."""

import io
import json
import unittest
import urllib.error
from unittest.mock import patch

import data_source


class DataSourceTest(unittest.TestCase):
    def test_stream_cannot_skip_a_block_even_if_the_other_block_has_no_logs(self):
        page = b'{"header":{"number":91,"timestamp":120}}\n{"header":{"number":93,"timestamp":144}}'
        with patch.object(data_source, "read_url", return_value=page):
            with self.assertRaisesRegex(RuntimeError, "92"):
                data_source.chain_rows(91, 93)

    def test_binance_rejects_a_short_page_and_a_duplicate_second(self):
        row = [1000, "2000.00", "2000.00", "2000.00", "2000.00"]
        for rows in ([row], [row, row]):
            with self.subTest(rows=rows), patch.object(
                data_source, "read_url", return_value=json.dumps(rows).encode()
            ):
                with self.assertRaisesRegex(RuntimeError, "Binance"):
                    data_source.price_page(1, 2)

    def test_rate_limit_honors_retry_after_before_reading_again(self):
        url = "https://example.invalid/"
        limited = urllib.error.HTTPError(url, 429, "Rate limit", {"Retry-After": "13"}, None)
        with patch("data_source.urllib.request.urlopen", side_effect=[limited, io.BytesIO(b"ok")]) as open_url:
            with patch("data_source.time.sleep") as sleep:
                self.assertEqual(data_source.read_url(url), b"ok")
        sleep.assert_called_once_with(13)
        self.assertEqual(open_url.call_count, 2)


if __name__ == "__main__":
    unittest.main()
