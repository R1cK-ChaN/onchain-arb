"""Integer swap arithmetic for the original Ethereum 3pool."""

N_COINS = 3
SCALES = (1, 10**12, 10**12)  # DAI, USDC, USDT, each scaled to 18 decimals
FEE_DENOMINATOR = 10**10


def invariant(xp, ann):
    """Solve for D at the original scaled balances, with Ann = A() * N_COINS."""
    total = sum(xp)
    if total == 0:
        return 0
    d = total
    for _ in range(255):
        d_product = d
        for balance in xp:
            d_product = d_product * d // (balance * N_COINS)
        previous = d
        d = (ann * total + N_COINS * d_product) * d // (
            (ann - 1) * d + (N_COINS + 1) * d_product
        )
        if abs(d - previous) <= 1:
            break
    return d


class CurvePool:
    """One snapshot. Balances and trade amounts are in raw token units."""

    def __init__(self, balances, amplification, fee):
        if len(balances) != N_COINS or min(balances) <= 0:
            raise ValueError("3pool quotes require three positive balances")
        if amplification <= 0 or not 0 <= fee <= FEE_DENOMINATOR:
            raise ValueError("invalid 3pool amplification or fee")
        self.xp = tuple(balance * scale for balance, scale in zip(balances, SCALES))
        self.ann = amplification * N_COINS
        self.d = invariant(self.xp, self.ann)
        self.fee = fee

    def y_coefficients(self, i, j, dx):
        """Return (b-D, c) for y**2 + (b-D)*y - c = 0 after adding dx."""
        if i == j or not (0 <= i < N_COINS and 0 <= j < N_COINS) or dx < 0:
            raise ValueError("invalid 3pool swap")
        c = self.d
        subtotal = 0
        for k, balance in enumerate(self.xp):
            if k == j:
                continue
            if k == i:
                balance += dx * SCALES[i]
            subtotal += balance
            c = c * self.d // (balance * N_COINS)
        c = c * self.d // (self.ann * N_COINS)
        return subtotal + self.d // self.ann - self.d, c

    def _gross_output(self, i, j, dx):
        b_minus_d, c = self.y_coefficients(i, j, dx)
        y = self.d
        for _ in range(255):
            previous = y
            y = (y * y + c) // (2 * y + b_minus_d)
            if abs(y - previous) <= 1:
                break
        gross = self.xp[j] - y - 1
        if gross < 0:
            raise ValueError("3pool output subtraction would underflow")
        return gross

    def get_dy(self, i, j, dx):
        """The view converts to raw output units before charging its fee."""
        gross = self._gross_output(i, j, dx) // SCALES[j]
        return gross - gross * self.fee // FEE_DENOMINATOR

    def exchange_dy(self, i, j, dx):
        """Output from exchange, given dx raw input units received by the pool."""
        return self.exchange_output(j, self._gross_output(i, j, dx))

    def exchange_output(self, j, gross_xp):
        """Charge the swap fee in scaled units, then convert to token j."""
        net = gross_xp - gross_xp * self.fee // FEE_DENOMINATOR
        return net // SCALES[j]
