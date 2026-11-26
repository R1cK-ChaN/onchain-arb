// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

import {FlashSwapArb, IPair, IERC20, V2Math} from "../src/FlashSwapArb.sol";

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

/// Runs against a local copy of Ethereum mainnet. Nothing here reaches a
/// live network: the accounts are made up and their ETH is conjured by
/// `vm.deal`.
contract FlashSwapArbTest {
    Vm private constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));

    // PF-1, PF-3
    address private constant USDC = 0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48;
    address private constant WETH = 0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2;
    IPair private constant UNI = IPair(0xB4e16d0168e52d35CaCD2c6185b44281Ec28C9Dc);
    IPair private constant SUSHI = IPair(0x397FF1542f962076d0BFE58eA045FfA2d347ACa0);

    /// Owns no WETH, no USDC and no ETH, and has approved nothing.
    address private constant TRADER = address(0xA11CE);
    address private constant WHALE = address(0xCAFE);

    /// The trade that opens the gap: this much WETH sold into SushiSwap.
    uint256 private constant WHALE_SELLS = 5 ether;

    FlashSwapArb private arb;

    event log_named_uint(string key, uint256 val);
    event log_named_decimal_uint(string key, uint256 val, uint256 decimals);

    function setUp() public {
        string memory url = vm.envOr("RPC_URL", string("https://ethereum-rpc.publicnode.com"));
        uint256 forkBlock = vm.envOr("FORK_BLOCK", uint256(0));
        if (forkBlock == 0) vm.createSelectFork(url);
        else vm.createSelectFork(url, forkBlock);

        arb = new FlashSwapArb();
        _giveWeth(WHALE, WHALE_SELLS);
        emit log_named_uint("fork block", block.number);
    }

    // ---- Scenario 1 -------------------------------------------------------

    function test_WithNothing_FlashRoundTripEarnsTheLesson3Profit() public {
        require(IERC20(WETH).balanceOf(TRADER) == 0 && TRADER.balance == 0, "the trader should start with nothing");
        _whaleSellsIntoSushi();

        // The same input and the same prediction as lesson 3.
        uint256 amountIn = _bestInput(UNI, SUSHI);
        require(amountIn > 0, "the large trade did not open a profitable gap");
        uint256 predictedProfit = _quote(UNI, SUSHI, amountIn) - amountIn;

        vm.prank(TRADER);
        uint256 gasBefore = gasleft();
        uint256 profit = arb.flashRoundTrip(UNI, SUSHI, WETH, amountIn);
        uint256 gasUsed = gasBefore - gasleft();

        require(profit == predictedProfit, "profit differs from the off-chain prediction");
        require(IERC20(WETH).balanceOf(TRADER) == predictedProfit, "trader balance does not show the profit");
        require(
            IERC20(WETH).balanceOf(address(arb)) == 0 && IERC20(USDC).balanceOf(address(arb)) == 0,
            "the contract kept tokens"
        );

        emit log_named_decimal_uint("trader's WETH before", 0, 18);
        emit log_named_decimal_uint("round-trip size (WETH)", amountIn, 18);
        emit log_named_decimal_uint("predicted profit (WETH)", predictedProfit, 18);
        emit log_named_decimal_uint("trader's WETH after", IERC20(WETH).balanceOf(TRADER), 18);
        emit log_named_uint("gas used by the call, without the 21,000 base", gasUsed);
    }

    // ---- Scenario 2 -------------------------------------------------------

    function test_InsideFeeBand_FlashRoundTripRevertsAndChangesNothing() public {
        require(
            _bestInput(UNI, SUSHI) == 0 && _bestInput(SUSHI, UNI) == 0,
            "this fork block already holds a real gap; run again at another block"
        );
        uint256 amountIn = 1 ether;
        uint256 wouldComeBack = _quote(UNI, SUSHI, amountIn);
        bytes32 reservesBefore = _reservesHash();

        vm.expectRevert(abi.encodeWithSelector(FlashSwapArb.NotProfitable.selector, amountIn, wouldComeBack));
        vm.prank(TRADER);
        arb.flashRoundTrip(UNI, SUSHI, WETH, amountIn);

        require(_reservesHash() == reservesBefore, "a reverted round trip changed pool reserves");
        emit log_named_decimal_uint("1 WETH borrowed would return (WETH)", wouldComeBack, 18);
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

    /// The WETH input with the largest round-trip profit, or 0 if there is none.
    /// Same formula as lessons 1 and 3.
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
