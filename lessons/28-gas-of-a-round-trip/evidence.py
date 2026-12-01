"""Save the local RPC calls in order, including calls at repeated fork heights."""

from contextlib import contextmanager
import gzip
import json
from pathlib import Path
import tempfile


@contextmanager
def record(path, bytecodes, rpc):
    # Keep a failed run's evidence without replacing the last complete recording.
    with (
        tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + ".", suffix=".partial.gz",
                                    delete=False) as pending,
        gzip.open(pending, "wt", encoding="utf-8", compresslevel=3) as stream,
    ):
        def append(row):
            stream.write(json.dumps(row, separators=(",", ":")) + "\n")

        append({"deployment_bytecodes": bytecodes})

        def call(method, params):
            result = rpc(method, params)
            append({"method": method, "params": params, "result": result})
            return result

        yield call
    Path(pending.name).replace(path)


@contextmanager
def replay(path):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        bytecodes = json.loads(stream.readline())["deployment_bytecodes"]

        def call(method, params):
            line = stream.readline()
            if not line:
                raise ValueError(f"missing evidence for {method}")
            row = json.loads(line)
            if (row["method"], row["params"]) != (method, params):
                raise ValueError(f"saved request differs from expected {method}")
            return row["result"]

        yield call, bytecodes
        if stream.readline():
            raise ValueError("unexpected additional RPC evidence after the last trial")
