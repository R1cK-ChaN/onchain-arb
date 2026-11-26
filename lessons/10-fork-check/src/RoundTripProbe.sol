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

/// The round trip of lesson 3, taken apart so that each half can be watched.
///
/// Lesson 3 did both swaps in one call and only looked at the WETH that came
/// back. Here the two swaps are separate calls, and each reports what the
/// token actually did: how much of it arrived, and how much of it the second
/// pool was willing to count.
///
/// This is a measuring instrument for a local fork, not something to deploy.
contract RoundTripProbe {
    /// First half: `amountIn` WETH from the caller into `first`, and the token
    /// out of `first` into `second`.
    ///
    /// With `viaProbe` false the pool sends the token straight to `second`, as
    /// lesson 3 did. With `viaProbe` true the pool sends it to this contract,
    /// which passes on whatever it received: one more transfer, for tokens
    /// that will not move from one pool to another.
    ///
    /// `sent` is what the formula says `first` pays out and what it was asked
    /// to send. `arrived` is how much the token balance of `second` grew.
    function buy(IPair first, IPair second, address weth, uint256 amountIn, bool viaProbe)
        external
        returns (uint256 sent, uint256 arrived)
    {
        address token = _other(first, weth);
        // PF-7: a V2 pair expects its input to arrive before swap() is called.
        require(IERC20(weth).transferFrom(msg.sender, address(first), amountIn), "WETH transfer failed");
        (uint256 wethReserve, uint256 tokenReserve) = _reserves(first, weth);
        sent = V2Math.amountOut(amountIn, wethReserve, tokenReserve);

        uint256 before = IERC20(token).balanceOf(address(second));
        if (viaProbe) {
            uint256 held = IERC20(token).balanceOf(address(this));
            _swapOut(first, token, sent, address(this));
            uint256 received = IERC20(token).balanceOf(address(this)) - held;
            // Some tokens return nothing from transfer(), so only the call's
            // success and a returned `false` are checked.
            (bool ok, bytes memory data) =
                token.call(abi.encodeWithSelector(IERC20.transfer.selector, address(second), received));
            require(ok && (data.length == 0 || abi.decode(data, (bool))), "token would not move on to the second pool");
        } else {
            _swapOut(first, token, sent, address(second));
        }
        uint256 afterwards = IERC20(token).balanceOf(address(second));
        arrived = afterwards > before ? afterwards - before : 0;
    }

    /// Second half: `second` swaps the token it holds above its reserve for
    /// WETH, sent to `to`.
    ///
    /// `counted` is the token input the pair will see, which is its balance
    /// above its stored reserve (PF-7). `back` is the WETH that reached `to`.
    function sell(IPair second, address weth, address to) external returns (uint256 counted, uint256 back) {
        address token = _other(second, weth);
        (uint256 wethReserve, uint256 tokenReserve) = _reserves(second, weth);
        uint256 balance = IERC20(token).balanceOf(address(second));
        counted = balance > tokenReserve ? balance - tokenReserve : 0;
        uint256 out = V2Math.amountOut(counted, tokenReserve, wethReserve);

        uint256 before = IERC20(weth).balanceOf(to);
        _swapOut(second, weth, out, to);
        back = IERC20(weth).balanceOf(to) - before;
    }

    function _other(IPair pair, address weth) private view returns (address) {
        address token0 = pair.token0();
        return token0 == weth ? pair.token1() : token0;
    }

    /// (WETH reserve, token reserve)
    function _reserves(IPair pair, address weth) private view returns (uint256, uint256) {
        (uint112 reserve0, uint112 reserve1,) = pair.getReserves();
        return pair.token0() == weth ? (uint256(reserve0), uint256(reserve1)) : (uint256(reserve1), uint256(reserve0));
    }

    function _swapOut(IPair pair, address tokenOut, uint256 amount, address to) private {
        if (pair.token0() == tokenOut) pair.swap(amount, 0, to, "");
        else pair.swap(0, amount, to, "");
    }
}
