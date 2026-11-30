// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

interface IERC20 {
    function balanceOf(address owner) external view returns (uint256);
    function transfer(address to, uint256 amount) external returns (bool);
    function transferFrom(address from, address to, uint256 amount) external returns (bool);
    function approve(address spender, uint256 amount) external returns (bool);
}

interface IPair {
    function token0() external view returns (address);
    function token1() external view returns (address);
    function getReserves() external view returns (uint112 reserve0, uint112 reserve1, uint32 blockTimestampLast);
    function swap(uint256 amount0Out, uint256 amount1Out, address to, bytes calldata data) external;
}

library V2Math {
    /// PF-4: UniswapV2Library.getAmountOut, including its rounding down.
    function amountOut(uint256 amountIn, uint256 reserveIn, uint256 reserveOut) internal pure returns (uint256) {
        uint256 amountInWithFee = amountIn * 997;
        return (amountInWithFee * reserveOut) / (reserveIn * 1000 + amountInWithFee);
    }
}

/// A round trip through two V2 pools in one transaction.
///
/// The caller's `tokenIn` goes into `first`, the other token comes out of
/// `first` straight into `second`, and `tokenIn` comes back out of `second`
/// to the caller. If the output is equal to or below the input, the call
/// reverts and undoes both swaps.
///
/// This is a lesson, not something to deploy: anyone can call it, and it
/// trusts whatever pair addresses it is given.
contract TwoPoolArb {
    error NotProfitable(uint256 amountIn, uint256 amountBack);
    error TransferFailed();

    function roundTrip(IPair first, IPair second, address tokenIn, uint256 amountIn) external returns (uint256 profit) {
        // This runner uses empty callback data and sends the input before calling swap() (PF-7).
        if (!IERC20(tokenIn).transferFrom(msg.sender, address(first), amountIn)) revert TransferFailed();

        (uint256 middle, address tokenMiddle) = _swap(first, tokenIn, amountIn, address(second));
        (uint256 back,) = _swap(second, tokenMiddle, middle, msg.sender);

        if (back <= amountIn) revert NotProfitable(amountIn, back);
        return back - amountIn;
    }

    /// Swaps `amountIn` of `tokenIn`, already sitting in `pair`, and sends the
    /// output to `to`. Returns the output amount and the output token.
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
