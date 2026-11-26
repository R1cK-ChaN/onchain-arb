// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

import {TwoPoolArb, IPair, IERC20, V2Math} from "../src/TwoPoolArb.sol";

interface IWETH is IERC20 {
    function deposit() external payable;
}

/// The Foundry cheatcodes this lesson uses. They exist only on the local fork.
interface Vm {
    function createSelectFork(string calldata url) external returns (uint256);
    function createSelectFork(string calldata url, uint256 blockNumber) external returns (uint256);
    function envOr(string calldata name, string calldata defaultValue) external view returns (string memory);
    function envOr(string calldata name, uint256 defaultValue) external view returns (uint256);
    function deal(address account, uint256 newBalance) external;
    function prank(address sender) external;
    function expectRevert(bytes calldata revertData) external;
    function snapshotState() external returns (uint256);
    function revertToState(uint256 snapshotId) external returns (bool);
}

/// Runs against a local copy of Ethereum mainnet. Nothing here reaches a
/// live network: the accounts are made up and their ETH is conjured by
/// `vm.deal`.
contract TwoPoolArbTest {
    Vm private constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));

    // PF-1, PF-3
    address private constant USDC = 0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48;
    address private constant WETH = 0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2;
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
        uint256 forkBlock = vm.envOr("FORK_BLOCK", uint256(0));
        if (forkBlock == 0) vm.createSelectFork(url);
        else vm.createSelectFork(url, forkBlock);

        arb = new TwoPoolArb();
        _fund(TRADER, 50 ether);
        _fund(RIVAL, 50 ether);
        _fund(WHALE, WHALE_SELLS);
        emit log_named_uint("fork block", block.number);
    }

    // ---- Scenario 1 -------------------------------------------------------

    function test_InsideFeeBand_RoundTripRevertsAndChangesNothing() public {
        require(
            _bestInput(UNI, SUSHI) == 0 && _bestInput(SUSHI, UNI) == 0,
            "this fork block already holds a real gap; run again at another block"
        );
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
        uint256 atUniswapPrice = _wethToUsdc(WHALE_SELLS);
        uint256 whaleReceived = _whaleSellsIntoSushi();
        emit log_named_decimal_uint("large trade sold (WETH)", WHALE_SELLS, 18);
        emit log_named_decimal_uint("large trade received (USDC)", whaleReceived, 6);
        emit log_named_decimal_uint("same WETH at the Uniswap price (USDC)", atUniswapPrice, 6);
        emit log_named_decimal_int("gap after the large trade (bps)", _gapBps100(), 2);

        // WETH is now cheap on SushiSwap: sell WETH on Uniswap, buy it back on SushiSwap.
        uint256 amountIn = _bestInput(UNI, SUSHI);
        require(amountIn > 0, "the large trade did not open a profitable gap");
        uint256 predictedProfit = _quote(UNI, SUSHI, amountIn) - amountIn;
        emit log_named_decimal_uint("best input (WETH)", amountIn, 18);
        emit log_named_decimal_uint("predicted profit (WETH)", predictedProfit, 18);

        // A smaller and a larger input both earn less. Each trial is undone.
        uint256 snapshot = vm.snapshotState();
        uint256 profitSmaller = _roundTripAs(TRADER, amountIn * 90 / 100);
        vm.revertToState(snapshot);
        uint256 profitLarger = _roundTripAs(TRADER, amountIn * 110 / 100);
        vm.revertToState(snapshot);

        uint256 balanceBefore = IERC20(WETH).balanceOf(TRADER);
        uint256 gasBefore = gasleft();
        uint256 profit = _roundTripAs(TRADER, amountIn);
        uint256 gasUsed = gasBefore - gasleft();

        require(profit == predictedProfit, "profit differs from the off-chain prediction");
        require(IERC20(WETH).balanceOf(TRADER) == balanceBefore + profit, "trader balance does not show the profit");
        require(profitSmaller < profit && profitLarger < profit, "the computed input is not the best one");

        emit log_named_decimal_uint("profit at 90% of best input (WETH)", profitSmaller, 18);
        emit log_named_decimal_uint("profit at 110% of best input (WETH)", profitLarger, 18);
        emit log_named_decimal_uint("actual profit (WETH)", profit, 18);
        emit log_named_decimal_uint("actual profit (USDC at Uniswap price)", _wethToUsdc(profit), 6);
        emit log_named_uint("gas used by the call, without the 21,000 base", gasUsed);
        emit log_named_decimal_int("gap after the round trip (bps)", _gapBps100(), 2);
        emit log_named_decimal_uint("best input left afterwards (WETH)", _bestInput(UNI, SUSHI), 18);
    }

    // ---- Scenario 3 -------------------------------------------------------

    function test_SecondArbitrageurWithTheSameTradeReverts() public {
        _whaleSellsIntoSushi();
        uint256 amountIn = _bestInput(UNI, SUSHI);
        require(amountIn > 0, "the large trade did not open a profitable gap");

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
        vm.prank(WHALE);
        require(IERC20(WETH).transfer(address(SUSHI), WHALE_SELLS), "WETH transfer failed");
        SUSHI.swap(usdcOut, 0, WHALE, ""); // USDC is token0 (PF-3)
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

    /// The WETH input with the largest round-trip profit, or 0 if there is none.
    /// Same formula as lesson 1, with WETH as the token that goes in and comes back.
    /// sqrt(a * b) is taken as sqrt(a) * sqrt(b) because a * b does not fit in 256 bits.
    function _bestInput(IPair first, IPair second) private view returns (uint256) {
        (uint256 usdc1, uint256 weth1) = _reserves(first);
        (uint256 usdc2, uint256 weth2) = _reserves(second);
        uint256 a = 997 * 997 * usdc1 * weth2;
        uint256 b = 1000 * 1000 * weth1 * usdc2;
        uint256 c = 997 * (1000 * usdc2 + 997 * usdc1);
        if (a <= b) return 0;
        uint256 root = _sqrt(a) * _sqrt(b);
        if (root <= b) return 0;
        return (root - b) / c;
    }

    /// SushiSwap price relative to Uniswap price, in hundredths of a basis point.
    function _gapBps100() private view returns (int256) {
        (uint256 uniUsdc, uint256 uniWeth) = _reserves(UNI);
        (uint256 sushiUsdc, uint256 sushiWeth) = _reserves(SUSHI);
        return int256(sushiUsdc * uniWeth * 1_000_000 / (sushiWeth * uniUsdc)) - 1_000_000;
    }

    function _wethToUsdc(uint256 weth) private view returns (uint256) {
        (uint256 usdcReserve, uint256 wethReserve) = _reserves(UNI);
        return weth * usdcReserve / wethReserve;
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
