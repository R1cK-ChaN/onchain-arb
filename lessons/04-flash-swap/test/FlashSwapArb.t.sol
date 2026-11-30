// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

import {FlashSwapArb, IPair, IERC20, V2Math} from "../src/FlashSwapArb.sol";
import {FundedRoundTrip, IFundedToken} from "./FundedRoundTrip.sol";
import {Sizing} from "./Sizing.sol";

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

/// Borrows USDC from a pair and pays back whatever WETH it is told to.
/// Used to show what the pair does when the repayment is too small.
contract Borrower {
    address private immutable weth;

    constructor(address weth_) {
        weth = weth_;
    }

    function borrowUsdc(IPair pair, uint256 usdcOut, uint256 wethRepaid) external {
        pair.swap(usdcOut, 0, address(this), abi.encode(wethRepaid));
    }

    function uniswapV2Call(address, uint256, uint256, bytes calldata data) external {
        require(IERC20(weth).transfer(msg.sender, abi.decode(data, (uint256))), "WETH transfer failed");
    }
}

/// A test double that calls back during swap with a different sender argument.
contract WrongSenderPair {
    address public immutable token0;

    constructor(address usdc) {
        token0 = usdc;
    }

    function getReserves() external pure returns (uint112, uint112, uint32) {
        return (2, 1, 0);
    }

    function swap(uint256 amount0, uint256 amount1, address to, bytes calldata data) external {
        FlashSwapArb(to).uniswapV2Call(address(0), amount0, amount1, data);
    }
}

/// The fork reads mainnet state over RPC. All calls and balance changes run locally.
contract FlashSwapArbTest {
    Vm private constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));

    // PF-1, PF-3
    address private constant USDC = 0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48;
    address private constant WETH = 0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2;
    // PF-103: the USDC/WETH pairs on Uniswap V2 and SushiSwap V2.
    IPair private constant UNI = IPair(0xB4e16d0168e52d35CaCD2c6185b44281Ec28C9Dc);
    IPair private constant SUSHI = IPair(0x397FF1542f962076d0BFE58eA045FfA2d347ACa0);

    /// The flash test checks this address's starting balances at the pinned block.
    address private constant TRADER = address(0xA11CE);
    address private constant WHALE = address(0xCAFE);

    /// The trade that opens the gap: this much WETH sold into SushiSwap.
    uint256 private constant WHALE_SELLS = 5 ether;

    FlashSwapArb private arb;

    event log_named_uint(string key, uint256 val);
    event log_named_decimal_uint(string key, uint256 val, uint256 decimals);

    function setUp() public {
        string memory url = vm.envOr("RPC_URL", string("https://ethereum-rpc.publicnode.com"));
        uint256 forkBlock = vm.envOr("FORK_BLOCK", uint256(26527219));
        vm.createSelectFork(url, forkBlock);

        arb = new FlashSwapArb();
        _giveWeth(WHALE, WHALE_SELLS);
        emit log_named_uint("fork block", block.number);
    }

    // ---- Scenario 1 -------------------------------------------------------

    function test_FlashAndFundedRoutesMatch() public {
        require(
            IERC20(WETH).balanceOf(TRADER) == 0 && IERC20(USDC).balanceOf(TRADER) == 0 && TRADER.balance == 0,
            "the flash trader must start with zero WETH, USDC and ETH"
        );
        _whaleSellsIntoSushi();

        (uint256 uniUsdc, uint256 uniWeth) = _reserves(UNI);
        (uint256 sushiUsdc, uint256 sushiWeth) = _reserves(SUSHI);
        uint256 amountIn = Sizing.candidate(uniUsdc, uniWeth, sushiUsdc, sushiWeth);
        uint256 amountBack = _quote(UNI, SUSHI, amountIn);
        require(amountBack > amountIn, "the chosen size must earn a profit after the sale");
        uint256 snapshot = vm.snapshotState();

        vm.prank(TRADER);
        uint256 gasBefore = gasleft();
        uint256 profit = arb.flashRoundTrip(UNI, SUSHI, WETH, amountIn);
        uint256 flashGas = gasBefore - gasleft();

        require(profit == amountBack - amountIn, "profit differs from the integer quote");
        require(IERC20(WETH).balanceOf(TRADER) == profit, "flash trader did not receive the profit");
        require(
            IERC20(WETH).balanceOf(address(arb)) == 0 && IERC20(USDC).balanceOf(address(arb)) == 0,
            "the contract kept tokens"
        );

        bytes32 flashReserves = _reservesHash();
        require(vm.revertToState(snapshot), "could not restore the post-sale state");
        uint256 fundedGas = _runFundedControl(amountIn, profit);
        require(_reservesHash() == flashReserves, "final pool reserves differ");

        (uint256 finalUniUsdc,) = _reserves(UNI);
        emit log_named_decimal_uint("round-trip size (WETH)", amountIn, 18);
        emit log_named_decimal_uint("USDC from Uniswap", uniUsdc - finalUniUsdc, 6);
        emit log_named_decimal_uint("WETH back from SushiSwap", amountBack, 18);
        emit log_named_decimal_uint("gross profit on each route (WETH)", profit, 18);
        emit log_named_uint("funded call gas", fundedGas);
        emit log_named_uint("flash call gas", flashGas);
    }

    function _runFundedControl(uint256 amountIn, uint256 expectedProfit) private returns (uint256 gasUsed) {
        FundedRoundTrip funded = new FundedRoundTrip();
        uint256 start = 50 ether;
        _giveWeth(TRADER, start);
        vm.prank(TRADER);
        require(IFundedToken(WETH).approve(address(funded), type(uint256).max), "WETH approval failed");

        vm.prank(TRADER);
        uint256 gasBefore = gasleft();
        uint256 profit = funded.roundTrip(UNI, SUSHI, WETH, amountIn);
        gasUsed = gasBefore - gasleft();
        require(profit == expectedProfit, "funded and flash profits differ");
        require(IERC20(WETH).balanceOf(TRADER) == start + profit, "funded trader did not receive the profit");
    }

    // ---- Scenario 2 -------------------------------------------------------

    function test_LosingQuoteRevertsAndPreservesReserves() public {
        uint256 amountIn = 1 ether;
        uint256 wouldComeBack = _quote(UNI, SUSHI, amountIn);
        require(wouldComeBack < amountIn, "the untouched pools must quote a loss at this size");
        bytes32 reservesBefore = _reservesHash();

        vm.expectRevert(abi.encodeWithSelector(FlashSwapArb.NotProfitable.selector, amountIn, wouldComeBack));
        vm.prank(TRADER);
        arb.flashRoundTrip(UNI, SUSHI, WETH, amountIn);

        require(_reservesHash() == reservesBefore, "a reverted round trip changed pool reserves");
        emit log_named_decimal_uint("WETH back for a 1 WETH repayment", wouldComeBack, 18);
    }

    function test_BreakEvenRoundTripRevertsAndPreservesReserves() public {
        _whaleSellsIntoSushi();
        // On this fork the WETH paid for one micro-USDC buys that same unit back.
        (uint256 usdc, uint256 weth) = _reserves(SUSHI);
        uint256 amountIn = V2Math.amountOut(1, usdc, weth);
        require(amountIn > 0 && _quote(UNI, SUSHI, amountIn) == amountIn, "expected a break-even quote");
        bytes32 reservesBefore = _reservesHash();

        vm.expectRevert(abi.encodeWithSelector(FlashSwapArb.NotProfitable.selector, amountIn, amountIn));
        vm.prank(TRADER);
        arb.flashRoundTrip(UNI, SUSHI, WETH, amountIn);

        require(_reservesHash() == reservesBefore, "a break-even round trip changed pool reserves");
    }

    // ---- Scenario 3 -------------------------------------------------------

    function test_PairRefusesARepaymentThatIsTooSmall() public {
        Borrower borrower = new Borrower(WETH);
        _giveWeth(address(borrower), 1 ether);

        (uint256 usdcReserve, uint256 wethReserve) = _reserves(UNI);
        uint256 usdcOut = V2Math.amountOut(1 ether, wethReserve, usdcReserve);
        bytes32 reservesBefore = _reservesHash();

        // Paying 1% less than the price of what was taken: the pair undoes everything.
        vm.expectRevert(bytes("UniswapV2: K"));
        borrower.borrowUsdc(UNI, usdcOut, 0.99 ether);
        require(_reservesHash() == reservesBefore, "a refused repayment changed pool reserves");
        require(IERC20(USDC).balanceOf(address(borrower)) == 0, "the borrower kept USDC it did not pay for");

        // Paying in full: the pair accepts, and this is just an ordinary swap.
        borrower.borrowUsdc(UNI, usdcOut, 1 ether);
        require(IERC20(USDC).balanceOf(address(borrower)) == usdcOut, "the paid-for USDC did not arrive");
        emit log_named_decimal_uint("USDC taken before paying", usdcOut, 6);
    }

    // ---- Scenario 4 -------------------------------------------------------

    function test_CallbackIgnoresCallersOtherThanTheActivePair() public {
        bytes memory data = abi.encode(SUSHI, WETH, USDC, uint256(1 ether), address(this));
        vm.expectRevert(abi.encodeWithSelector(FlashSwapArb.Unauthorized.selector));
        arb.uniswapV2Call(address(arb), 1, 0, data);
    }

    function test_FormerPairCallbackRevertsAfterSuccessfulSwap() public {
        _whaleSellsIntoSushi();
        (uint256 usdc, uint256 weth) = _reserves(UNI);
        uint256 usdcOut = V2Math.amountOut(1 ether, weth, usdc);
        bytes memory data = abi.encode(SUSHI, WETH, USDC, uint256(1 ether), TRADER);
        vm.prank(TRADER);
        arb.flashRoundTrip(UNI, SUSHI, WETH, 1 ether);

        vm.expectRevert(abi.encodeWithSelector(FlashSwapArb.Unauthorized.selector));
        vm.prank(address(UNI));
        arb.uniswapV2Call(address(arb), usdcOut, 0, data);
    }

    function test_ActivePairWithWrongSenderReverts() public {
        IPair first = IPair(address(new WrongSenderPair(USDC)));
        vm.expectRevert(abi.encodeWithSelector(FlashSwapArb.Unauthorized.selector));
        arb.flashRoundTrip(first, SUSHI, WETH, 1 ether);
    }

    // ---- Helpers ----------------------------------------------------------

    /// Wraps conjured ETH into WETH for `who`.
    function _giveWeth(address who, uint256 amount) private {
        vm.deal(address(this), amount);
        IWETH(WETH).deposit{value: amount}(); // PF-8
        require(IERC20(WETH).transfer(who, amount), "WETH transfer failed");
    }

    function _whaleSellsIntoSushi() private returns (uint256 usdcOut) {
        (uint256 usdcReserve, uint256 wethReserve) = _reserves(SUSHI);
        usdcOut = V2Math.amountOut(WHALE_SELLS, wethReserve, usdcReserve);
        vm.prank(WHALE);
        require(IERC20(WETH).transfer(address(SUSHI), WHALE_SELLS), "WETH transfer failed");
        SUSHI.swap(usdcOut, 0, WHALE, ""); // USDC is token0 (PF-3)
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
}
