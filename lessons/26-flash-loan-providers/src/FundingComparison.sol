// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

interface IERC20 {
    function balanceOf(address account) external view returns (uint256);
    function allowance(address owner, address spender) external view returns (uint256);
    function approve(address spender, uint256 amount) external returns (bool);
    function transfer(address to, uint256 amount) external returns (bool);
}

interface IPair {
    function getReserves() external view returns (uint112, uint112, uint32);
    function swap(uint256 amount0Out, uint256 amount1Out, address to, bytes calldata data) external;
}

interface IAavePool {
    function FLASHLOAN_PREMIUM_TOTAL() external view returns (uint128);
    function getReserveAToken(address asset) external view returns (address);
    function flashLoanSimple(
        address receiver,
        address asset,
        uint256 amount,
        bytes calldata params,
        uint16 referralCode
    ) external;
}

interface IFeeCollector {
    function getFlashLoanFeePercentage() external view returns (uint256);
}

interface IVault {
    function getProtocolFeesCollector() external view returns (IFeeCollector);
    function flashLoan(address recipient, IERC20[] calldata tokens, uint256[] calldata amounts, bytes calldata userData)
        external;
}

// Mainnet tokens and pairs (PF-103), Aave Pool (PF-104) and Balancer Vault (PF-105).
IERC20 constant USDC = IERC20(0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48);
IERC20 constant WETH = IERC20(0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2);
IPair constant UNI = IPair(0xB4e16d0168e52d35CaCD2c6185b44281Ec28C9Dc);
IPair constant SUSHI = IPair(0x397FF1542f962076d0BFE58eA045FfA2d347ACa0);
IAavePool constant AAVE = IAavePool(0x87870Bca3F3fD6335C3F4ce8392D69350B4fA4E2);
IVault constant VAULT = IVault(0xBA12222222228d8Ba445958a75a0704d566BF2C8);

enum Funding {
    Own,
    Pair,
    Aave,
    Balancer
}

library V2Math {
    // PF-4. The integer division rounds the output down in the token's smallest unit.
    function amountOut(uint256 amountIn, uint256 reserveIn, uint256 reserveOut) internal pure returns (uint256) {
        uint256 amountInWithFee = amountIn * 997;
        return amountInWithFee * reserveOut / (reserveIn * 1000 + amountInWithFee);
    }
}

/// Local fork trader. Its WETH balance after settlement includes the profit.
contract FundingComparison {
    address private immutable trader = msg.sender;
    bool private awaitingVaultCallback;

    /// Set repay to false in a failure test to leave settlement to the lender.
    function run(Funding source, uint256 amountIn, bool repay) external {
        require(msg.sender == trader, "trader only");
        if (source == Funding.Own) {
            _roundTrip(amountIn, 0);
        } else if (source == Funding.Pair) {
            // PF-9. Take the first leg's USDC and pay its WETH input in the callback.
            UNI.swap(_quoteUsdc(amountIn), 0, address(this), abi.encode(amountIn, repay));
        } else if (source == Funding.Aave) {
            AAVE.flashLoanSimple(address(this), address(WETH), amountIn, abi.encode(repay), 0);
        } else {
            IERC20[] memory tokens = new IERC20[](1);
            tokens[0] = WETH;
            uint256[] memory amounts = new uint256[](1);
            amounts[0] = amountIn;
            // PF-105. This callback has no initiator argument. Only accept our own request.
            awaitingVaultCallback = true;
            VAULT.flashLoan(address(this), tokens, amounts, abi.encode(repay));
            awaitingVaultCallback = false;
        }
    }

    function uniswapV2Call(address sender, uint256 usdcOut, uint256, bytes calldata data) external {
        require(msg.sender == address(UNI) && sender == address(this), "unexpected pair callback");
        (uint256 wethOwed, bool repay) = abi.decode(data, (uint256, bool));
        require(USDC.transfer(address(SUSHI), usdcOut), "send USDC");
        _sellUsdc(usdcOut, wethOwed);
        if (repay) require(WETH.transfer(address(UNI), wethOwed), "repay pair");
    }

    // PF-104. The Pool pulls the amount and premium after this callback returns true.
    function executeOperation(address asset, uint256 amount, uint256 premium, address initiator, bytes calldata params)
        external
        returns (bool)
    {
        require(
            msg.sender == address(AAVE) && initiator == address(this) && asset == address(WETH),
            "unexpected Aave callback"
        );
        _roundTrip(amount, premium);
        if (abi.decode(params, (bool))) require(WETH.approve(address(AAVE), amount + premium), "approve Aave");
        return true;
    }

    // PF-105. The Vault reads its WETH balance after this callback returns.
    function receiveFlashLoan(
        IERC20[] calldata tokens,
        uint256[] calldata amounts,
        uint256[] calldata feeAmounts,
        bytes calldata userData
    ) external {
        require(msg.sender == address(VAULT) && awaitingVaultCallback, "unexpected Vault callback");
        require(tokens.length == 1 && tokens[0] == WETH, "expected WETH");
        _roundTrip(amounts[0], feeAmounts[0]);
        if (abi.decode(userData, (bool))) {
            require(WETH.transfer(address(VAULT), amounts[0] + feeAmounts[0]), "repay Vault");
        }
    }

    function _quoteUsdc(uint256 wethIn) private view returns (uint256) {
        (uint112 usdcReserve, uint112 wethReserve,) = UNI.getReserves(); // PF-3
        return V2Math.amountOut(wethIn, wethReserve, usdcReserve);
    }

    function _roundTrip(uint256 wethIn, uint256 premium) private {
        uint256 usdcOut = _quoteUsdc(wethIn);
        require(WETH.transfer(address(UNI), wethIn), "send WETH");
        UNI.swap(usdcOut, 0, address(SUSHI), "");
        _sellUsdc(usdcOut, wethIn + premium);
    }

    /// The USDC is already in SushiSwap. Take the output only if it covers the cost.
    function _sellUsdc(uint256 usdcIn, uint256 wethCost) private {
        (uint112 usdcReserve, uint112 wethReserve,) = SUSHI.getReserves();
        uint256 wethOut = V2Math.amountOut(usdcIn, usdcReserve, wethReserve);
        require(wethOut > wethCost, "no WETH profit");
        SUSHI.swap(0, wethOut, address(this), "");
    }
}
