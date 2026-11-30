// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

import {TwoPoolArb, IPair, IERC20, V2Math} from "../src/TwoPoolArb.sol";

interface IWETH is IERC20 {
    function deposit() external payable;
}

/// The Foundry cheatcodes this lesson uses. They exist only on the local fork.
interface Vm {
    function createSelectFork(string calldata url, uint256 blockNumber) external returns (uint256);
    function envOr(string calldata name, string calldata defaultValue) external view returns (string memory);
    function envOr(string calldata name, uint256 defaultValue) external view returns (uint256);
    function deal(address account, uint256 newBalance) external;
    function prank(address sender) external;
    function expectRevert(bytes calldata revertData) external;
    function snapshotState() external returns (uint256);
    function revertToState(uint256 snapshotId) external returns (bool);
}

/// Foundry reads mainnet state over RPC. All swaps run on the local fork
/// with accounts funded by `vm.deal`.
contract TwoPoolArbTest {
    Vm private constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));

    // PF-1, PF-3
    address private constant USDC = 0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48;
    address private constant WETH = 0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2;
    // PF-103 identifies both USDC/WETH pairs.
    IPair private constant UNI = IPair(0xB4e16d0168e52d35CaCD2c6185b44281Ec28C9Dc);
    IPair private constant SUSHI = IPair(0x397FF1542f962076d0BFE58eA045FfA2d347ACa0);

    address private constant TRADER = address(0xA11CE);
    address private constant RIVAL = address(0xB0B);
    address private constant WHALE = address(0xCAFE);

    /// The trade that opens the gap: this much WETH sold into SushiSwap.
    uint256 private constant WHALE_SELLS = 5 ether;

    TwoPoolArb private arb;

    event log_named_uint(string key, uint256 val);
    event log_named_decimal_uint(string key, uint256 val, uint256 decimals);
    event log_named_decimal_int(string key, int256 val, uint256 decimals);

    function setUp() public {
        string memory url = vm.envOr("RPC_URL", string("https://ethereum-rpc.publicnode.com"));
        uint256 forkBlock = vm.envOr("FORK_BLOCK", uint256(26527187));
        vm.createSelectFork(url, forkBlock);

        arb = new TwoPoolArb();
        _fund(TRADER, 50 ether);
        _fund(RIVAL, 50 ether);
        _fund(WHALE, WHALE_SELLS);
        emit log_named_uint("fork block", block.number);
    }

    // ---- Scenario 1 -------------------------------------------------------

    function test_InsideFeeBand_RoundTripRevertsAndChangesNothing() public {
        require(_insideFeeBand(), "the untouched pools are outside the fee band at this block");
        emit log_named_decimal_int("gap, SushiSwap vs Uniswap (bps)", _gapBps100(), 2);

        uint256 amountIn = 1 ether;
        uint256 wouldComeBack = _quote(UNI, SUSHI, amountIn);
        emit log_named_decimal_uint("1 WETH in would return (WETH)", wouldComeBack, 18);

        bytes32 reservesBefore = _reservesHash();
        uint256 balanceBefore = IERC20(WETH).balanceOf(TRADER);

        vm.expectRevert(abi.encodeWithSelector(TwoPoolArb.NotProfitable.selector, amountIn, wouldComeBack));
        vm.prank(TRADER);
        arb.roundTrip(UNI, SUSHI, WETH, amountIn);

        require(_reservesHash() == reservesBefore, "a reverted round trip changed pool reserves");
        require(IERC20(WETH).balanceOf(TRADER) == balanceBefore, "a reverted round trip moved the trader's WETH");
    }

    // ---- Scenario 2 -------------------------------------------------------

    function test_AfterLargeTrade_RoundTripEarnsExactlyThePredictedProfit() public {
        emit log_named_decimal_int("gap before the large trade (bps)", _gapBps100(), 2);
        (uint256 uniUsdcBefore, uint256 uniWethBefore) = _reserves(UNI);
        uint256 whaleReceived = _whaleSellsIntoSushi();
        emit log_named_decimal_uint("large trade sold (WETH)", WHALE_SELLS, 18);
        emit log_named_decimal_uint("large trade received (USDC)", whaleReceived, 6);
        emit log_named_decimal_int("gap after the large trade (bps)", _gapBps100(), 2);

        // WETH is now cheap on SushiSwap: sell WETH on Uniswap, buy it back on SushiSwap.
        uint256 amountIn = _candidateInput(UNI, SUSHI);
        require(amountIn > 0, "no profitable candidate after the large trade");
        uint256 predictedProfit = _quote(UNI, SUSHI, amountIn) - amountIn;
        emit log_named_decimal_uint("candidate input (WETH)", amountIn, 18);
        emit log_named_decimal_uint(
            "first swap quote (USDC)", V2Math.amountOut(amountIn, uniWethBefore, uniUsdcBefore), 6
        );
        emit log_named_decimal_uint("predicted profit (WETH)", predictedProfit, 18);

        // A smaller and a larger input both earn less. Each trial is undone.
        uint256 snapshot = vm.snapshotState();
        uint256 profitSmaller = _roundTripAs(TRADER, amountIn * 90 / 100);
        require(vm.revertToState(snapshot), "could not restore the pools after the smaller trial");
        uint256 profitLarger = _roundTripAs(TRADER, amountIn * 110 / 100);
        require(vm.revertToState(snapshot), "could not restore the pools after the larger trial");

        uint256 balanceBefore = IERC20(WETH).balanceOf(TRADER);
        uint256 gasBefore = gasleft();
        uint256 profit = _roundTripAs(TRADER, amountIn);
        uint256 gasUsed = gasBefore - gasleft();

        require(profit == predictedProfit, "profit differs from the reserve quote");
        require(IERC20(WETH).balanceOf(TRADER) == balanceBefore + profit, "trader balance does not show the profit");
        require(profitSmaller < profit && profitLarger < profit, "the candidate did not beat both trial sizes");

        emit log_named_decimal_uint("profit at 90% of candidate input (WETH)", profitSmaller, 18);
        emit log_named_decimal_uint("profit at 110% of candidate input (WETH)", profitLarger, 18);
        emit log_named_decimal_uint("actual profit (WETH)", profit, 18);
        emit log_named_decimal_uint("round trip return (WETH)", amountIn + profit, 18);
        _logValuation(uniUsdcBefore, uniWethBefore, whaleReceived, profit);
        emit log_named_uint("gasleft delta around _roundTripAs in this test", gasUsed);
        emit log_named_decimal_int("gap after the round trip (bps)", _gapBps100(), 2);
        emit log_named_decimal_uint("candidate input after the round trip (WETH)", _candidateInput(UNI, SUSHI), 18);
    }

    function test_ExactBreakEvenRevertsAndChangesNothing() public {
        _whaleSellsIntoSushi();
        (uint256 sushiUsdc, uint256 sushiWeth) = _reserves(SUSHI);
        // Start with exactly what SushiSwap would pay for one micro-USDC.
        uint256 amountIn = V2Math.amountOut(1, sushiUsdc, sushiWeth);
        require(amountIn > 0 && _quote(UNI, SUSHI, amountIn) == amountIn, "expected an exact break-even quote");

        bytes32 reservesBefore = _reservesHash();
        uint256 balanceBefore = IERC20(WETH).balanceOf(TRADER);
        vm.expectRevert(abi.encodeWithSelector(TwoPoolArb.NotProfitable.selector, amountIn, amountIn));
        vm.prank(TRADER);
        arb.roundTrip(UNI, SUSHI, WETH, amountIn);

        require(_reservesHash() == reservesBefore, "break-even round trip changed pool reserves");
        require(IERC20(WETH).balanceOf(TRADER) == balanceBefore, "break-even round trip moved the trader's WETH");
        emit log_named_uint("break-even input and quoted return (wei of WETH)", amountIn);
    }

    // ---- Scenario 3 -------------------------------------------------------

    function test_SecondArbitrageurWithTheSameTradeReverts() public {
        _whaleSellsIntoSushi();
        uint256 amountIn = _candidateInput(UNI, SUSHI);
        require(amountIn > 0, "no profitable candidate after the large trade");

        // Both saw the same state and computed the same trade. RIVAL lands first.
        uint256 rivalProfit = _roundTripAs(RIVAL, amountIn);
        require(rivalProfit > 0, "first arbitrageur should profit");

        uint256 wouldComeBack = _quote(UNI, SUSHI, amountIn);
        uint256 balanceBefore = IERC20(WETH).balanceOf(TRADER);
        vm.expectRevert(abi.encodeWithSelector(TwoPoolArb.NotProfitable.selector, amountIn, wouldComeBack));
        vm.prank(TRADER);
        arb.roundTrip(UNI, SUSHI, WETH, amountIn);

        require(IERC20(WETH).balanceOf(TRADER) == balanceBefore, "the losing arbitrageur's WETH moved");
        emit log_named_decimal_uint("first arbitrageur's profit (WETH)", rivalProfit, 18);
        emit log_named_decimal_uint("second would have got back (WETH)", wouldComeBack, 18);
        emit log_named_decimal_uint("for an input of (WETH)", amountIn, 18);
    }

    // ---- Helpers ----------------------------------------------------------

    /// Wraps conjured ETH into WETH for `who` and lets the arb contract spend it.
    function _fund(address who, uint256 amount) private {
        vm.deal(address(this), amount);
        IWETH(WETH).deposit{value: amount}(); // PF-8
        require(IERC20(WETH).transfer(who, amount), "WETH transfer failed");
        vm.prank(who);
        IERC20(WETH).approve(address(arb), type(uint256).max);
    }

    function _whaleSellsIntoSushi() private returns (uint256 usdcOut) {
        (uint256 usdcReserve, uint256 wethReserve) = _reserves(SUSHI);
        usdcOut = V2Math.amountOut(WHALE_SELLS, wethReserve, usdcReserve);
        uint256 balanceBefore = IERC20(USDC).balanceOf(WHALE);
        vm.prank(WHALE);
        require(IERC20(WETH).transfer(address(SUSHI), WHALE_SELLS), "WETH transfer failed");
        SUSHI.swap(usdcOut, 0, WHALE, ""); // USDC is token0 (PF-3)
        require(IERC20(USDC).balanceOf(WHALE) == balanceBefore + usdcOut, "seller did not receive the quoted USDC");
    }

    function _roundTripAs(address who, uint256 amountIn) private returns (uint256) {
        vm.prank(who);
        return arb.roundTrip(UNI, SUSHI, WETH, amountIn);
    }

    /// (USDC reserve, WETH reserve). USDC is token0 in both pools (PF-3).
    function _reserves(IPair pair) private view returns (uint256 usdc, uint256 weth) {
        (uint112 reserve0, uint112 reserve1,) = pair.getReserves();
        return (reserve0, reserve1);
    }

    function _reservesHash() private view returns (bytes32) {
        (uint256 a, uint256 b) = _reserves(UNI);
        (uint256 c, uint256 d) = _reserves(SUSHI);
        return keccak256(abi.encode(a, b, c, d));
    }

    /// WETH that comes back from WETH -> USDC in `first`, USDC -> WETH in `second`.
    function _quote(IPair first, IPair second, uint256 amountIn) private view returns (uint256) {
        (uint256 usdc1, uint256 weth1) = _reserves(first);
        (uint256 usdc2, uint256 weth2) = _reserves(second);
        return V2Math.amountOut(V2Math.amountOut(amountIn, weth1, usdc1), usdc2, weth2);
    }

    function _insideFeeBand() private view returns (bool) {
        (uint256 uniUsdc, uint256 uniWeth) = _reserves(UNI);
        (uint256 sushiUsdc, uint256 sushiWeth) = _reserves(SUSHI);
        uint256 forward = uniUsdc * sushiWeth;
        uint256 reverse = sushiUsdc * uniWeth;
        return 997 ** 2 * forward <= 1000 ** 2 * reverse && 997 ** 2 * reverse <= 1000 ** 2 * forward;
    }

    function _candidateInput(IPair first, IPair second) private view returns (uint256) {
        (uint256 usdc1, uint256 weth1) = _reserves(first);
        (uint256 usdc2, uint256 weth2) = _reserves(second);
        return Sizing.candidateInput(usdc1, weth1, usdc2, weth2);
    }

    /// SushiSwap price relative to Uniswap price, in hundredths of a basis point.
    function _gapBps100() private view returns (int256) {
        (uint256 uniUsdc, uint256 uniWeth) = _reserves(UNI);
        (uint256 sushiUsdc, uint256 sushiWeth) = _reserves(SUSHI);
        return int256(sushiUsdc * uniWeth * 1_000_000 / (sushiWeth * uniUsdc)) - 1_000_000;
    }

    function _logValuation(uint256 uniUsdc, uint256 uniWeth, uint256 usdcReceived, uint256 wethProfit) private {
        uint256 saleValue = WHALE_SELLS * uniUsdc / uniWeth;
        uint256 profitValue = wethProfit * uniUsdc / uniWeth;
        uint256 shortfall = saleValue - usdcReceived;
        emit log_named_decimal_uint("WETH sold at pre-sale Uniswap price (USDC)", saleValue, 6);
        emit log_named_decimal_uint("seller shortfall (USDC)", shortfall, 6);
        emit log_named_decimal_uint("actual profit at pre-sale Uniswap price (USDC)", profitValue, 6);
        emit log_named_decimal_uint("shortfall less arbitrage profit (USDC)", shortfall - profitValue, 6);
    }
}

library Sizing {
    function candidateInput(uint256 usdc1, uint256 weth1, uint256 usdc2, uint256 weth2)
        internal
        pure
        returns (uint256)
    {
        uint256 seed = splitRootSeed(usdc1, weth1, usdc2, weth2);
        if (seed == 0) return 0;
        uint256 middle = V2Math.amountOut(seed, weth1, usdc1);

        // Invert the first hop with ceiling division: this is the least WETH that buys this much USDC.
        uint256 denominator = 997 * (usdc1 - middle);
        uint256 input = (1000 * weth1 * middle + denominator - 1) / denominator;
        return V2Math.amountOut(middle, usdc2, weth2) > input ? input : 0;
    }

    function splitRootSeed(uint256 usdc1, uint256 weth1, uint256 usdc2, uint256 weth2) internal pure returns (uint256) {
        uint256 a = 997 * 997 * usdc1 * weth2;
        uint256 b = 1000 * 1000 * weth1 * usdc2;
        if (a <= b) return 0;
        // Taking the roots separately avoids overflow when a * b exceeds uint256.
        uint256 root = _sqrt(a) * _sqrt(b);
        if (root <= b) return 0;
        uint256 c = 997 * (1000 * usdc2 + 997 * usdc1);
        return (root - b) / c;
    }

    function _sqrt(uint256 x) private pure returns (uint256 y) {
        if (x == 0) return 0;
        uint256 z = (x + 1) / 2;
        y = x;
        while (z < y) {
            y = z;
            z = (x / z + z) / 2;
        }
    }
}

contract SizingTest {
    function test_FirstHopRoundingAtBlock26499325() public pure {
        // (micro-USDC, wei) after the local 5 WETH sale on the audited block.
        uint256 usdc1 = 8_386_961_259_765;
        uint256 weth1 = 4_928_539_045_596_859_287_675;
        uint256 usdc2 = 102_020_670_104;
        uint256 weth2 = 69_563_105_774_355_640_912;
        uint256 published = 4_406_347_091_505_514_387;
        uint256 smaller = 4_406_347_091_025_662_580;
        uint256 middle = 7_469_187_385;

        uint256 splitSeed = Sizing.splitRootSeed(usdc1, weth1, usdc2, weth2);
        require(splitSeed == published, "split-root seed");
        require(V2Math.amountOut(splitSeed, weth1, usdc1) == middle, "split-root first hop");
        require(V2Math.amountOut(4_406_347_091_505_514_388, weth1, usdc1) == middle, "joint-root first hop");
        require(V2Math.amountOut(smaller, weth1, usdc1) == middle, "smaller first hop");
        require(V2Math.amountOut(smaller - 1, weth1, usdc1) < middle, "lower edge");
        uint256 back = V2Math.amountOut(middle, usdc2, weth2);
        require(back == 4_732_193_294_363_645_966, "second hop");
        require((back - smaller) - (back - published) == 479_851_807, "profit difference");
        require(Sizing.candidateInput(usdc1, weth1, usdc2, weth2) == smaller, "input overspends for the same USDC");
    }
}
