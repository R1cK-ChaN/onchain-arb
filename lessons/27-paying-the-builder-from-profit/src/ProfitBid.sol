// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

interface IWeth {
    function balanceOf(address holder) external view returns (uint256);
    function transfer(address to, uint256 amount) external returns (bool);
    function transferFrom(address from, address to, uint256 amount) external returns (bool);
    function approve(address spender, uint256 amount) external returns (bool);
    function deposit() external payable;
    function withdraw(uint256 amount) external;
}

interface IPair {
    function getReserves() external view returns (uint112, uint112, uint32);
    function swap(uint256 amount0Out, uint256 amount1Out, address to, bytes calldata data) external;
}

IWeth constant WETH = IWeth(0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2);
// PF-103 identifies the two USDC/WETH pairs.
IPair constant UNI = IPair(0xB4e16d0168e52d35CaCD2c6185b44281Ec28C9Dc);
IPair constant SUSHI = IPair(0x397FF1542f962076d0BFE58eA045FfA2d347ACa0);

function amountOut(uint256 amountIn, uint256 reserveIn, uint256 reserveOut) pure returns (uint256) {
    uint256 inputWithFee = amountIn * 997;
    return inputWithFee * reserveOut / (reserveIn * 1000 + inputWithFee);
}

contract ProfitBid {
    error InvalidShare();
    error NotProfitable(uint256 amountIn, uint256 amountBack);
    error BelowFloor(uint256 net, uint256 floor);
    error PaymentFailed();
    error TransferFailed();

    receive() external payable {}

    function roundTrip(uint256 amountIn, uint256 shareBps, uint256 floor) external returns (uint256 net, uint256 paid) {
        if (shareBps > 10_000) revert InvalidShare();
        uint256 back = _swapBoth(amountIn);
        if (back <= amountIn) revert NotProfitable(amountIn, back);
        uint256 gross = back - amountIn;
        paid = gross * shareBps / 10_000;
        net = gross - paid;
        if (net < floor) revert BelowFloor(net, floor);

        if (!WETH.transfer(msg.sender, amountIn + net)) revert TransferFailed();
        if (paid != 0) {
            WETH.withdraw(paid);
            (bool sent,) = block.coinbase.call{value: paid}("");
            if (!sent) revert PaymentFailed();
        }
    }

    function _swapBoth(uint256 amountIn) private returns (uint256) {
        uint256 beforeSwap = WETH.balanceOf(address(this));
        if (!WETH.transferFrom(msg.sender, address(UNI), amountIn)) revert TransferFailed();
        (uint112 uniUsdc, uint112 uniWeth,) = UNI.getReserves();
        uint256 usdcOut = amountOut(amountIn, uniWeth, uniUsdc);
        UNI.swap(usdcOut, 0, address(SUSHI), "");
        (uint112 sushiUsdc, uint112 sushiWeth,) = SUSHI.getReserves();
        SUSHI.swap(0, amountOut(usdcOut, sushiUsdc, sushiWeth), address(this), "");
        return WETH.balanceOf(address(this)) - beforeSwap;
    }
}
