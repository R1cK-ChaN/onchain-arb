import unittest

from flows import DEPOSIT, TRANSFER, WETH, WITHDRAWAL, actor_flows


SENDER, BOT, POOL, RECIPIENT, TOKEN = [f"0x{i:040x}" for i in range(1, 6)]


def log(token, topic, addresses, amount):
    return {
        "address": token, "topics": [topic] + ["0x" + a[2:].zfill(64) for a in addresses],
        "data": f"0x{amount:064x}",
    }


def transfer(path, sender, recipient, amount, children=0):
    return {
        "type": "call", "traceAddress": path, "subtraces": children,
        "action": {"callType": "call", "from": sender, "to": recipient, "value": hex(amount)},
    }


class FlowTest(unittest.TestCase):
    def setUp(self):
        self.identity = {"transactionHash": "0x" + "ab" * 32, "blockHash": "0x" + "12" * 32,
                         "transactionIndex": "0x19", "blockNumber": hex(20_460_019)}
        self.receipt = {
            "status": "0x1", "from": SENDER, "to": BOT, "gasUsed": "0x3", "effectiveGasPrice": "0xc",
            **self.identity, "logsBloom": "0x" + "00" * 256, "logs": [],
        }

    def set_logs(self, logs):
        self.receipt["logs"] = [{**self.identity, "logIndex": hex(index), **row}
                                for index, row in enumerate(logs)]
        self.receipt["logsBloom"] = "0x" + "01" * 256

    def test_removed_actor_transfer(self):
        self.set_logs([{**log(TOKEN, TRANSFER, [POOL, BOT], 11), "logIndex": "0x42", "removed": True}])
        with self.assertRaisesRegex(ValueError, "removed"):
            actor_flows(self.receipt, None, [BOT])

    def test_wrapping_swapping_and_direct_payment(self):
        self.set_logs([
            log(TOKEN, TRANSFER, [POOL, BOT], 73),
            log(TOKEN, TRANSFER, [BOT, SENDER], 7),
            log(TOKEN, TRANSFER, [BOT, POOL], 62),
            log(WETH, DEPOSIT, [BOT], 99),
            log(WETH, TRANSFER, [BOT, POOL], 92),
            log(WETH, WITHDRAWAL, [BOT], 7),
        ])
        trace = [
            transfer([], SENDER, BOT, 99, children=4),
            transfer([0], BOT, WETH, 99), transfer([1], WETH, BOT, 7),
            transfer([2], BOT, RECIPIENT, 4), {**transfer([3], BOT, POOL, 400), "error": "Reverted"},
        ]
        self.assertEqual(actor_flows(self.receipt, trace, [BOT, BOT]), {TOKEN: 11, "ETH": -92 - 4 - 36})

    def test_retained_weth_and_missing_native_trace(self):
        self.set_logs([
            log(WETH, DEPOSIT, [BOT], 111), log(WETH, WITHDRAWAL, [BOT], 11),
            log(TOKEN, DEPOSIT, [BOT], 200), log(WETH, DEPOSIT, [POOL], 50),
            log(TOKEN, TRANSFER, [POOL, BOT, SENDER], 42),
        ])
        trace = [
            transfer([], SENDER, BOT, 100, children=2),
            transfer([0], BOT, WETH, 111), transfer([1], WETH, BOT, 11),
        ]
        self.assertEqual(actor_flows(self.receipt, trace, [BOT]), {WETH: 100, "ETH": -136})
        self.assertEqual(actor_flows(self.receipt, None, [BOT]), {WETH: 100, "ETH": None})

    def test_raw_units_internal_transfer_and_external_payout(self):
        amount = 2**240 + 1
        self.set_logs([
            log(TOKEN, TRANSFER, [BOT, POOL], amount), log(TOKEN, TRANSFER, [SENDER, BOT], amount),
        ])
        trace = [transfer([], SENDER, BOT, 10000, children=1), transfer([0], BOT, RECIPIENT, 582)]
        self.assertEqual(actor_flows(self.receipt, trace, [BOT]), {TOKEN: -amount, "ETH": -582 - 36})

    def test_actor_is_fee_recipient(self):
        self.receipt.update({"type": "0x3", "blobGasUsed": "0x10", "blobGasPrice": "0x2"})
        trace = [transfer([], SENDER, BOT, 0)]
        block = {"miner": SENDER, "baseFeePerGas": "0x9"}
        self.assertEqual(actor_flows(self.receipt, trace, [BOT], block), {"ETH": -36 - 32 + 9})


if __name__ == "__main__":
    unittest.main()
