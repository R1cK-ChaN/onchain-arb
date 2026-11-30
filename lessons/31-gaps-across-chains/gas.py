"""Gas budget for one pre-approved WETH/USDC swap at a pinned block."""

EXECUTION_GAS = 150_000
BASE_UNSIGNED_BYTES = 300
ARB_COMPRESSED_BYTES = 240

BASE_ORACLE = "0x420000000000000000000000000000000000000f"
ARB_GAS_INFO = "0x000000000000000000000000000000000000006c"
BASE_FJORD = 1720627201  # Mainnet activation times in Unix seconds (PF-189).
BASE_ISTHMUS = 1746806401


def gas_calls(chain, block_time):
    """Additional read-only calls for the pool's Multicall3 batch."""
    if chain == "ethereum":
        return []
    if chain == "base":
        if block_time < BASE_FJORD:
            raise ValueError("Base byte-length L1 fee estimate requires a block from Fjord onward")
        calls = [
            (BASE_ORACLE, f"0xf1c7a58b{BASE_UNSIGNED_BYTES:064x}"),  # getL1FeeUpperBound
        ]
        if block_time >= BASE_ISTHMUS:
            calls.append((BASE_ORACLE, f"0x275aedd2{EXECUTION_GAS:064x}"))  # getOperatorFee
        return calls
    if chain == "arbitrum":
        return [(ARB_GAS_INFO, "0x41b247a8")]  # getPricesInWei
    raise ValueError(f"unknown chain {chain!r}")


def _uints(result, count):
    if not result.startswith("0x") or len(result) != 2 + 64 * count:
        raise ValueError(f"expected {count} ABI words from the gas oracle")
    return [int(result[i:i + 64], 16) for i in range(2, len(result), 64)]


def gas_cost(chain, base_fee_wei, gas_results, block_time):
    """Total modeled wei at zero priority fee, including rollup data fees."""
    if base_fee_wei <= 0:
        raise ValueError("expected a positive block base fee")
    if len(gas_results) != len(gas_calls(chain, block_time)):
        raise ValueError(f"incomplete gas oracle results for {chain}")
    execution = EXECUTION_GAS * base_fee_wei
    if chain == "base":
        return execution + sum(_uints(result, 1)[0] for result in gas_results)
    if chain == "arbitrum":
        prices = _uints(gas_results[0], 6)
        # Nitro converts the posting charge to whole L2 gas units, rounding down.
        posting_gas = ARB_COMPRESSED_BYTES * prices[1] // base_fee_wei
        return execution + posting_gas * base_fee_wei
    return execution
