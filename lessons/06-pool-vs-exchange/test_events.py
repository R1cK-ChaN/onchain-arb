"""Offline checks for reading Sync and Swap logs from a pinned window."""

import unittest
from unittest.mock import Mock

import markout

USDC = 10**6
WETH = 10**18
SYNC = "0x1c411e9a96e071241c2f21f7726b17ae89e3cab4c78be50e062b03a9fffbbad1"
SWAP = "0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822"


def log(topic, block, timestamp, index, amounts):
    return {
        "blockNumber": hex(block),
        "blockTimestamp": hex(timestamp),
        "transactionIndex": "0x4",
        "logIndex": hex(index),
        "topics": [topic],
        "data": "0x" + "".join(f"{amount:064x}" for amount in amounts),
    }


def read_window(logs, end):
    rpc = Mock()
    rpc.call.return_value = [row for row in reversed(logs) if int(row["blockNumber"], 16) <= end]
    result = markout.fetch_events(rpc, 10, end, 100)
    rpc.call.assert_called_once_with("eth_getLogs", [{
        "address": markout.POOL, "topics": [[SYNC, SWAP]], "fromBlock": "0xa", "toBlock": hex(end),
    }])
    return result


class EventTest(unittest.TestCase):
    def test_first_swap_and_both_post_swap_reserves_survive_the_window_boundary(self):
        logs = [
            log(SYNC, 10, 100, 2, (2_002_010 * USDC, 999 * WETH)),
            log(SWAP, 10, 100, 3, (2_010 * USDC, 0, 0, WETH)),
            log(SYNC, 11, 112, 4, (2_000_020 * USDC, 1_000 * WETH)),
            log(SWAP, 11, 112, 5, (0, WETH, 1_990 * USDC, 0)),
        ]
        expected = [(100, 2_010 * USDC, -WETH), (112, -1_990 * USDC, WETH)]
        for count in (1, 2):
            with self.subTest(count=count):
                syncs, swaps = read_window(logs, end=9 + count)
                self.assertEqual([s["timestamp"] for s in syncs], [100, 112][:count])
                self.assertEqual((syncs[0]["usdc"], syncs[0]["weth"]), (2_002_010 * USDC, 999 * WETH))
                self.assertEqual(
                    [(s["timestamp"], s["usdc"], s["weth"]) for s in swaps], expected[:count]
                )

    def test_same_token_flash_repayment_and_plain_sync(self):
        reserve = 2_000_000 * USDC
        logs = [
            log(SYNC, 10, 100, 2, (reserve, 1_000 * WETH)),
            log(SYNC, 11, 112, 3, (reserve + 3, 1_000 * WETH)),
            log(SWAP, 11, 112, 4, (1_000, 0, 997, 0)),
        ]
        syncs, swaps = read_window(logs, end=11)
        self.assertEqual((len(syncs), len(swaps)), (2, 1))
        swap, = swaps
        self.assertEqual((swap["tx_index"], swap["usdc"], swap["weth"]), (4, 3, 0))
        self.assertEqual(markout.fee_paid(swap, 2_000 * USDC), 3)


if __name__ == "__main__":
    unittest.main()
