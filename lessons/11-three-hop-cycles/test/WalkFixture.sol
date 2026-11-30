// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

import {V2Math} from "../src/CycleRunner.sol";

/// Token balances for the three one-way swaps in the offline tests.
contract WalkToken {
    mapping(address => uint256) public balanceOf;
    mapping(address => mapping(address => uint256)) public allowance;
    uint256 private immutable deduction;

    constructor(uint256 deduction_) {
        deduction = deduction_;
    }

    function mint(address to, uint256 amount) external {
        balanceOf[to] += amount;
    }

    function transfer(address to, uint256 amount) external returns (bool) {
        _transfer(msg.sender, to, amount);
        return true;
    }

    function approve(address spender, uint256 amount) external returns (bool) {
        allowance[msg.sender][spender] = amount;
        return true;
    }

    function transferFrom(address from, address to, uint256 amount) external returns (bool) {
        allowance[from][msg.sender] -= amount;
        _transfer(from, to, amount);
        return true;
    }

    function _transfer(address from, address to, uint256 amount) private {
        balanceOf[from] -= amount;
        balanceOf[to] += amount - deduction;
    }
}

/// Each fixture pool trades token0 for token1 exactly once before the snapshot is restored.
contract WalkPair {
    error WrongOutput(uint256 asked, uint256 available);

    WalkToken public immutable token0;
    WalkToken public immutable token1;
    uint112 private immutable reserveOut;
    bool public rejectSwap;

    constructor(WalkToken tokenIn, WalkToken tokenOut, uint112 reserveOut_) {
        token0 = tokenIn;
        token1 = tokenOut;
        reserveOut = reserveOut_;
        tokenIn.mint(address(this), 100);
        tokenOut.mint(address(this), reserveOut_);
    }

    function rejectNextSwap() external {
        rejectSwap = true;
    }

    function getReserves() external view returns (uint112, uint112, uint32) {
        return (100, reserveOut, 0);
    }

    function swap(uint256 amount0Out, uint256 amount1Out, address to, bytes calldata) external {
        require(!rejectSwap, "fixture rejected swap");
        uint256 counted = token0.balanceOf(address(this)) - 100;
        require(amount0Out == 0, "unexpected direction");
        uint256 available = V2Math.amountOut(counted, 100, reserveOut);
        if (amount1Out > available) revert WrongOutput(amount1Out, available);
        token1.transfer(to, amount1Out);
    }
}
