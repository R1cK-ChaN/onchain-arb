// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

interface IERC20 {
    function balanceOf(address owner) external view returns (uint256);
    function transfer(address to, uint256 amount) external returns (bool);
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

/// The round trip of lesson 3, without the caller supplying swap principal.
///
/// Lesson 3:  pay `amountIn` into `first`, take the middle token out,
///            swap it in `second`, keep what comes back.
/// Here:      take the middle token out of `first` before paying for it
///            (PF-9), swap it in `second`, pay `first` its `amountIn` out
///            of what came back, keep the rest.
///
/// `first` ends up with exactly the input it would have received in lesson 3,
/// so the gross profit is the same. If repayment would leave zero profit or
/// a loss, the call reverts and both pools' transfers are undone.
///
/// This is a lesson, not something to deploy: anyone can call it, and it
/// trusts whatever pair addresses it is given.
contract FlashSwapArb {
    error NotProfitable(uint256 amountIn, uint256 amountBack);
    error Unauthorized();
    error TransferFailed();

    /// The caller-supplied pair whose callback is expected right now, or zero.
    address private activePair;

    function flashRoundTrip(IPair first, IPair second, address tokenIn, uint256 amountIn)
        external
        returns (uint256 profit)
    {
        // What `first` would pay for `amountIn`, had it been paid already.
        (uint112 reserve0, uint112 reserve1,) = first.getReserves();
        bool inIsToken0 = first.token0() == tokenIn;
        uint256 middle = inIsToken0
            ? V2Math.amountOut(amountIn, reserve0, reserve1)
            : V2Math.amountOut(amountIn, reserve1, reserve0);
        address tokenMiddle = inIsToken0 ? first.token1() : first.token0();

        uint256 balanceBefore = IERC20(tokenIn).balanceOf(msg.sender);

        // Non-empty data makes `first` send the tokens and then call uniswapV2Call below.
        activePair = address(first);
        bytes memory data = abi.encode(second, tokenIn, tokenMiddle, amountIn, msg.sender);
        first.swap(inIsToken0 ? 0 : middle, inIsToken0 ? middle : 0, address(this), data);
        activePair = address(0);

        return IERC20(tokenIn).balanceOf(msg.sender) - balanceBefore;
    }

    /// Called by `first` after it has sent the middle token here and before it
    /// checks that it was paid (PF-9).
    function uniswapV2Call(address sender, uint256 amount0, uint256 amount1, bytes calldata data) external {
        // Anyone can call this function. Only act when our own swap is in progress.
        if (msg.sender != activePair || sender != address(this)) revert Unauthorized();

        (IPair second, address tokenIn, address tokenMiddle, uint256 amountIn, address beneficiary) =
            abi.decode(data, (IPair, address, address, uint256, address));

        uint256 back = _swapInto(second, tokenMiddle, amount0 > 0 ? amount0 : amount1);
        if (back <= amountIn) revert NotProfitable(amountIn, back);

        _send(tokenIn, msg.sender, amountIn); // repay `first`
        _send(tokenIn, beneficiary, back - amountIn); // the profit
    }

    /// Moves `amount` of `token`, held by this contract, into `pair` and swaps
    /// it for the pair's other token, which comes back to this contract.
    function _swapInto(IPair pair, address token, uint256 amount) private returns (uint256 out) {
        _send(token, address(pair), amount);
        (uint112 reserve0, uint112 reserve1,) = pair.getReserves();
        if (pair.token0() == token) {
            out = V2Math.amountOut(amount, reserve0, reserve1);
            pair.swap(0, out, address(this), "");
        } else {
            out = V2Math.amountOut(amount, reserve1, reserve0);
            pair.swap(out, 0, address(this), "");
        }
    }

    function _send(address token, address to, uint256 amount) private {
        if (!IERC20(token).transfer(to, amount)) revert TransferFailed();
    }
}
