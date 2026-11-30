// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

import {ProfitBid, UNI, SUSHI, WETH, amountOut} from "../src/ProfitBid.sol";

interface Vm {
    function createSelectFork(string calldata url, uint256 blockNumber) external returns (uint256);
    function envOr(string calldata name, string calldata fallbackValue) external view returns (string memory);
    function coinbase(address recipient) external;
    function deal(address account, uint256 balance) external;
    function prank(address sender) external;
    function expectRevert(bytes calldata reason) external;
    function snapshotState() external returns (uint256);
    function revertToState(uint256 id) external returns (bool);
}

contract OpenGap {
    constructor() payable {
        (uint112 usdcReserve, uint112 wethReserve,) = SUSHI.getReserves();
        WETH.deposit{value: msg.value}();
        require(WETH.transfer(address(SUSHI), msg.value));
        SUSHI.swap(amountOut(msg.value, wethReserve, usdcReserve), 0, address(this), "");
    }
}

contract ProfitBidTest {
    Vm private constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));
    uint256 private constant FORK_BLOCK = 26_499_325;
    uint256 private constant INPUT = 4.4 ether;
    address private constant ALICE = address(0xA11CE);
    address private constant BOB = address(0xB0B);
    address private constant RECIPIENT = address(0xFEE27);
    ProfitBid private arb;

    event log_named_uint(string label, uint256 value);

    function setUp() public {
        vm.createSelectFork(vm.envOr("FORK_RPC_URL", string("https://eth.drpc.org")), FORK_BLOCK);
        vm.coinbase(RECIPIENT);
        vm.deal(RECIPIENT, 1);
        arb = new ProfitBid();
        vm.deal(address(arb), 7);
        vm.deal(address(this), 16 ether);
        WETH.deposit{value: 11 ether}();
        require(WETH.transfer(ALICE, 5 ether) && WETH.transfer(BOB, 5 ether));
        require(WETH.transfer(address(arb), 1 ether));
        vm.prank(ALICE);
        require(WETH.approve(address(arb), INPUT));
        vm.prank(BOB);
        require(WETH.approve(address(arb), INPUT));
    }

    function test_LossPaysNothing() public {
        _loses(ALICE, 7500);
    }

    function test_ExactBreakEvenRevertsAndOneWeiProfitSucceeds() public {
        new OpenGap{value: 5 ether}();
        vm.prank(BOB);
        require(WETH.transfer(ALICE, 5 ether));
        vm.prank(ALICE);
        require(WETH.approve(address(arb), 10 ether));

        uint256 breakEven = 9_138_540_382_957_862_545;
        vm.expectRevert(abi.encodeWithSelector(ProfitBid.NotProfitable.selector, breakEven, breakEven));
        vm.prank(ALICE);
        arb.roundTrip(breakEven, 7500, 0);

        vm.prank(ALICE);
        (uint256 kept, uint256 paid) = arb.roundTrip(breakEven - 1, 7500, 0);
        require(kept == 1 && paid == 0, "expected one wei of profit");
        require(WETH.balanceOf(ALICE) == 10 ether + 1, "incorrect WETH balance");
    }

    function test_OneWeiAboveNetRollsEverythingBack() public {
        new OpenGap{value: 5 ether}();
        uint256 gross = _quote() - INPUT;
        uint256 net = gross - gross * 7500 / 10_000;
        bytes32 beforeCall = _state(ALICE, RECIPIENT);
        vm.expectRevert(abi.encodeWithSelector(ProfitBid.BelowFloor.selector, net, net + 1));
        vm.prank(ALICE);
        arb.roundTrip(INPUT, 7500, net + 1);
        require(_state(ALICE, RECIPIENT) == beforeCall, "floor changed balances or reserves");
        _wins(ALICE, 7500);
    }

    function test_EitherOrderPaysOnlyTheFirstBid() public {
        new OpenGap{value: 5 ether}();
        uint256 parent = vm.snapshotState();
        _wins(ALICE, 2500);
        _loses(BOB, 7500);
        require(vm.revertToState(parent), "failed to restore the common gap");
        _wins(BOB, 7500);
        _loses(ALICE, 2500);
    }

    function test_ZeroAndFullShare() public {
        new OpenGap{value: 5 ether}();
        uint256 parent = vm.snapshotState();
        _wins(ALICE, 0);
        require(vm.revertToState(parent));
        _wins(ALICE, 10_000);
    }

    function test_InvalidShareReverts() public {
        vm.expectRevert(abi.encodeWithSelector(ProfitBid.InvalidShare.selector));
        vm.prank(ALICE);
        arb.roundTrip(INPUT, 10_001, 0);
    }

    function test_RecipientRejectsEthAndUndoesTheTrade() public {
        new OpenGap{value: 5 ether}();
        vm.coinbase(address(this));
        bytes32 beforeCall = _state(ALICE, address(this));
        vm.expectRevert(abi.encodeWithSelector(ProfitBid.PaymentFailed.selector));
        vm.prank(ALICE);
        arb.roundTrip(INPUT, 2500, 0);
        require(_state(ALICE, address(this)) == beforeCall, "failed payment changed balances or reserves");
    }

    function _wins(address searcher, uint256 shareBps) private {
        uint256 gross = _quote() - INPUT;
        uint256 expected = gross * shareBps / 10_000;
        uint256 wethBefore = WETH.balanceOf(searcher);
        uint256 ethBefore = RECIPIENT.balance;
        uint256 backingBefore = address(WETH).balance;
        vm.prank(searcher);
        (uint256 net, uint256 paid) = arb.roundTrip(INPUT, shareBps, gross - expected);
        require(paid == expected && net == gross - expected, "incorrect split");
        require(RECIPIENT.balance - ethBefore == paid, "ETH did not reach the fee recipient");
        require(backingBefore - address(WETH).balance == paid, "wrong amount unwrapped");
        require(WETH.balanceOf(searcher) - wethBefore == net, "incorrect WETH returned");
        require(WETH.balanceOf(address(arb)) == 1 ether && address(arb).balance == 7, "used pre-existing funds");
        emit log_named_uint("gross WETH wei", gross);
        emit log_named_uint("paid ETH wei", paid);
        emit log_named_uint("kept WETH wei", net);
    }

    function _loses(address searcher, uint256 shareBps) private {
        uint256 back = _quote();
        require(back < INPUT, "expected a losing trade");
        bytes32 beforeCall = _state(searcher, RECIPIENT);
        vm.expectRevert(abi.encodeWithSelector(ProfitBid.NotProfitable.selector, INPUT, back));
        vm.prank(searcher);
        arb.roundTrip(INPUT, shareBps, 0);
        require(_state(searcher, RECIPIENT) == beforeCall, "losing trade changed balances or reserves");
        emit log_named_uint("losing quote WETH wei", back);
    }

    function _quote() private view returns (uint256) {
        (uint112 uniUsdc, uint112 uniWeth,) = UNI.getReserves();
        (uint112 sushiUsdc, uint112 sushiWeth,) = SUSHI.getReserves();
        return amountOut(amountOut(INPUT, uniWeth, uniUsdc), sushiUsdc, sushiWeth);
    }

    function _state(address searcher, address recipient) private view returns (bytes32) {
        (uint112 uniUsdc, uint112 uniWeth,) = UNI.getReserves();
        (uint112 sushiUsdc, uint112 sushiWeth,) = SUSHI.getReserves();
        return keccak256(
            abi.encode(
                uniUsdc,
                uniWeth,
                sushiUsdc,
                sushiWeth,
                WETH.balanceOf(searcher),
                WETH.balanceOf(address(arb)),
                address(arb).balance,
                address(WETH).balance,
                recipient.balance
            )
        );
    }
}
