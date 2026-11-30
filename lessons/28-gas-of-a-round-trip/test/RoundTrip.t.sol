// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

import {IERC20, IPair, TwoPoolArb, V2Math} from "../src/TwoPoolArb.sol";
import {AssemblyArb, InvalidLength, InvalidQuote, PackedArb, PrefundedArb, QuotedArb} from "../src/Variants.sol";

interface IWETH is IERC20 {
    function deposit() external payable;
}

interface Vm {
    function createSelectFork(string calldata url, uint256 blockNumber) external returns (uint256);
    function envString(string calldata name) external view returns (string memory);
    function deal(address account, uint256 balance) external;
    function prank(address sender) external;
    function snapshotState() external returns (uint256);
    function revertToState(uint256 snapshotId) external returns (bool);
}

contract RoundTripTest {
    Vm private constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));
    uint256 private constant FORK_BLOCK = 26_499_325;
    // Token addresses (PF-1), pair addresses (PF-103) and token order (PF-3).
    IWETH private constant WETH = IWETH(0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2);
    IERC20 private constant USDC = IERC20(0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48);
    IPair private constant UNI = IPair(0xB4e16d0168e52d35CaCD2c6185b44281Ec28C9Dc);
    IPair private constant SUSHI = IPair(0x397FF1542f962076d0BFE58eA045FfA2d347ACa0);
    address private constant TRADER = address(0xA11CE);
    address private constant WHALE = address(0xCAFE);
    uint112 private constant AMOUNT_IN = 1 ether;
    uint112 private constant WHALE_SELLS = 5 ether;

    enum Version {
        Baseline,
        Prefunded,
        Quoted,
        Packed,
        Assembly
    }

    struct Quote {
        uint112 amountIn;
        uint112 uniUsdc;
        uint112 uniWeth;
        uint112 sushiUsdc;
        uint112 sushiWeth;
        uint112 middle;
        uint112 back;
    }

    address[5] private runners;

    function setUp() public {
        vm.createSelectFork(vm.envString("RPC_URL"), FORK_BLOCK);
        require(block.number == FORK_BLOCK, "wrong fork block");
        runners = [
            address(new TwoPoolArb()),
            address(new PrefundedArb()),
            address(new QuotedArb()),
            address(new PackedArb()),
            address(new AssemblyArb())
        ];
        uint256 inventory = 2 ether;
        uint256 total = WHALE_SELLS + inventory * runners.length;
        vm.deal(address(this), total);
        WETH.deposit{value: total}(); // PF-8
        require(WETH.transfer(WHALE, WHALE_SELLS), "fund whale");
        for (uint256 i = 0; i < runners.length; ++i) {
            require(WETH.transfer(_beneficiary(Version(i)), inventory), "fund runner");
        }
        vm.prank(TRADER);
        require(WETH.approve(runners[0], type(uint256).max), "approve baseline");
    }

    function test_AllFivePayTheQuotedProfit() public {
        _largeTrade();
        Quote memory q = _quote(AMOUNT_IN);
        require(q.back > AMOUNT_IN, "setup failed to open the gap");
        uint256 expectedProfit = q.back - AMOUNT_IN;
        for (uint256 i = 0; i < runners.length; ++i) {
            uint256 snapshot = vm.snapshotState();
            Version version = Version(i);
            address recipient = _beneficiary(version);
            uint256 beforeWeth = WETH.balanceOf(recipient);
            (bool ok, bytes memory result) = _run(version, q);
            require(ok && abi.decode(result, (uint256)) == expectedProfit, "wrong profit returned");
            require(WETH.balanceOf(recipient) == beforeWeth + expectedProfit, "wrong WETH received");
            (uint112 u0, uint112 u1,) = UNI.getReserves();
            (uint112 s0, uint112 s1,) = SUSHI.getReserves();
            require(u0 == q.uniUsdc - q.middle && u1 == q.uniWeth + AMOUNT_IN, "wrong first swap");
            require(s0 == q.sushiUsdc + q.middle && s1 == q.sushiWeth - q.back, "wrong second swap");
            require(vm.revertToState(snapshot), "restore post-sale state");
        }
    }

    function test_AllFiveRejectTheLosingQuote() public {
        Quote memory q = _quote(AMOUNT_IN);
        require(q.back < AMOUNT_IN, "expected a loss on the untouched fork");
        bytes memory expected =
            abi.encodeWithSelector(TwoPoolArb.NotProfitable.selector, uint256(AMOUNT_IN), uint256(q.back));
        for (uint256 i = 0; i < runners.length; ++i) {
            _assertRevertsUnchanged(Version(i), q, expected);
        }
    }

    function test_StaleSecondOutputRollsBackTheFirstSwap() public {
        uint256 proceeds = _largeTrade();
        Quote memory old = _quote(AMOUNT_IN);
        // The seller buys WETH back. Only the second pool moves.
        uint256 wethOut = V2Math.amountOut(proceeds, old.sushiUsdc, old.sushiWeth);
        vm.prank(WHALE);
        require(USDC.transfer(address(SUSHI), proceeds), "return USDC to SushiSwap");
        SUSHI.swap(0, wethOut, WHALE, "");
        Quote memory current = _quote(AMOUNT_IN);
        require(
            old.back > AMOUNT_IN && old.back > current.back && old.middle == current.middle, "quote did not go stale"
        );
        _assertQuotedRevert(old, abi.encodeWithSignature("Error(string)", "UniswapV2: K"));
    }

    function test_FirstOutputMustBeBelowItsSuppliedReserve() public {
        _largeTrade();
        Quote memory q = _quote(AMOUNT_IN);
        q.uniUsdc = q.middle;
        _assertQuotedRevert(q, abi.encodeWithSelector(InvalidQuote.selector));
    }

    function test_SecondOutputMustBeBelowItsSuppliedReserve() public {
        _largeTrade();
        Quote memory q = _quote(AMOUNT_IN);
        q.sushiWeth = q.back;
        _assertQuotedRevert(q, abi.encodeWithSelector(InvalidQuote.selector));
    }

    function test_FirstInputCannotOverflowItsSuppliedReserve() public {
        _largeTrade();
        Quote memory q = _quote(AMOUNT_IN);
        q.uniWeth = type(uint112).max - q.amountIn + 1;
        _assertQuotedRevert(q, abi.encodeWithSelector(InvalidQuote.selector));
    }

    function test_SecondInputCannotOverflowItsSuppliedReserve() public {
        _largeTrade();
        Quote memory q = _quote(AMOUNT_IN);
        q.sushiUsdc = type(uint112).max - q.middle + 1;
        _assertQuotedRevert(q, abi.encodeWithSelector(InvalidQuote.selector));
    }

    function test_AllFiveRejectExactBreakEven() public {
        _largeTrade();
        (uint112 sushiUsdc, uint112 sushiWeth,) = SUSHI.getReserves();
        // On this fork the WETH paid for one micro-USDC buys exactly one micro-USDC on Uniswap.
        uint112 amountIn = uint112(V2Math.amountOut(1, sushiUsdc, sushiWeth));
        Quote memory q = _quote(amountIn);
        require(amountIn > 0 && q.middle == 1 && q.back == amountIn, "expected an exact break-even quote");
        bytes memory expected =
            abi.encodeWithSelector(TwoPoolArb.NotProfitable.selector, uint256(amountIn), uint256(amountIn));
        for (uint256 i = 0; i < runners.length; ++i) {
            _assertRevertsUnchanged(Version(i), q, expected);
        }
    }

    function test_PackedEntryRequiresExactly98Bytes() public {
        bytes32 expected = keccak256(abi.encodeWithSelector(InvalidLength.selector));
        for (uint256 i = uint256(Version.Packed); i < runners.length; ++i) {
            (bool ok, bytes memory reason) = runners[i].call(new bytes(97));
            require(!ok && keccak256(reason) == expected, "short packed input");
            (ok, reason) = runners[i].call(new bytes(99));
            require(!ok && keccak256(reason) == expected, "long packed input");
        }
    }

    function _assertQuotedRevert(Quote memory q, bytes memory expected) private {
        for (uint256 i = uint256(Version.Quoted); i < runners.length; ++i) {
            _assertRevertsUnchanged(Version(i), q, expected);
        }
    }

    function _largeTrade() private returns (uint256 usdcOut) {
        (uint112 usdc, uint112 weth,) = SUSHI.getReserves();
        usdcOut = V2Math.amountOut(WHALE_SELLS, weth, usdc);
        vm.prank(WHALE);
        require(WETH.transfer(address(SUSHI), WHALE_SELLS), "sell WETH to SushiSwap");
        SUSHI.swap(usdcOut, 0, WHALE, "");
    }

    function _quote(uint112 amountIn) private view returns (Quote memory q) {
        q.amountIn = amountIn;
        (q.uniUsdc, q.uniWeth,) = UNI.getReserves();
        (q.sushiUsdc, q.sushiWeth,) = SUSHI.getReserves();
        // Each output is bounded by its uint112 reserve (PF-4).
        q.middle = uint112(V2Math.amountOut(amountIn, q.uniWeth, q.uniUsdc));
        q.back = uint112(V2Math.amountOut(q.middle, q.sushiUsdc, q.sushiWeth));
    }

    function _run(Version version, Quote memory q) private returns (bool, bytes memory) {
        bytes memory input;
        if (version <= Version.Prefunded) {
            input = abi.encodeCall(TwoPoolArb.roundTrip, (UNI, SUSHI, address(WETH), q.amountIn));
        } else if (version == Version.Quoted) {
            input = abi.encodeCall(
                QuotedArb.roundTrip, (q.amountIn, q.middle, q.back, q.uniUsdc, q.uniWeth, q.sushiUsdc, q.sushiWeth)
            );
        } else {
            input = abi.encodePacked(q.amountIn, q.middle, q.back, q.uniUsdc, q.uniWeth, q.sushiUsdc, q.sushiWeth);
        }
        vm.prank(TRADER);
        return runners[uint256(version)].call(input);
    }

    function _beneficiary(Version version) private view returns (address) {
        return version == Version.Baseline ? TRADER : runners[uint256(version)];
    }

    function _assertRevertsUnchanged(Version version, Quote memory q, bytes memory expected) private {
        address holder = _beneficiary(version);
        bytes32 beforeUni = _poolState(UNI);
        bytes32 beforeSushi = _poolState(SUSHI);
        uint256 beforeWeth = WETH.balanceOf(holder);
        (bool ok, bytes memory reason) = _run(version, q);
        require(!ok && keccak256(reason) == keccak256(expected), "wrong revert reason");
        require(_poolState(UNI) == beforeUni && _poolState(SUSHI) == beforeSushi, "pool state changed on revert");
        require(WETH.balanceOf(holder) == beforeWeth, "inventory changed on revert");
    }

    function _poolState(IPair pair) private view returns (bytes32) {
        (uint112 usdc, uint112 weth, uint32 timestamp) = pair.getReserves();
        return
            keccak256(abi.encode(usdc, weth, timestamp, WETH.balanceOf(address(pair)), USDC.balanceOf(address(pair))));
    }
}
