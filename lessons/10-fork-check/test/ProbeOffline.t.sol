// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

import {RoundTripProbe, IPair} from "../src/RoundTripProbe.sol";

contract ProbeFixtureToken {
    mapping(address => uint256) public balanceOf;
    mapping(address => mapping(address => uint256)) public allowance;
    address public lastSender;

    function mint(address to, uint256 amount) external {
        balanceOf[to] += amount;
    }

    function approve(address spender, uint256 amount) external returns (bool) {
        allowance[msg.sender][spender] = amount;
        return true;
    }

    function transferFrom(address from, address to, uint256 amount) external returns (bool) {
        allowance[from][msg.sender] -= amount;
        return _transfer(from, to, amount);
    }

    function transfer(address to, uint256 amount) external returns (bool) {
        return _transfer(msg.sender, to, amount);
    }

    function _transfer(address from, address to, uint256 amount) private returns (bool) {
        lastSender = from;
        balanceOf[from] -= amount;
        balanceOf[to] += amount;
        return true;
    }
}

/// A one-use fixture that pays the requested amount of token1.
contract ProbeFixturePair {
    ProbeFixtureToken public immutable token0;
    ProbeFixtureToken public immutable token1;
    uint112 private immutable reserve0;

    constructor(ProbeFixtureToken input, ProbeFixtureToken output, uint112 inputReserve) {
        token0 = input;
        token1 = output;
        reserve0 = inputReserve;
        output.mint(address(this), 200);
    }

    function getReserves() external view returns (uint112, uint112, uint32) {
        return (reserve0, 200, 0);
    }

    function swap(uint256 amount0Out, uint256 amount1Out, address to, bytes calldata) external {
        require(amount0Out == 0, "unexpected direction");
        token1.transfer(to, amount1Out);
    }
}

contract ProbeOfflineTest {
    function test_ForwardedArrivalAndPreSwapExcess() public {
        RoundTripProbe probe = new RoundTripProbe();
        ProbeFixtureToken weth = new ProbeFixtureToken();
        ProbeFixtureToken token = new ProbeFixtureToken();
        IPair first = IPair(address(new ProbeFixturePair(weth, token, 997)));
        IPair second = IPair(address(new ProbeFixturePair(token, weth, 100)));
        weth.mint(address(first), 997);
        weth.mint(address(this), 1000);
        weth.approve(address(probe), 1000);
        token.mint(address(probe), 7);
        token.mint(address(second), 85); // The second pool starts 15 units below reserve.

        (uint256 sent, uint256 arrived) = probe.buy(first, second, address(weth), 1000, true);
        require(sent == 100 && arrived == 100, "requested and delivered tokens");
        require(token.lastSender() == address(probe), "probe forwarded the tokens");
        require(token.balanceOf(address(probe)) == 7, "probe kept its starting balance");
        require(token.balanceOf(address(second)) == 185, "second pool balance after forwarding");

        (uint256 excess, uint256 back) = probe.sell(second, address(weth), address(this));
        require(excess == 85, "balance above the stored reserve");
        require(back == 91 && weth.balanceOf(address(this)) == 91, "WETH paid at the quoted excess");
    }
}
