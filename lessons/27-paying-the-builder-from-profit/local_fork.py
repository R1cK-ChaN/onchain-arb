"""Run the measurement against a private Anvil process with two local accounts."""

import http.client
import json
import re
import shutil
import socket
import subprocess
import tempfile
import time
from contextlib import closing, contextmanager
from pathlib import Path

from fork_cache import BLOCK, BLOCK_HASH


def binary(name):
    return shutil.which(name) or str(Path.home() / ".foundry/bin" / name)


def loopback_port(url):
    # Both the read cache and Anvil bind to this literal IPv4 address.
    match = re.fullmatch(r"http://127\.0\.0\.1:([0-9]+)", url)
    if not match or not 0 < int(match[1]) < 65536:
        raise ValueError("Expected an HTTP RPC URL on the numeric loopback address")
    return int(match[1])


def local_request(url, accounts, method, *params):
    port = loopback_port(url)
    if method == "eth_sendTransaction" and params[0]["from"].lower() not in accounts:
        raise ValueError("Transaction sender is not one of this fork's generated accounts")
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
    # A direct connection neither uses environment proxies nor follows redirects.
    with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=120)) as connection:
        connection.request("POST", "/", body, {"Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status != 200:
            raise RuntimeError(f"Local {method} returned HTTP {response.status}")
        reply = json.load(response)
    if type(reply.get("id")) is not int or reply["id"] != 1 or "result" not in reply:
        raise RuntimeError(f"Local {method} failed: {reply.get('error', 'unexpected response')}")
    return reply["result"]


@contextmanager
def local_anvil(endpoint):
    loopback_port(endpoint)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory() as directory:
        ipc = Path(directory) / "lesson.ipc"
        command = [
            binary("anvil"), "--quiet", "--ipc", str(ipc), "--host", "127.0.0.1", "--port", str(port),
            "--accounts", "2", "--balance", "20", "--mnemonic-random", "--chain-id", "31337",
            "--hardfork", "prague", "--order", "fifo", "--no-mining", "--fork-url", endpoint,
            "--fork-block-number", str(BLOCK), "--no-storage-caching", "--no-fork-node-info", "--no-bal",
        ]
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            deadline = time.monotonic() + 120
            while not ipc.is_socket():
                if process.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError("Anvil did not open its private socket")
                time.sleep(0.1)

            # The private socket belongs to this child. Match its fresh accounts
            # to the HTTP listener before allowing the first state change.
            ipc_accounts = json.loads(subprocess.check_output(
                [binary("cast"), "rpc", "--rpc-url", str(ipc), "eth_accounts"], text=True,
            ))
            accounts = {address.lower() for address in ipc_accounts}

            def rpc(method, *params):
                if process.poll() is not None:
                    raise RuntimeError("The local Anvil process has exited")
                return local_request(url, accounts, method, *params)

            if len(accounts) != 2 or rpc("eth_accounts") != ipc_accounts:
                raise RuntimeError("Loopback listener does not match the generated Anvil accounts")
            if rpc("eth_chainId") != hex(31337) or rpc("eth_blockNumber") != hex(BLOCK):
                raise RuntimeError("Unexpected local chain or fork height")
            header = rpc("eth_getBlockByNumber", hex(BLOCK), False)
            if header["number"] != hex(BLOCK) or header["hash"] != BLOCK_HASH:
                raise RuntimeError("The fork header differs from the pinned mainnet block")
            yield rpc
        finally:
            process.terminate()
            process.wait(timeout=15)
