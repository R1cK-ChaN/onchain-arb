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

/// A cycle through any number of V2 pools, in two forms.
///
/// `run` is the round trip of lesson 3 with the pools passed as a list: all
/// swaps in one call, reverted if the final quote does not exceed the input. `hop` is one
/// swap on its own, reporting what the token did, so that a cycle can be
/// walked pool by pool and the hop that fails can be seen.
///
/// This is a lesson and a measuring instrument for a local fork, not
/// something to deploy: anyone can call it and it trusts the pair addresses
/// it is given.
contract CycleRunner {
    error NotProfitable(uint256 amountIn, uint256 amountBack);

    /// Sends `amountIn` of `tokenIn` from the caller through `pairs` in order,
    /// each pool paying straight into the next and the last one paying the
    /// caller. Every output is the formula's (PF-4) for the input the formula
    /// expects, as in lesson 3. The return value uses the final quote.
    function run(IPair[] calldata pairs, address tokenIn, uint256 amountIn) external returns (uint256 profit) {
        // This route uses empty callback data and pays each pair before its swap (PF-7).
        require(IERC20(tokenIn).transferFrom(msg.sender, address(pairs[0]), amountIn), "transfer failed");
        uint256 amount = amountIn;
        address token = tokenIn;
        for (uint256 i = 0; i < pairs.length; i++) {
            address to = i + 1 < pairs.length ? address(pairs[i + 1]) : msg.sender;
            (uint256 reserveIn, uint256 reserveOut, address tokenOut) = _oriented(pairs[i], token);
            amount = V2Math.amountOut(amount, reserveIn, reserveOut);
            _swapOut(pairs[i], tokenOut, amount, to);
            token = tokenOut;
        }
        if (amount <= amountIn) revert NotProfitable(amountIn, amount);
        return amount - amountIn;
    }

    /// Requests one swap from `tokenIn` to the other token, payable to `to`.
    ///
    /// `counted` is the input balance above the reserve just before the swap.
    /// The pair checks balances after sending the output (PF-7). `sent` is the
    /// requested output and `arrived` is how much the balance of `to` grew.
    function hop(IPair pair, address tokenIn, address to)
        external
        returns (uint256 counted, uint256 sent, uint256 arrived)
    {
        (uint256 reserveIn, uint256 reserveOut, address tokenOut) = _oriented(pair, tokenIn);
        uint256 balance = IERC20(tokenIn).balanceOf(address(pair));
        counted = balance > reserveIn ? balance - reserveIn : 0;
        sent = V2Math.amountOut(counted, reserveIn, reserveOut);

        uint256 before = IERC20(tokenOut).balanceOf(to);
        _swapOut(pair, tokenOut, sent, to);
        uint256 afterwards = IERC20(tokenOut).balanceOf(to);
        arrived = afterwards > before ? afterwards - before : 0;
    }

    /// (reserve of `tokenIn`, reserve of the other token, the other token)
    function _oriented(IPair pair, address tokenIn) private view returns (uint256, uint256, address) {
        (uint112 reserve0, uint112 reserve1,) = pair.getReserves();
        address token0 = pair.token0();
        return token0 == tokenIn
            ? (uint256(reserve0), uint256(reserve1), pair.token1())
            : (uint256(reserve1), uint256(reserve0), token0);
    }

    function _swapOut(IPair pair, address tokenOut, uint256 amount, address to) private {
        if (pair.token0() == tokenOut) pair.swap(amount, 0, to, "");
        else pair.swap(0, amount, to, "");
    }
}
