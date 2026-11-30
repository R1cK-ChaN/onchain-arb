// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

interface Vm {
    struct Gas {
        uint64 gasLimit;
        uint64 gasTotalUsed;
        uint64 gasMemoryUsed;
        int64 gasRefunded;
        uint64 gasRemaining;
        int64 gasStateUsed;
    }

    function createSelectFork(string calldata url, uint256 blockNumber) external returns (uint256);
    function envOr(string calldata name, string calldata fallbackValue) external view returns (string memory);
    function envOr(string calldata name, uint256 fallbackValue) external view returns (uint256);
    function projectRoot() external view returns (string memory);
    function readFile(string calldata path) external view returns (string memory);
    function parseJsonUint(string calldata json, string calldata key) external pure returns (uint256);
    function expectRevert(bytes calldata revertData) external;
    function deal(address account, uint256 balance) external;
    function lastFrameGas() external view returns (Gas memory);
    function snapshotGasLastFrame(string calldata group, string calldata name) external returns (uint256);
}

interface Token {
    function transfer(address to, uint256 amount) external returns (bool);
    function approve(address spender, uint256 amount) external returns (bool);
    function balanceOf(address owner) external view returns (uint256);
}

interface WrappedEther is Token {
    function deposit() external payable;
}

interface Pair {
    function getReserves() external view returns (uint112, uint112, uint32);
    function swap(uint256 amount0Out, uint256 amount1Out, address to, bytes calldata data) external;
}

interface Factory {
    function getPair(address tokenA, address tokenB) external view returns (Pair);
}

interface ThreePool {
    function exchange(int128 i, int128 j, uint256 dx, uint256 minDy) external;
}

contract SwapGasTest {
    Vm private constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));
    // PF-1, PF-2, PF-25 and PF-116.
    Token private constant USDC = Token(0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48);
    Token private constant DAI = Token(0x6B175474E89094C44Da98b954EedeAC495271d0F);
    WrappedEther private constant WETH = WrappedEther(0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2);
    Factory private constant FACTORY = Factory(0x5C69bEe701ef814a2B6a3EDD4B1652CB9cc5aA6f);
    Pair private constant V2 = Pair(0xAE461cA67B15dc8dc81CE7615e0320dA1A9aB8D5);
    ThreePool private constant CURVE = ThreePool(0xbEbc44782C7dB0a1A60Cb6fe97d0b483032FF1C7);

    uint256 private amountIn;
    uint256 private referenceInput;
    string private gasReference;

    event log_named_uint(string key, uint256 value);

    function setUp() public {
        string memory json = vm.readFile(string.concat(vm.projectRoot(), "/fork-gas.json"));
        vm.createSelectFork(vm.envOr("RPC_URL", string("https://eth.drpc.org")), vm.parseJsonUint(json, ".block"));
        gasReference = json;
        referenceInput = vm.parseJsonUint(json, ".inputUsdcUnits");
        amountIn = vm.envOr("INPUT_USDC_UNITS", referenceInput);
        // Buy the test's USDC with locally created ETH in a third pool. Leave
        // one micro-USDC in the test's balance during either round trip.
        Pair fundingPool = FACTORY.getPair(address(USDC), address(WETH));
        (uint256 usdc, uint256 weth,) = fundingPool.getReserves();
        uint256 funding = amountIn + 1;
        uint256 cost = weth * funding * 1000 / ((usdc - funding) * 997) + 1;
        vm.deal(address(this), cost);
        WETH.deposit{value: cost}();
        require(WETH.transfer(address(fundingPool), cost));
        fundingPool.swap(funding, 0, address(this), "");
        require(USDC.approve(address(CURVE), type(uint256).max));
        require(DAI.approve(address(CURVE), type(uint256).max));
    }

    function test_curveFirst() public {
        _measure(true);
    }

    function test_v2First() public {
        _measure(false);
    }

    function test_v2FirstDustBoundary() public {
        uint256 usdcBefore = USDC.balanceOf(address(this));
        uint256 daiBefore = DAI.balanceOf(address(this));
        vm.expectRevert(abi.encodeWithSignature("Error(string)", "Exchange resulted in fewer coins than expected"));
        this.roundTrip(false, 1);
        require(USDC.balanceOf(address(this)) == usdcBefore, "USDC balance changed");
        require(DAI.balanceOf(address(this)) == daiBefore, "DAI balance changed");

        this.roundTrip(false, 2);
        require(USDC.balanceOf(address(this)) == usdcBefore - 2 + 1, "expected one micro-USDC back");
        require(DAI.balanceOf(address(this)) == daiBefore, "DAI left over");
    }

    function _measure(bool curveFirst) private {
        // Isolation gives this call its own transaction, including intrinsic
        // gas and calldata. The earlier funding and approvals are separate.
        uint256 curveGas = this.roundTrip(curveFirst, amountIn);
        Vm.Gas memory used = vm.lastFrameGas();
        uint256 paid = vm.snapshotGasLastFrame("round-trip", curveFirst ? "curve-first" : "v2-first");
        require(paid == used.gasTotalUsed - uint64(used.gasRefunded), "gas snapshot disagrees");
        uint256 back = USDC.balanceOf(address(this)) - 1;
        require(back > 0 && DAI.balanceOf(address(this)) == 0, "incomplete round trip");
        emit log_named_uint("USDC input (smallest units)", amountIn);
        emit log_named_uint("USDC returned (smallest units)", back);
        emit log_named_uint("Curve exchange gas (gross, inside route)", curveGas);
        emit log_named_uint("route gas before refund", used.gasTotalUsed);
        emit log_named_uint("applied refund", uint64(used.gasRefunded));
        emit log_named_uint("route gas including intrinsic, after refunds", paid);
        if (amountIn == referenceInput) {
            require(back == (curveFirst ? 750_804_870 : 746_161_839), "Python output differs");
            require(
                paid == vm.parseJsonUint(gasReference, curveFirst ? ".curveFirstGas" : ".v2FirstGas"), "gas differs"
            );
        }
    }

    function roundTrip(bool curveFirst, uint256 input) external returns (uint256 curveGas) {
        require(msg.sender == address(this), "fork test only");
        if (curveFirst) {
            uint256 beforeCurve = gasleft();
            CURVE.exchange(1, 0, input, 1);
            curveGas = beforeCurve - gasleft();
            _v2(DAI.balanceOf(address(this)), false);
        } else {
            uint256 dai = _v2(input, true);
            uint256 beforeCurve = gasleft();
            CURVE.exchange(0, 1, dai, 1);
            curveGas = beforeCurve - gasleft();
        }
    }

    function _v2(uint256 input, bool payUsdc) private returns (uint256 output) {
        (uint256 dai, uint256 usdc,) = V2.getReserves();
        uint256 afterFee = input * 997;
        if (payUsdc) {
            output = afterFee * dai / (1000 * usdc + afterFee);
            require(USDC.transfer(address(V2), input));
            V2.swap(output, 0, address(this), "");
        } else {
            output = afterFee * usdc / (1000 * dai + afterFee);
            require(DAI.transfer(address(V2), input));
            V2.swap(0, output, address(this), "");
        }
    }
}
