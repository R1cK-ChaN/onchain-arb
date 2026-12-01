"""Store one read-only RPC query and its HTTP attempts in a window's recording."""

import gzip
import hashlib
import json
import os
import tempfile
import zlib
from pathlib import Path
from urllib.parse import urlsplit


class MissingEvidence(Exception):
    """An offline replay cannot use a missing, damaged or unfinished recording."""


def atomic_write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        try:
            tmp.write(data)
            tmp.close()
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


class RequestRecord:
    def __init__(self, root, url, query, anchor):
        host = urlsplit(url).netloc
        self.identity = dict(provider=host, query=query, anchor=anchor)
        key = hashlib.sha256(json.dumps(self.identity, sort_keys=True).encode()).hexdigest()
        self.path = root / host / f"{query['method']}-{key}" / "request.json"
        self.attempts = []
        if self.path.exists():
            try:
                saved = json.loads(self.path.read_bytes())
                attempts = saved.pop("attempts")
                if saved != self.identity or not isinstance(attempts, list):
                    raise ValueError("request identity or attempts do not match")
                self.attempts = attempts
            except (ValueError, KeyError, TypeError, OSError) as exc:
                raise MissingEvidence(f"invalid record {self.path}: {exc}") from exc

    def body_path(self, number):
        return self.path.parent / f"attempt-{number}.body.gz"

    def save(self, attempt, raw):
        number = len(self.attempts) + 1
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if raw is not None:
            atomic_write(self.body_path(number), gzip.compress(raw, compresslevel=4, mtime=0))
        attempt["number"] = number
        attempt["body_sha256"] = None if raw is None else hashlib.sha256(raw).hexdigest()
        self.attempts.append(attempt)
        record = dict(self.identity, attempts=self.attempts)
        atomic_write(self.path, (json.dumps(record, indent=2) + "\n").encode())

    def last_reply(self):
        if not self.attempts:
            raise MissingEvidence(f"missing recorded request {self.path}")
        attempt = self.attempts[-1]
        try:
            number = attempt["number"]
            if number != len(self.attempts):
                raise ValueError("attempt number does not match")
            digest = attempt["body_sha256"]
            raw = None
            if digest is not None:
                raw = gzip.decompress(self.body_path(number).read_bytes())
                if hashlib.sha256(raw).hexdigest() != digest:
                    raise ValueError("reply digest does not match")
            return attempt, raw
        except (OSError, EOFError, KeyError, TypeError, ValueError, zlib.error) as exc:
            raise MissingEvidence(f"invalid saved reply for {self.path}: {exc}") from exc
