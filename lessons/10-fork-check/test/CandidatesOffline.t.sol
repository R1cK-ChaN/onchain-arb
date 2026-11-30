// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

import {CandidateCheck, IFactory} from "./LongTail.t.sol";
import {IERC20, IPair, RoundTripProbe} from "../src/RoundTripProbe.sol";

interface FixtureVm {
    function roll(uint256 height) external;
    function mockCall(address callee, bytes calldata data, bytes calldata result) external;
    function mockCallRevert(address callee, bytes calldata data, bytes calldata reason) external;
    function expectCall(address callee, bytes calldata data, uint64 count) external;
    function expectRevert(bytes calldata reason) external;
}

contract CandidatesOfflineTest is CandidateCheck {
    FixtureVm private constant mock = FixtureVm(address(vm));
    address private constant FLOKI = 0xb1F4b66104353eC63D8d59D3da42C0b4Fb06E7f3;
    IPair private constant FIRST = IPair(address(0x100));
    IPair private constant SECOND = IPair(address(0x200));
    uint256 private constant INPUT = 1000;
    string private constant REFLECTION_ERROR = "Amount must be less than total reflections";

    function setUp() public {
        probe = new RoundTripProbe();
        bytes memory lookup = abi.encodeCall(IFactory.getPair, (FLOKI, WETH));
        mock.mockCall(SUSHISWAP_FACTORY, lookup, abi.encode(FIRST));
        mock.mockCall(UNISWAP_FACTORY, lookup, abi.encode(SECOND));
        mock.mockCall(address(FIRST), abi.encodeCall(IPair.token0, ()), abi.encode(FLOKI));
        mock.mockCall(address(SECOND), abi.encodeCall(IPair.token0, ()), abi.encode(FLOKI));
        mock.mockCall(address(FIRST), abi.encodeCall(IPair.getReserves, ()), abi.encode(4_000_000, 1_000_000, 0));
        mock.mockCall(address(SECOND), abi.encodeCall(IPair.getReserves, ()), abi.encode(1_000_000, 1_000_000, 0));
        mock.mockCall(WETH, abi.encodePacked(IERC20.transferFrom.selector), abi.encode(true));
        mock.mockCall(FLOKI, abi.encodeCall(IERC20.balanceOf, (address(FIRST))), abi.encode(0));
    }

    function test_FlokiBalanceRevert() public {
        bytes memory reason = abi.encodeWithSignature("Error(string)", REFLECTION_ERROR);
        mock.mockCallRevert(FLOKI, abi.encodeCall(IERC20.balanceOf, (address(FIRST))), reason);
        mock.mockCallRevert(FLOKI, abi.encodeCall(IERC20.balanceOf, (address(SECOND))), reason);
        Result memory r = _roundTrip(FLOKI, INPUT, 1);
        require(r.outcome == Outcome.BuyReverts && r.viaProbe && !r.smallBuyWorks, "buy classification");
        string memory expected = string.concat(
            vm.toString(FLOKI), " | unavailable | via probe | buy reverts | 0.000000000000000001 | ", REFLECTION_ERROR
        );
        string memory actual = _line(FLOKI, INPUT, 1, r);
        require(keccak256(bytes(actual)) == keccak256(bytes(expected)), actual);
    }

    function test_ZeroBalanceAndDirectSellRevert() public {
        mock.mockCall(address(probe), _buy(INPUT, false), abi.encode(100, 80));
        mock.mockCallRevert(address(probe), _sell(), abi.encodeWithSignature("Error(string)", "sell failed"));
        mock.expectCall(address(probe), _buy(INPUT, true), 0);
        mock.expectCall(address(probe), _buy(INPUT / 1000, true), 0);
        Result memory r = _roundTrip(FLOKI, INPUT, 1);
        require(r.outcome == Outcome.SellReverts && !r.viaProbe, "direct sell classification");
        string memory expected = string.concat(
            vm.toString(FLOKI), " | 0.00% | direct | sell reverts | 0.000000000000000001 | sell failed | 80.00%"
        );
        string memory actual = _line(FLOKI, INPUT, 1, r);
        require(keccak256(bytes(actual)) == keccak256(bytes(expected)), actual);
    }

    function test_FullSizeRetrySucceeds() public {
        _rejectBuy(INPUT, false);
        mock.mockCall(address(probe), _buy(INPUT, true), abi.encode(100, 100));
        mock.mockCall(address(probe), _sell(), abi.encode(100, INPUT + 2956));
        mock.expectCall(address(probe), _buy(INPUT / 1000, true), 0);
        Result memory r = _roundTrip(FLOKI, INPUT, 2956);
        require(r.outcome == Outcome.AsPredicted && r.matchesCensus && r.viaProbe, "retry classification");
        require(bytes(r.reason).length == 0, "stale direct-buy error");
        require(r.back == INPUT + 2956, "WETH returned on retry");
    }

    function test_SmallBuySucceedsWithoutASell() public {
        _rejectBuy(INPUT, false);
        _rejectBuy(INPUT, true);
        mock.mockCall(address(probe), _buy(INPUT / 1000, true), abi.encode(1, 1));
        mock.expectCall(address(probe), _sell(), 0);
        Result memory r = _roundTrip(FLOKI, INPUT, 2956);
        require(r.outcome == Outcome.BuyReverts && r.viaProbe && r.smallBuyWorks, "small buy classification");
        require(keccak256(bytes(r.reason)) == keccak256("via probe failed"), "last full-size reason");
    }

    function test_TotalsSeparateBreakEvenFromLossAndExcludeReverts() public {
        mock.mockCall(address(probe), abi.encodePacked(RoundTripProbe.buy.selector), abi.encode(100, 100));
        mock.mockCall(address(probe), _sell(), abi.encode(100, 1500));
        _rejectBuy(4000, false);
        _rejectBuy(4000, true);
        // Use the same two pools at different inputs. The five reserve quotes are in wei.
        string memory token = vm.toString(FLOKI);
        string memory rows = string.concat(token, '","', token, '","', token, '","', token, '","', token);
        Totals memory totals = _checkCandidates(
            string.concat(
                '{"tokens":["', rows, '"],"inputs":[1000,1500,2000,3000,4000],"predicted":[2956,4419,5873,8752,11593]}'
            ),
            false
        );
        require(totals.count[uint256(Outcome.OtherGain)] == 1 && totals.gained == 500, "gain total");
        require(totals.count[uint256(Outcome.BreakEven)] == 1, "break-even total");
        require(totals.count[uint256(Outcome.Loss)] == 2 && totals.lost == 2000, "loss total");
        require(totals.predictedSum[uint256(Outcome.Loss)] == 5873 + 8752, "predicted loss-group total");
        require(totals.count[uint256(Outcome.BuyReverts)] == 1 && totals.smallBuys == 1, "small buy total");
    }

    function test_PublishedRunRejectsChangedInputEvenWhenItsQuoteMatches() public {
        // The two KICK pool reserves and inputs at block 26503367 reproduce the 94-wei change.
        address kick = 0x824a50dF33AC1B41Afc52f4194E2e8356C17C3aC;
        uint256 originalInput = 6_252_218_367_748_485;
        uint256 revisedInput = 6_252_218_367_748_237;
        bytes memory lookup = abi.encodeCall(IFactory.getPair, (kick, WETH));
        mock.mockCall(SUSHISWAP_FACTORY, lookup, abi.encode(FIRST));
        mock.mockCall(UNISWAP_FACTORY, lookup, abi.encode(SECOND));
        mock.mockCall(address(FIRST), abi.encodeCall(IPair.token0, ()), abi.encode(kick));
        mock.mockCall(address(SECOND), abi.encodeCall(IPair.token0, ()), abi.encode(kick));
        mock.mockCall(kick, abi.encodeCall(IERC20.balanceOf, (address(FIRST))), abi.encode(204108970898908));
        mock.mockCall(
            address(FIRST), abi.encodeCall(IPair.getReserves, ()), abi.encode(204108970898908, 16422663621950128, 0)
        );
        mock.mockCall(
            address(SECOND), abi.encodeCall(IPair.getReserves, ()), abi.encode(689316451552370, 124143776123102172, 0)
        );
        require(_formulaProfit(FIRST, SECOND, originalInput) == 3_073_701_894_510_784, "original quote");
        require(_formulaProfit(FIRST, SECOND, revisedInput) == 3_073_701_894_510_878, "revised quote");
        mock.mockCall(address(probe), _buy(revisedInput, false), abi.encode(100, 100));
        mock.mockCall(address(probe), _sell(), abi.encode(100, revisedInput));
        string memory json = string.concat(
            '{"tokens":["', vm.toString(kick), '"],"inputs":["6252218367748237"],"predicted":["3073701894510878"]}'
        );
        Totals memory totals = _checkCandidates(json, false);
        require(totals.count[uint256(Outcome.BreakEven)] == 1, "custom census was not processed");
        mock.roll(PUBLISHED_BLOCK);
        mock.expectRevert(bytes("published candidate arrays changed"));
        this.checkCandidates(json, true);
    }

    function test_PublishedRunRejectsWrongBlock() public {
        mock.roll(PUBLISHED_BLOCK - 1);
        mock.expectRevert(bytes("wrong block for published census"));
        this.checkCandidates('{"tokens":[],"inputs":[],"predicted":[]}', true);
    }

    function test_RejectsUnequalCandidateArrayLengths() public {
        mock.expectRevert(bytes("malformed candidates file"));
        this.checkCandidates('{"tokens":[],"inputs":["1"],"predicted":[]}', false);
    }

    function checkCandidates(string memory json, bool checkPublished) external {
        _checkCandidates(json, checkPublished);
    }

    function test_EmptyCandidateArraysHaveZeroTotals() public {
        Totals memory totals = _checkCandidates('{"tokens":[],"inputs":[],"predicted":[]}', false);
        for (uint256 i = 0; i < totals.count.length; i++) {
            require(totals.count[i] == 0 && totals.predictedSum[i] == 0, "empty outcome");
        }
        require(totals.gained == 0 && totals.lost == 0 && totals.smallBuys == 0, "empty totals");
    }

    function _buy(uint256 input, bool viaProbe) private pure returns (bytes memory) {
        return abi.encodeCall(RoundTripProbe.buy, (FIRST, SECOND, WETH, input, viaProbe));
    }

    function _sell() private view returns (bytes memory) {
        return abi.encodeCall(RoundTripProbe.sell, (SECOND, WETH, address(this)));
    }

    function _rejectBuy(uint256 input, bool viaProbe) private {
        string memory reason = viaProbe ? "via probe failed" : "direct failed";
        mock.mockCallRevert(address(probe), _buy(input, viaProbe), abi.encodeWithSignature("Error(string)", reason));
    }
}
