// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

import {V2Math} from "../src/FlashSwapArb.sol";

library Sizing {
    /// Quote two adjacent micro-USDC targets near the continuous profit peak.
    function candidate(uint256 usdc1, uint256 weth1, uint256 usdc2, uint256 weth2) internal pure returns (uint256) {
        uint256 firstRoot = _sqrt(usdc1 * weth1);
        uint256 secondRoot = _sqrt(usdc2 * weth2);

        // At the continuous peak, the marginal WETH cost and return of one more USDC are equal.
        uint256 proceeds = 997 * usdc1 * secondRoot;
        uint256 cost = 1000 * usdc2 * firstRoot;
        if (firstRoot == 0 || proceeds <= cost) return 0;
        uint256 middle = (proceeds - cost) / (997 * (firstRoot + secondRoot));

        (uint256 lowerInput, uint256 lowerProfit) = _quoteTarget(usdc1, weth1, usdc2, weth2, middle);
        (uint256 upperInput, uint256 upperProfit) = _quoteTarget(usdc1, weth1, usdc2, weth2, middle + 1);
        return upperProfit > lowerProfit ? upperInput : lowerInput;
    }

    function _quoteTarget(uint256 usdc1, uint256 weth1, uint256 usdc2, uint256 weth2, uint256 middle)
        private
        pure
        returns (uint256 input, uint256 profit)
    {
        if (middle == 0 || middle >= usdc1) return (0, 0);
        // Invert the first pool's integer amountOut (PF-4), rounding the WETH input up.
        uint256 denominator = 997 * (usdc1 - middle);
        input = (1000 * weth1 * middle + denominator - 1) / denominator;
        if (input > type(uint112).max - weth1) return (0, 0);
        uint256 received = V2Math.amountOut(input, weth1, usdc1);
        if (received > type(uint112).max - usdc2) return (0, 0);
        uint256 back = V2Math.amountOut(received, usdc2, weth2);
        if (back <= input) return (0, 0);
        return (input, back - input);
    }

    function _sqrt(uint256 x) private pure returns (uint256 y) {
        if (x == 0) return 0;
        uint256 z = (x + 1) / 2;
        y = x;
        while (z < y) {
            y = z;
            z = (x / z + z) / 2;
        }
    }
}
