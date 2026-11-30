// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

import {IPair, V2Math} from "../src/FlashSwapArb.sol";

interface IFundedToken {
    function approve(address spender, uint256 amount) external returns (bool);
    function transferFrom(address from, address to, uint256 amount) external returns (bool);
}

/// Lesson 3's self-funded route, kept here so this fork test runs on its own.
contract FundedRoundTrip {
    error NotProfitable(uint256 amountIn, uint256 amountBack);
    error TransferFailed();

    function roundTrip(IPair first, IPair second, address tokenIn, uint256 amountIn) external returns (uint256 profit) {
        if (!IFundedToken(tokenIn).transferFrom(msg.sender, address(first), amountIn)) revert TransferFailed();

        (uint256 middle, address tokenMiddle) = _swap(first, tokenIn, amountIn, address(second));
        (uint256 back,) = _swap(second, tokenMiddle, middle, msg.sender);

        if (back <= amountIn) revert NotProfitable(amountIn, back);
        return back - amountIn;
    }

    function _swap(IPair pair, address tokenIn, uint256 amountIn, address to)
        private
        returns (uint256 out, address tokenOut)
    {
        (uint112 reserve0, uint112 reserve1,) = pair.getReserves();
        if (pair.token0() == tokenIn) {
            out = V2Math.amountOut(amountIn, reserve0, reserve1);
            tokenOut = pair.token1();
            pair.swap(0, out, to, "");
        } else {
            out = V2Math.amountOut(amountIn, reserve1, reserve0);
            tokenOut = pair.token0();
            pair.swap(out, 0, to, "");
        }
    }
}
