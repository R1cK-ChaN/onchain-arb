import io
import json
import unittest
from unittest.mock import patch

from local_fork import local_request


class LocalSendTest(unittest.TestCase):
    sender = "0x" + "ab" * 20
    local_url = "http://127.0.0.1:8645"

    def send(self, url, sender):
        return local_request(url, {self.sender}, "eth_sendTransaction", {"from": sender})

    def test_non_loopback_or_ambiguous_url_never_connects(self):
        urls = [
            "http://198.51.100.7:8645", "http://localhost:8645", "http://127.0.0.1:8645@elsewhere.test",
            "http://127.0.0.1:8645.example.test", "http://127.0.0.1:0", "http://127.0.0.1:65536",
        ]
        with patch("local_fork.http.client.HTTPConnection") as connect:
            for url in urls:
                with self.subTest(url=url), self.assertRaisesRegex(ValueError, "loopback"):
                    self.send(url, self.sender)
            connect.assert_not_called()

    def test_foreign_sender_never_connects(self):
        with patch("local_fork.http.client.HTTPConnection") as connect:
            with self.assertRaisesRegex(ValueError, "generated accounts"):
                self.send(self.local_url, "0x" + "cd" * 20)
            connect.assert_not_called()

    def test_accepts_generated_sender_and_does_not_follow_redirects(self):
        with patch("local_fork.http.client.HTTPConnection") as connect:
            connection = connect.return_value
            tx_hash = "0x" + "12" * 32
            response = io.BytesIO(json.dumps({"id": 1, "result": tx_hash}).encode())
            response.status = 200
            connection.getresponse.return_value = response
            self.assertEqual(self.send(self.local_url, self.sender), tx_hash)
            connect.assert_called_once_with("127.0.0.1", 8645, timeout=120)

            response.status = 307
            with self.assertRaisesRegex(RuntimeError, "307"):
                self.send(self.local_url, self.sender)
            self.assertEqual(connection.request.call_count, 2)


if __name__ == "__main__":
    unittest.main()
