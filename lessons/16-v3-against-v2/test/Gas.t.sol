// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

interface Vm {
    function createSelectFork(string calldata url, uint256 blockNumber) external returns (uint256);
    function envOr(string calldata name, string calldata defaultValue) external view returns (string memory);
    function prank(address sender) external;
    function expectRevert(bytes calldata reason) external;
    // The first four fields of Foundry's Gas struct.
    function lastFrameGas()
        external
        view
        returns (uint64 gasLimit, uint64 gasTotalUsed, uint64 gasMemoryUsed, int64 gasRefunded);
}

interface Token {
    function balanceOf(address account) external view returns (uint256);
    function transfer(address to, uint256 amount) external returns (bool);
}

interface V2Factory {
    function getPair(address tokenA, address tokenB) external view returns (address);
}

interface V2Pair {
    function getReserves() external view returns (uint112, uint112, uint32);
    function swap(uint256 amount0Out, uint256 amount1Out, address recipient, bytes calldata data) external;
}

interface V3Pool {
    function swap(address recipient, bool zeroForOne, int256 amountSpecified, uint160 priceLimit, bytes calldata data)
        external
        returns (int256 amount0, int256 amount1);
}

abstract contract ForkRoutes {
    Vm internal constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));
    Token internal constant USDC = Token(0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48);
    Token internal constant WETH = Token(0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2);
    V2Factory private constant SUSHI = V2Factory(0xC0AEe478e3658e2610c5F7A4A2E1777cE9e4f2Ac);
    V2Pair private constant V2 = V2Pair(0xB4e16d0168e52d35CaCD2c6185b44281Ec28C9Dc);
    V3Pool private constant V3 = V3Pool(0x88e6A0c2dDD26FEEb64F039a2c41296FcB3f5640);
    uint256 internal immutable input;
    uint256 internal constant CROSSING_INPUT = 1_000_000 * 1e6;

    constructor(uint256 amountIn) {
        input = amountIn;
    }

    function setUp() public {
        vm.createSelectFork(vm.envOr("RPC_URL", string("https://eth.drpc.org")), 19_000_000);
        // Fund the test account from another pair on the in-memory fork.
        address donor = SUSHI.getPair(address(USDC), address(WETH));
        vm.prank(donor);
        require(USDC.transfer(address(this), CROSSING_INPUT + input), "fund test");
    }

    function v3Hop(uint256 amountIn) external returns (uint256) {
        return _v3Swap(true, amountIn, address(this));
    }

    function roundTrip(bool v3First) external returns (uint256 back) {
        (uint256 usdcReserve, uint256 wethReserve,) = V2.getReserves();
        if (v3First) {
            uint256 weth = _v3Swap(true, input, address(V2));
            back = _v2Output(weth, wethReserve, usdcReserve);
            V2.swap(back, 0, address(this), "");
        } else {
            uint256 weth = _v2Output(input, usdcReserve, wethReserve);
            require(USDC.transfer(address(V2), input), "pay V2");
            V2.swap(0, weth, address(this), "");
            back = _v3Swap(false, weth, address(this));
        }
    }

    // PF-4. The V2 pool receives the input before its swap.
    function _v2Output(uint256 amountIn, uint256 reserveIn, uint256 reserveOut) private pure returns (uint256) {
        uint256 net = amountIn * 997;
        return net * reserveOut / (reserveIn * 1000 + net);
    }

    function _v3Swap(bool zeroForOne, uint256 amount, address recipient) private returns (uint256) {
        uint160 limit = zeroForOne ? 4295128739 + 1 : 1461446703485210103287273052203988822378723970342 - 1;
        (int256 delta0, int256 delta1) = V3.swap(recipient, zeroForOne, int256(amount), limit, "");
        require((zeroForOne ? delta0 : delta1) == int256(amount), "partial fill");
        return uint256(-(zeroForOne ? delta1 : delta0));
    }

    function uniswapV3SwapCallback(int256 delta0, int256 delta1, bytes calldata) external {
        require(msg.sender == address(V3), "wrong pool");
        if (delta0 > 0) require(USDC.transfer(msg.sender, uint256(delta0)), "pay USDC");
        else require(WETH.transfer(msg.sender, uint256(delta1)), "pay WETH");
    }
}

/// Local fork gas samples. All four measurements start with USDC.
contract GasTest is ForkRoutes(10_000 * 1e6) {
    event log_named_uint(string key, uint256 value);

    function test_V3Hop() public {
        _testV3Hop(input, 3_897_453_410_145_418_127, 128_448);
    }

    function test_V3HopCrossing() public {
        _testV3Hop(CROSSING_INPUT, 389_052_783_850_653_038_326, 206_314);
    }

    function _testV3Hop(uint256 amountIn, uint256 expectedWeth, uint256 expectedGas) private {
        uint256 beforeWeth = WETH.balanceOf(address(this));
        uint256 bought = this.v3Hop(amountIn);
        _reportGas(expectedGas);
        require(bought == expectedWeth, "WETH differs from Python quote");
        require(WETH.balanceOf(address(this)) == beforeWeth + bought, "WETH received");
        emit log_named_uint("WETH received (wei)", bought);
    }

    function test_V3ThenV2() public {
        _testRoundTrip(true, 9_964_161_830, 158_592);
    }

    function test_V2ThenV3() public {
        _testRoundTrip(false, 9_961_492_385, 152_216);
    }

    function _testRoundTrip(bool v3First, uint256 expectedUsdc, uint256 expectedGas) private {
        uint256 beforeUsdc = USDC.balanceOf(address(this));
        uint256 back = this.roundTrip(v3First);
        _reportGas(expectedGas);
        require(back == expectedUsdc, "USDC differs from Python quote");
        require(USDC.balanceOf(address(this)) == beforeUsdc - input + back, "USDC received");
        emit log_named_uint("USDC returned (six decimals)", back);
    }

    // Isolation in foundry.toml gives each measured external call its own
    // transaction, including intrinsic gas and a fresh set of warm addresses.
    function _reportGas(uint256 expectedGas) private {
        (, uint64 beforeRefund,, int64 refund) = vm.lastFrameGas();
        require(refund >= 0 && beforeRefund - uint64(refund) == expectedGas, "unexpected gas after refund");
        emit log_named_uint("gas before refund", beforeRefund);
        emit log_named_uint("gas refund", uint64(refund));
        emit log_named_uint("gas after refund", beforeRefund - uint64(refund));
    }
}

contract OneMicroUsdcTest is ForkRoutes(1) {
    function test_OneMicroV3ThenV2RevertsAndRestoresUsdc() public {
        uint256 beforeUsdc = USDC.balanceOf(address(this));
        vm.expectRevert(bytes("UniswapV2: INSUFFICIENT_OUTPUT_AMOUNT"));
        this.roundTrip(true);
        require(USDC.balanceOf(address(this)) == beforeUsdc, "USDC balance after revert");
    }

    function test_OneMicroV2ThenV3ReturnsZero() public {
        uint256 beforeUsdc = USDC.balanceOf(address(this));
        require(this.roundTrip(false) == 0, "expected zero USDC output");
        require(USDC.balanceOf(address(this)) == beforeUsdc - 1, "expected one micro-USDC loss");
    }
}
