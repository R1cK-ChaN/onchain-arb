// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

import {IERC20, IPair, TwoPoolArb, V2Math} from "./TwoPoolArb.sol";

// PF-1 identifies WETH, PF-103 identifies the pairs, and PF-3 gives their token order.
// The funded runners keep the proceeds at their own address.
address constant WETH = 0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2;
address constant UNI = 0xB4e16d0168e52d35CaCD2c6185b44281Ec28C9Dc;
address constant SUSHI = 0x397FF1542f962076d0BFE58eA045FfA2d347ACa0;

error InvalidRoute();
error InvalidQuote();
error InvalidLength();

contract PrefundedArb {
    function roundTrip(IPair first, IPair second, address tokenIn, uint256 amountIn) external returns (uint256) {
        if (address(first) != UNI || address(second) != SUSHI || tokenIn != WETH) revert InvalidRoute();
        if (!IERC20(tokenIn).transfer(address(first), amountIn)) revert TwoPoolArb.TransferFailed();
        (uint256 middle, address tokenMiddle) = _swap(first, tokenIn, amountIn, address(second));
        (uint256 back,) = _swap(second, tokenMiddle, middle, address(this));
        if (back <= amountIn) revert TwoPoolArb.NotProfitable(amountIn, back);
        return back - amountIn;
    }

    // Keep the baseline's reserve reads, token discovery and pricing for this step.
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

abstract contract QuotedRoute {
    function _execute(
        uint112 amountIn,
        uint112 middle,
        uint112 back,
        uint112 uniUsdc,
        uint112 uniWeth,
        uint112 sushiUsdc,
        uint112 sushiWeth
    ) internal returns (uint256) {
        if (back <= amountIn) revert TwoPoolArb.NotProfitable(amountIn, back);
        // Would the quoted outputs fit below the reported reserves, and the
        // inputs fit in the resulting reserve words? The pairs enforce PF-7
        // against their actual balances when each swap executes.
        if (
            middle >= uniUsdc || back >= sushiWeth || uint256(uniWeth) + amountIn > type(uint112).max
                || uint256(sushiUsdc) + middle > type(uint112).max
        ) revert InvalidQuote();

        if (!IERC20(WETH).transfer(UNI, amountIn)) revert TwoPoolArb.TransferFailed();
        IPair(UNI).swap(middle, 0, SUSHI, "");
        IPair(SUSHI).swap(0, back, address(this), "");
        return back - amountIn;
    }
}

contract QuotedArb is QuotedRoute {
    function roundTrip(
        uint112 amountIn,
        uint112 middle,
        uint112 back,
        uint112 uniUsdc,
        uint112 uniWeth,
        uint112 sushiUsdc,
        uint112 sushiWeth
    ) external returns (uint256) {
        return _execute(amountIn, middle, back, uniUsdc, uniWeth, sushiUsdc, sushiWeth);
    }
}

contract PackedArb is QuotedRoute {
    // Same seven uint112 fields as QuotedArb, concatenated in network byte order.
    fallback(bytes calldata data) external returns (bytes memory) {
        if (data.length != 98) revert InvalidLength();
        uint256 profit = _execute(
            uint112(bytes14(data[0:14])),
            uint112(bytes14(data[14:28])),
            uint112(bytes14(data[28:42])),
            uint112(bytes14(data[42:56])),
            uint112(bytes14(data[56:70])),
            uint112(bytes14(data[70:84])),
            uint112(bytes14(data[84:98]))
        );
        return abi.encode(profit);
    }
}

contract AssemblyArb {
    fallback() external {
        assembly ("memory-safe") {
            function field(offset) -> value {
                value := shr(144, calldataload(offset))
            }
            function invoke(target, ptr, size, outputSize) {
                if iszero(call(gas(), target, 0, ptr, size, ptr, outputSize)) {
                    returndatacopy(ptr, 0, returndatasize())
                    revert(ptr, returndatasize())
                }
            }
            function swap(pair, amount0Out, amount1Out, recipient, ptr) {
                // swap(uint256,uint256,address,bytes) with an empty bytes tail.
                mstore(ptr, shl(224, 0x022c0d9f))
                mstore(add(ptr, 4), amount0Out)
                mstore(add(ptr, 36), amount1Out)
                mstore(add(ptr, 68), recipient)
                mstore(add(ptr, 100), 128)
                mstore(add(ptr, 132), 0)
                invoke(pair, ptr, 164, 0)
            }
            let ptr := mload(0x40)
            if iszero(eq(calldatasize(), 98)) {
                mstore(ptr, shl(224, 0x947d5a84)) // InvalidLength()
                revert(ptr, 4)
            }
            let amountIn := field(0)
            let middle := field(14)
            let back := field(28)
            if iszero(gt(back, amountIn)) {
                mstore(ptr, shl(224, 0x843e30ec)) // NotProfitable(uint256,uint256)
                mstore(add(ptr, 4), amountIn)
                mstore(add(ptr, 36), back)
                revert(ptr, 68)
            }
            let maxReserve := sub(shl(112, 1), 1)
            let outputsFit := and(lt(middle, field(42)), lt(back, field(84)))
            let inputsOverflow := or(gt(add(field(56), amountIn), maxReserve), gt(add(field(70), middle), maxReserve))
            if or(iszero(outputsFit), inputsOverflow) {
                mstore(ptr, shl(224, 0xf8618030)) // InvalidQuote()
                revert(ptr, 4)
            }

            mstore(ptr, shl(224, 0xa9059cbb)) // transfer(address,uint256)
            mstore(add(ptr, 4), UNI)
            mstore(add(ptr, 36), amountIn)
            invoke(WETH, ptr, 68, 32)
            if iszero(and(eq(returndatasize(), 32), eq(mload(ptr), 1))) {
                mstore(ptr, shl(224, 0x90b8ec18)) // TransferFailed()
                revert(ptr, 4)
            }
            swap(UNI, middle, 0, SUSHI, ptr)
            swap(SUSHI, 0, back, address(), ptr)
            mstore(ptr, sub(back, amountIn))
            return(ptr, 32)
        }
    }
}
