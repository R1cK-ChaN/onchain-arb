"""Search both USDC -> DAI -> USDC routes in raw token units."""

from dataclasses import dataclass
from math import isqrt

from curve_math import CurvePool, SCALES

DAI, USDC = 0, 1
V2_FEE_NUM, V2_FEE_DEN = 997, 1000


def amount_out(amount_in, reserve_in, reserve_out):
    """UniswapV2Library.getAmountOut with zero as the no-trade case (PF-4)."""
    with_fee = V2_FEE_NUM * amount_in
    return with_fee * reserve_out // (V2_FEE_DEN * reserve_in + with_fee)


@dataclass(frozen=True)
class Route:
    curve: CurvePool
    dai_reserve: int
    usdc_reserve: int
    curve_first: bool

    def _via(self, usdc_in, curve_quote):
        if usdc_in == 0:
            return 0
        if self.curve_first:
            dai = curve_quote(USDC, DAI, usdc_in)
            return amount_out(dai, self.dai_reserve, self.usdc_reserve)
        dai = amount_out(usdc_in, self.usdc_reserve, self.dai_reserve)
        return curve_quote(DAI, USDC, dai) if dai else 0

    def output(self, usdc_in):
        """USDC returned, zero for no trade, or None if a swap rounds to zero."""
        back = self._via(usdc_in, self.curve.exchange_dy)
        # The fork sets Curve's minDy to one. V2 also requires positive output.
        if usdc_in > 0 and back == 0:
            return None
        return back

    def _curve_ceiling(self, i, j, dx):
        """A monotone upper bound on the integer Curve payout.

        The output balance solves y²+B*y-C=0. For increasing inputs, B
        increases and C never increases, so the positive root r decreases.
        Each unrounded Newton step from y exceeds r by (y-r)²/(2*y+B).
        Thus floor(r) bounds the contract's final integer balance from below,
        even when its stopping test accepts a difference of one.
        """
        b, c = self.curve.y_coefficients(i, j, dx)
        lower_y = (isqrt(b * b + 4 * c) - b) // 2
        gross = max(0, self.curve.xp[j] - lower_y - 1)
        return self.curve.exchange_output(j, gross)

    def best(self):
        """Return one maximizing (input, gross profit), or (0, 0) to abstain."""
        # Inputs this large cannot earn a profit even if the final pool pays
        # out its whole USDC balance.
        limit = self.usdc_reserve if self.curve_first else self.curve.xp[USDC] // SCALES[USDC]
        best_input = best_gain = 0

        def check(x):
            nonlocal best_input, best_gain
            back = self.output(x)
            if back is None:
                return 0  # A revert restores the input. Abstaining already earns zero.
            gain = back - x
            if gain > best_gain:
                best_input, best_gain = x, gain
            return gain

        # Seed the search near the peak. Rounding can create ties, so this
        # narrowing alone cannot establish the maximum.
        lo, hi = 0, limit
        while hi - lo > 3:
            third = (hi - lo) // 3
            left, right = lo + third, hi - third
            if check(left) < check(right):
                lo = left + 1
            else:
                hi = right - 1
        for x in range(lo, hi + 1):
            check(x)

        # Certify the whole domain. Every successful payout for x <= hi is <= ceiling.
        # An improvement requires x <= ceiling - best_gain - 1. When the
        # bound leaves hi itself in play, quote that input before moving on.
        hi = limit - 1
        while hi > 0:
            ceiling = self._via(hi, self._curve_ceiling)
            if ceiling - hi > best_gain:
                check(hi)
            hi = min(hi - 1, ceiling - best_gain - 1)

        for x in range(max(0, best_input - 1), best_input + 2):
            check(x)
        return best_input, best_gain
