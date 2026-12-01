// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

import {
    FundingComparison,
    Funding,
    IERC20,
    IPair,
    IFeeCollector,
    V2Math,
    UNI,
    SUSHI,
    USDC,
    WETH,
    AAVE,
    VAULT
} from "../src/FundingComparison.sol";

interface Vm {
    function createSelectFork(string calldata url, uint256 blockNumber) external returns (uint256);
    function loadAllocs(string calldata path) external;
    function envOr(string calldata key, string calldata value) external view returns (string memory);
    function envOr(string calldata key, uint256 value) external view returns (uint256);
    function deal(address account, uint256 newBalance) external;
    function expectRevert(bytes calldata reason) external;
    function expectCall(address callee, bytes calldata data) external;
    function mockCall(address callee, bytes calldata data, bytes calldata returnData) external;
    function snapshotGasLastFrame(string calldata name) external returns (uint256 gasUsed);
}

interface IWethDeposit {
    function deposit() external payable;
}

abstract contract FundingFork {
    Vm internal constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));
    uint256 internal constant RECORDED_BLOCK = 26_527_187;
    uint256 internal constant PRINCIPAL = 4.411703929376820811 ether; // Lesson 4's WETH input.

    function _selectFork(uint256 forkBlock) internal {
        string memory allocs = vm.envOr("FUNDING_ALLOCS", string(""));
        if (bytes(allocs).length == 0) {
            string memory url = vm.envOr("RPC_URL", string("https://eth.drpc.org"));
            vm.createSelectFork(url, forkBlock);
        } else {
            vm.loadAllocs(allocs);
        }
        require(block.chainid == 1 && block.number == forkBlock, "expected pinned Ethereum fork");
    }

    function _sellWethIntoSushi(uint256 wethIn) internal returns (uint256 usdcOut) {
        (uint112 usdc, uint112 weth,) = SUSHI.getReserves();
        usdcOut = V2Math.amountOut(wethIn, weth, usdc);
        require(WETH.transfer(address(SUSHI), wethIn), "fund whale sale");
        SUSHI.swap(usdcOut, 0, address(this), "");
    }
}

contract FundingComparisonTest is FundingFork {
    uint256 private constant WHALE_SALE = 5 ether;

    struct Reserves {
        uint256 usdc;
        uint256 weth;
    }

    FundingComparison private ownFunds;
    FundingComparison private borrower;
    Reserves private uniBefore;
    Reserves private sushiBefore;
    uint256 private usdcOut;
    uint256 private wethBack;
    address private aToken;
    IFeeCollector private collector;
    uint256 private aTokenWethBefore;
    uint256 private vaultWethBefore;
    uint256 private collectorWethBefore;
    uint256 private aaveFee;
    uint256 private balancerFee;

    event log_named_uint(string key, uint256 val);

    function setUp() public {
        _selectFork(vm.envOr("FORK_BLOCK", RECORDED_BLOCK));

        ownFunds = new FundingComparison();
        borrower = new FundingComparison();
        vm.deal(address(this), WHALE_SALE + PRINCIPAL);
        IWethDeposit(address(WETH)).deposit{value: WHALE_SALE + PRINCIPAL}();
        require(WETH.transfer(address(ownFunds), PRINCIPAL), "fund own-capital route");
        require(WETH.balanceOf(address(borrower)) == 0 && USDC.balanceOf(address(borrower)) == 0, "borrower funded");

        uint256 whaleUsdc = _sellWethIntoSushi(WHALE_SALE);

        // All four test calls start from this post-sale state. Quote and take
        // the before balances in setUp, outside the measured call.
        uniBefore = _reserves(UNI);
        sushiBefore = _reserves(SUSHI);
        usdcOut = V2Math.amountOut(PRINCIPAL, uniBefore.weth, uniBefore.usdc);
        wethBack = V2Math.amountOut(usdcOut, sushiBefore.usdc, sushiBefore.weth);

        aToken = AAVE.getReserveAToken(address(WETH));
        collector = VAULT.getProtocolFeesCollector();
        aTokenWethBefore = WETH.balanceOf(aToken);
        vaultWethBefore = WETH.balanceOf(address(VAULT));
        collectorWethBefore = WETH.balanceOf(address(collector));
        uint256 aaveBps = AAVE.FLASHLOAN_PREMIUM_TOTAL();
        uint256 balancerRate = collector.getFlashLoanFeePercentage();
        aaveFee = (PRINCIPAL * aaveBps + 9_999) / 10_000;
        balancerFee = (PRINCIPAL * balancerRate + 1e18 - 1) / 1e18;
        emit log_named_uint("fork block", block.number);
        emit log_named_uint("WETH sold into SushiSwap (wei)", WHALE_SALE);
        emit log_named_uint("USDC the whale received (base units)", whaleUsdc);
        emit log_named_uint("Aave premium (bps)", aaveBps);
        emit log_named_uint("Vault fee rate (1e18 = 100%)", balancerRate);
        emit log_named_uint("route input (WETH wei)", PRINCIPAL);
        emit log_named_uint("first leg output (USDC base units)", usdcOut);
        emit log_named_uint("second leg output (WETH wei)", wethBack);
    }

    function test_OwnCapital() public {
        _measure(ownFunds, Funding.Own, PRINCIPAL, 0, "own WETH");
        _assertLenderBalances(0, 0);
    }

    function test_PairFlashSwap() public {
        _measure(borrower, Funding.Pair, 0, 0, "pair flash swap");
        _assertLenderBalances(0, 0);
    }

    function test_AaveFlashLoan() public {
        _measure(borrower, Funding.Aave, 0, aaveFee, "Aave flash loan");
        _assertLenderBalances(aaveFee, 0);
        require(WETH.allowance(address(borrower), address(AAVE)) == 0, "unspent Aave allowance");
    }

    function test_BalancerFlashLoan() public {
        _measure(borrower, Funding.Balancer, 0, balancerFee, "Balancer flash loan");
        _assertLenderBalances(0, balancerFee);
    }

    function test_BalancerPaysRoundedFeeToCollector() public {
        _setVaultFeeToOneBasisPoint();
        uint256 expectedFee = 441_170_392_937_683; // One basis point of PRINCIPAL, rounded up to wei.
        borrower.run(Funding.Balancer, PRINCIPAL, true);
        _assertLenderBalances(0, expectedFee);
        require(WETH.balanceOf(address(borrower)) == wethBack - PRINCIPAL - expectedFee, "profit after Vault fee");
    }

    function _measure(
        FundingComparison trader,
        Funding source,
        uint256 startingWeth,
        uint256 expectedFee,
        string memory gasLabel
    ) private {
        trader.run(source, PRINCIPAL, true);
        // With call isolation, this is the settled gas of run, including intrinsic gas and refunds.
        uint256 gasUsed = vm.snapshotGasLastFrame(gasLabel);

        // Check each leg in both tokens. The pair flash swap takes USDC
        // first and sends WETH later, so all four routes leave these reserves.
        _assertReserves(UNI, uniBefore.usdc - usdcOut, uniBefore.weth + PRINCIPAL);
        _assertReserves(SUSHI, sushiBefore.usdc + usdcOut, sushiBefore.weth - wethBack);
        uint256 profit = WETH.balanceOf(address(trader)) - startingWeth;
        require(USDC.balanceOf(address(trader)) == 0, "leftover USDC");
        require(profit + expectedFee == wethBack - PRINCIPAL, "profit and fee differ from gross gain");
        emit log_named_uint("profit after lender fee, before gas (WETH wei)", profit);
        emit log_named_uint("additional lender fee (WETH wei)", expectedFee);
        emit log_named_uint("gas used by the isolated run transaction", gasUsed);
    }

    function test_PairRefusesUnpaidSwap() public {
        vm.expectRevert(bytes("UniswapV2: INSUFFICIENT_INPUT_AMOUNT"));
        borrower.run(Funding.Pair, PRINCIPAL, false);
        _assertRollback();
    }

    function test_AaveCannotCollectWithoutApproval() public {
        // WETH9 reverts when the Pool tries to collect without an allowance.
        vm.expectCall(
            address(WETH),
            abi.encodeWithSignature(
                "transferFrom(address,address,uint256)", address(borrower), aToken, PRINCIPAL + aaveFee
            )
        );
        (bool success, bytes memory reason) =
            address(borrower).call(abi.encodeCall(FundingComparison.run, (Funding.Aave, PRINCIPAL, false)));
        require(!success && reason.length == 0, "expected empty WETH9 revert");
        _assertRollback();
    }

    function test_VaultRefusesUnpaidLoan() public {
        vm.expectRevert(bytes("BAL#515"));
        borrower.run(Funding.Balancer, PRINCIPAL, false);
        _assertRollback();
    }

    function test_VaultRefusesPrincipalWithoutFee() public {
        _setVaultFeeToOneBasisPoint();
        IERC20[] memory tokens = new IERC20[](1);
        tokens[0] = WETH;
        uint256[] memory amounts = new uint256[](1);
        amounts[0] = 1 wei;
        uint256 balanceBefore = WETH.balanceOf(address(this));

        vm.expectRevert(bytes("BAL#602"));
        VAULT.flashLoan(address(this), tokens, amounts, "");
        _assertLenderBalances(0, 0);
        require(WETH.balanceOf(address(this)) == balanceBefore, "recipient balance after revert");
    }

    // This test recipient returns the entire principal and pays no fee.
    function receiveFlashLoan(IERC20[] calldata, uint256[] calldata amounts, uint256[] calldata fees, bytes calldata)
        external
    {
        require(msg.sender == address(VAULT), "expected Vault callback");
        require(fees[0] == 1 wei, "expected fee rounded up to one wei");
        require(WETH.transfer(address(VAULT), amounts[0]), "return principal");
    }

    function _setVaultFeeToOneBasisPoint() private {
        // Override only the rate getter. The forked Vault computes and checks the fee.
        vm.mockCall(address(collector), abi.encodeCall(IFeeCollector.getFlashLoanFeePercentage, ()), abi.encode(1e14));
    }

    function _assertRollback() private view {
        _assertReserves(UNI, uniBefore.usdc, uniBefore.weth);
        _assertReserves(SUSHI, sushiBefore.usdc, sushiBefore.weth);
        _assertLenderBalances(0, 0);
        require(
            WETH.balanceOf(address(borrower)) == 0 && USDC.balanceOf(address(borrower)) == 0, "borrower kept tokens"
        );
    }

    function _assertLenderBalances(uint256 aaveGain, uint256 collectorGain) private view {
        require(WETH.balanceOf(aToken) == aTokenWethBefore + aaveGain, "aToken custody balance");
        require(WETH.balanceOf(address(VAULT)) == vaultWethBefore, "Vault custody balance");
        require(WETH.balanceOf(address(collector)) == collectorWethBefore + collectorGain, "Vault collector balance");
    }

    function _assertReserves(IPair pair, uint256 expectedUsdc, uint256 expectedWeth) private view {
        Reserves memory reserves = _reserves(pair);
        require(reserves.usdc == expectedUsdc && reserves.weth == expectedWeth, "unexpected pool reserves");
    }

    function _reserves(IPair pair) private view returns (Reserves memory) {
        (uint112 usdc, uint112 weth,) = pair.getReserves();
        return Reserves(usdc, weth);
    }
}

contract FundingSmallGapTest is FundingFork {
    function test_SmallerGapRejectsAaveAndPaysZeroFeeBalancer() public {
        _selectFork(RECORDED_BLOCK);
        uint256 sale = 2.5 ether;
        vm.deal(address(this), sale);
        IWethDeposit(address(WETH)).deposit{value: sale}();
        _sellWethIntoSushi(sale);

        FundingComparison borrower = new FundingComparison();
        vm.expectRevert(bytes("no WETH profit"));
        borrower.run(Funding.Aave, PRINCIPAL, true);

        borrower.run(Funding.Balancer, PRINCIPAL, true);
        require(WETH.balanceOf(address(borrower)) == 1_884_119_428_790_362, "smaller sale profit before gas");
    }
}

/// Replay the two integer quotes with reserves and lender rates read at block 26,527,187.
contract FundingMathTest {
    function test_SmallerGapCoversZeroPremiumButNotAavePremium() public pure {
        uint256 principal = 4.411703929376820811 ether;
        uint256 uniUsdc = 8_272_851_997_870;
        uint256 uniWeth = 5_000.342211666266551105 ether;
        uint256 sushiUsdc = 108_389_371_450;
        uint256 sushiWeth = 65.488480076670939076 ether;
        uint256 usdcOut = V2Math.amountOut(principal, uniWeth, uniUsdc);

        uint256 whaleSale = 2.5 ether;
        uint256 whaleUsdc = V2Math.amountOut(whaleSale, sushiWeth, sushiUsdc);
        uint256 wethBack = V2Math.amountOut(usdcOut, sushiUsdc - whaleUsdc, sushiWeth + whaleSale);
        uint256 aavePremium = (principal * 5 + 9_999) / 10_000;
        require(wethBack - principal == 1_884_119_428_790_362, "gain with zero premium, before gas");
        require(wethBack < principal + aavePremium, "expected Aave premium to exceed the gain");
    }
}
