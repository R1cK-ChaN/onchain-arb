"""Value one hypothetical trade to the fee-band edge, using PF-3 and PF-4."""

from dataclasses import dataclass
from fractions import Fraction

WETH_UNIT = 10**18
FEE_FACTOR, FEE_DEN = 997, 1000  # PF-4


@dataclass(frozen=True)
class Trade:
    """Trader flows in micro-USDC and wei (received is positive), and net micro-USDC."""

    usdc: int
    weth: int
    profit: Fraction


def _edge_amounts(reserve_in, reserve_out, value_in, value_out):
    """First input that brings the fee-adjusted marginal exchange value down to one."""
    def output(paid):
        effective = paid * FEE_FACTOR
        return effective * reserve_out // (FEE_DEN * reserve_in + effective)

    # At the edge, 997 * remaining output value = 1000 * new input value.
    # Holding the output reserve constant gives an upper bound on the input.
    in_weight = FEE_DEN * value_in
    out_weight = FEE_FACTOR * value_out
    if reserve_out * out_weight <= reserve_in * in_weight:
        return 0, 0
    low = 0
    high = reserve_out * out_weight // in_weight - reserve_in + 1
    while low + 1 < high:
        mid = (low + high) // 2
        if (reserve_out - output(mid)) * out_weight <= (reserve_in + mid) * in_weight:
            high = mid
        else:
            low = mid
    return high, output(high)


def band_edge_trade(usdc, weth, price):
    """Use pre-block reserves and micro-USDC per ETH. Return None if there is no gain."""
    if price <= 0 or usdc < 0 or weth < 0:
        raise ValueError("expected a positive price and nonnegative reserves")
    if usdc == 0 or weth == 0:
        return None
    # In both directions one micro-USDC has value WETH_UNIT, one wei has value price.
    if usdc * WETH_UNIT < weth * price:
        paid, received = _edge_amounts(usdc, weth, WETH_UNIT, price)
        usdc_flow, weth_flow = -paid, received
    else:
        paid, received = _edge_amounts(weth, usdc, price, WETH_UNIT)
        usdc_flow, weth_flow = received, -paid
    profit = Fraction(usdc_flow * WETH_UNIT + weth_flow * price, WETH_UNIT)
    if profit <= 0:
        return None
    return Trade(usdc_flow, weth_flow, profit)
