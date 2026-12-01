// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

import {CycleRunner, IPair, IERC20, V2Math} from "../src/CycleRunner.sol";

import {WalkToken, WalkPair} from "./WalkFixture.sol";

interface IWETH is IERC20 {
    function deposit() external payable;
}

interface IFactory {
    function getPair(address tokenA, address tokenB) external view returns (address);
}

/// The Foundry cheatcodes this lesson uses. They exist only on the local fork.
interface Vm {
    function createSelectFork(string calldata url, uint256 blockNumber) external returns (uint256);
    function loadAllocs(string calldata path) external;
    function envOr(string calldata name, string calldata defaultValue) external view returns (string memory);
    function etch(address account, bytes calldata code) external;
    function expectRevert(bytes calldata reason) external;
    function deal(address account, uint256 newBalance) external;
    function prank(address sender) external;
    function snapshotState() external returns (uint256);
    function revertToState(uint256 snapshotId) external returns (bool);
    function projectRoot() external view returns (string memory);
    function readFile(string calldata path) external view returns (string memory);
    function parseJsonUint(string calldata json, string calldata key) external pure returns (uint256);
    function parseJsonUintArray(string calldata json, string calldata key) external pure returns (uint256[] memory);
    function parseJsonAddressArray(string calldata json, string calldata key) external pure returns (address[] memory);
    function toString(address value) external pure returns (string memory);
    function toString(uint256 value) external pure returns (string memory);
}

/// Executes, on a local copy of Ethereum mainnet, the three-pool cycles that
/// cycles.py screened by the swap formula. Public RPC supplies the pinned
/// state. All swaps and WETH funding take place in the local test process.
contract CyclesTest {
    Vm private constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));

    // PF-1, PF-2, PF-25
    address private constant USDC = 0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48;
    address private constant WETH = 0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2;
    address private constant DAI = 0x6B175474E89094C44Da98b954EedeAC495271d0F;
    address private constant UNISWAP_FACTORY = 0x5C69bEe701ef814a2B6a3EDD4B1652CB9cc5aA6f;

    address private constant WHALE = address(0xCAFE);
    uint256 private constant WHALE_SELLS = 50 ether;

    /// 0..2: the hop that reverted. Then the ways a completed cycle can end.
    uint256 private constant AS_PREDICTED = 3;
    uint256 private constant OTHER_GAIN = 4;
    uint256 private constant LOSS = 5;
    uint256 private constant BREAK_EVEN = 6;

    struct Result {
        uint256 outcome;
        bool matchesSearch; // the formula on the fork gives the search's number
        uint256[3] sent; // what each pool was asked to pay
        uint256[3] arrived; // what reached the next pool, or the trader
        uint256 back; // WETH that came back
        string reason; // revert reason, if a hop reverted
    }

    CycleRunner private runner;

    event log(string);
    event log_named_uint(string key, uint256 val);
    event log_named_decimal_uint(string key, uint256 val, uint256 decimals);

    function _setUpFork() private returns (string memory json) {
        string memory path = vm.envOr("CANDIDATES", string.concat(vm.projectRoot(), "/data/candidates.json"));
        json = vm.readFile(path);
        uint256 height = vm.parseJsonUint(json, ".block");
        string memory allocs = vm.envOr("WALK_ALLOCS", string(""));
        if (bytes(allocs).length == 0) {
            string memory url = vm.envOr("RPC_URL", string("https://ethereum-rpc.publicnode.com"));
            vm.createSelectFork(url, height);
        } else {
            vm.loadAllocs(allocs);
        }
        require(block.number == height, "wrong walk block");

        runner = new CycleRunner();
        vm.deal(address(this), 10_000 ether);
        IWETH(WETH).deposit{value: 10_000 ether}(); // PF-8
        IERC20(WETH).approve(address(runner), type(uint256).max);
        emit log_named_uint("fork block", block.number);
    }

    // ---- The instrument, checked on tokens known to behave -----------------

    /// WETH -> USDC -> DAI -> WETH through three Uniswap V2 pools. A made-up
    /// sale of WETH into the WETH/DAI pool makes WETH cheap there, so the
    /// cycle gains. The runner must return the chained formula exactly, by
    /// both of its routes.
    function test_PlainTokens_ThreePoolCycleReturnsExactlyTheFormula() public {
        _setUpFork();
        IPair[] memory pairs = new IPair[](3);
        pairs[0] = IPair(IFactory(UNISWAP_FACTORY).getPair(WETH, USDC));
        pairs[1] = IPair(IFactory(UNISWAP_FACTORY).getPair(USDC, DAI));
        pairs[2] = IPair(IFactory(UNISWAP_FACTORY).getPair(DAI, WETH));

        vm.deal(WHALE, WHALE_SELLS);
        vm.prank(WHALE);
        IWETH(WETH).deposit{value: WHALE_SELLS}();
        vm.prank(WHALE);
        require(IERC20(WETH).transfer(address(pairs[2]), WHALE_SELLS), "WETH transfer failed");
        uint256 daiOut = _quote(pairs[2], WETH, WHALE_SELLS);
        if (pairs[2].token0() == DAI) pairs[2].swap(daiOut, 0, WHALE, "");
        else pairs[2].swap(0, daiOut, WHALE, "");

        // The middle pool is small, so try sizes until one gains.
        address[3] memory tokens = [WETH, USDC, DAI];
        uint256 amountIn = 1 ether;
        uint256 predicted = _formulaBack(pairs, tokens, amountIn);
        while (predicted <= amountIn && amountIn > 1e12) {
            amountIn /= 10;
            predicted = _formulaBack(pairs, tokens, amountIn);
        }
        require(predicted > amountIn, "the large trade did not open a profitable cycle");

        uint256 snapshot = vm.snapshotState();
        uint256 profit = runner.run(pairs, WETH, amountIn);
        require(profit == predicted - amountIn, "run() disagrees with the formula");
        vm.revertToState(snapshot);

        Result memory result = _walk(pairs, tokens, amountIn, predicted - amountIn);
        require(result.outcome == AS_PREDICTED, "the hop-by-hop walk disagrees with the formula");
        require(
            result.arrived[0] == result.sent[0] && result.arrived[1] == result.sent[1], "a plain token went missing"
        );

        emit log_named_decimal_uint("control input (WETH)", amountIn, 18);
        emit log_named_decimal_uint("control predicted and actual profit (WETH)", profit, 18);
    }

    // ---- The candidates ----------------------------------------------------

    function test_Candidates_ThreePoolCyclesFromTheSearch() public {
        walkCandidates(_setUpFork());
    }

    function walkCandidates(string memory json) public {
        address[] memory first = vm.parseJsonAddressArray(json, ".first");
        address[] memory second = vm.parseJsonAddressArray(json, ".second");
        address[] memory third = vm.parseJsonAddressArray(json, ".third");
        address[] memory tokenA = vm.parseJsonAddressArray(json, ".tokenA");
        address[] memory tokenB = vm.parseJsonAddressArray(json, ".tokenB");
        uint256[] memory inputs = vm.parseJsonUintArray(json, ".inputs");
        uint256[] memory predicted = vm.parseJsonUintArray(json, ".predicted");

        {
            uint256 n = first.length;
            require(
                second.length == n && third.length == n && tokenA.length == n && tokenB.length == n
                    && inputs.length == n && predicted.length == n,
                "candidate array lengths differ"
            );
        }
        uint256[7] memory count;
        uint256[7] memory predictedSum;
        uint256 gained;
        uint256 lost;
        uint256 mismatched;

        emit log("WETH > token A > token B > WETH | outcome | predicted gain | then:");
        emit log("  completed: actual result | share of each pool's payment that arrived (hop 1, 2)");
        emit log("  reverted: the reason");
        for (uint256 i = 0; i < first.length; i++) {
            IPair[] memory pairs = new IPair[](3);
            pairs[0] = IPair(first[i]);
            pairs[1] = IPair(second[i]);
            pairs[2] = IPair(third[i]);
            Result memory r = _walk(pairs, [WETH, tokenA[i], tokenB[i]], inputs[i], predicted[i]);
            count[r.outcome]++;
            predictedSum[r.outcome] += predicted[i];
            if (!r.matchesSearch) mismatched++;
            if (r.outcome >= AS_PREDICTED) {
                if (r.back > inputs[i]) gained += r.back - inputs[i];
                else lost += inputs[i] - r.back;
            }
            emit log(_line(tokenA[i], tokenB[i], inputs[i], predicted[i], r));
        }

        emit log("");
        emit log_named_uint("candidates", first.length);
        string[7] memory names = [
            "first hop reverts",
            "second hop reverts",
            "third hop reverts",
            "as predicted",
            "a gain, but not the predicted one",
            "a loss",
            "break-even"
        ];
        for (uint256 kind = 0; kind < names.length; kind++) {
            emit log(string.concat(
                    names[kind], ": ", vm.toString(count[kind]), ", predicted ", _weth(predictedSum[kind]), " WETH"
                ));
        }
        emit log_named_decimal_uint("WETH actually gained, all candidates", gained, 18);
        emit log_named_decimal_uint("WETH actually lost, all candidates", lost, 18);
        require(mismatched == 0, "the fork is not in the state the search read");
    }

    // ---- Offline checks ----------------------------------------------------

    function _fixture() private returns (IPair[] memory pairs, address[3] memory tokens) {
        runner = new CycleRunner();
        vm.etch(WETH, address(new WalkToken(0)).code);
        WalkToken weth = WalkToken(WETH);
        WalkToken a = new WalkToken(8); // 18 sent by the first pool, 10 reach the second
        WalkToken b = new WalkToken(0);
        pairs = new IPair[](3);
        pairs[0] = IPair(address(new WalkPair(weth, a, 200)));
        pairs[1] = IPair(address(new WalkPair(a, b, 100)));
        pairs[2] = IPair(address(new WalkPair(b, weth, 130)));
        weth.mint(address(this), 10);
        tokens = [WETH, address(a), address(b)];
    }

    function test_Offline_ReducedReceiptBreaksEven() public {
        (IPair[] memory pairs, address[3] memory tokens) = _fixture();
        Result memory r = _walk(pairs, tokens, 10, 6);
        require(r.matchesSearch, "the reserve quote returns 16");
        require(r.sent[0] == 18 && r.arrived[0] == 10, "first receipt");
        require(r.sent[1] == 9 && r.arrived[1] == 9, "second pool must price the 10 received");
        require(r.back == 10 && r.outcome == BREAK_EVEN, "equal input and receipt must break even");
        require(WalkToken(tokens[1]).balanceOf(address(pairs[1])) == 100, "walk did not restore the fixture");

        WalkToken(WETH).approve(address(runner), 10);
        vm.expectRevert(abi.encodeWithSelector(WalkPair.WrongOutput.selector, 15, 9));
        runner.run(pairs, WETH, 10);
    }

    function test_Offline_ReportsTheSecondHopRevert() public {
        (IPair[] memory pairs, address[3] memory tokens) = _fixture();
        WalkPair(address(pairs[1])).rejectNextSwap();
        Result memory r = _walk(pairs, tokens, 10, 6);
        require(r.matchesSearch && r.outcome == 1 && r.back == 0, "wrong failing hop");
        require(keccak256(bytes(r.reason)) == keccak256("fixture rejected swap"), "wrong reason");
        require(r.arrived[0] == 10 && r.sent[2] == 0, "walk must stop at the second pool");
    }

    function test_Offline_ReportsZeroCandidates() public {
        this.walkCandidates('{"first":[],"second":[],"third":[],"tokenA":[],"tokenB":[],"inputs":[],"predicted":[]}');
    }

    function test_Offline_RejectsMismatchedCandidateArrays() public {
        vm.expectRevert(bytes("candidate array lengths differ"));
        this.walkCandidates('{"first":[],"second":[],"third":[],"tokenA":[],"tokenB":[],"inputs":["1"],"predicted":[]}');
    }

    // ---- Helpers -----------------------------------------------------------

    /// Walks one cycle pool by pool with the runner's `hop`, and undoes it.
    function _walk(IPair[] memory pairs, address[3] memory tokens, uint256 amountIn, uint256 predicted)
        private
        returns (Result memory r)
    {
        uint256 formulaBack = _formulaBack(pairs, tokens, amountIn);
        r.matchesSearch = formulaBack == amountIn + predicted;

        uint256 snapshot = vm.snapshotState();
        require(IERC20(WETH).transfer(address(pairs[0]), amountIn), "WETH transfer failed");
        r.outcome = LOSS;
        for (uint256 i = 0; i < 3; i++) {
            address to = i < 2 ? address(pairs[i + 1]) : address(this);
            try runner.hop(pairs[i], tokens[i], to) returns (uint256, uint256 sent, uint256 arrived) {
                r.sent[i] = sent;
                r.arrived[i] = arrived;
            } catch Error(string memory reason) {
                r.outcome = i;
                r.reason = reason;
                break;
            } catch {
                r.outcome = i;
                r.reason = "no reason given";
                break;
            }
        }
        if (r.outcome == LOSS) {
            r.back = r.arrived[2];
            if (r.back == amountIn) r.outcome = BREAK_EVEN;
            else if (r.back == amountIn + predicted) r.outcome = AS_PREDICTED;
            else if (r.back > amountIn) r.outcome = OTHER_GAIN;
        }
        vm.revertToState(snapshot);
    }

    /// What `amount` of `tokenIn` buys in `pair` by the formula, on current reserves.
    function _quote(IPair pair, address tokenIn, uint256 amount) private view returns (uint256) {
        (uint112 reserve0, uint112 reserve1,) = pair.getReserves();
        return pair.token0() == tokenIn
            ? V2Math.amountOut(amount, reserve0, reserve1)
            : V2Math.amountOut(amount, reserve1, reserve0);
    }

    function _formulaBack(IPair[] memory pairs, address[3] memory tokens, uint256 amount)
        private
        view
        returns (uint256)
    {
        for (uint256 i = 0; i < 3; i++) {
            amount = _quote(pairs[i], tokens[i], amount);
        }
        return amount;
    }

    function _line(address tokenA, address tokenB, uint256 amountIn, uint256 predicted, Result memory r)
        private
        pure
        returns (string memory)
    {
        string memory head = string.concat(vm.toString(tokenA), " > ", vm.toString(tokenB), " | ");
        string memory want = string.concat(" | ", _weth(predicted), " | ");
        if (r.outcome < AS_PREDICTED) {
            string[3] memory which = ["first hop reverts", "second hop reverts", "third hop reverts"];
            return string.concat(head, which[r.outcome], want, r.reason);
        }
        string memory got = r.back >= amountIn
            ? string.concat("+", _weth(r.back - amountIn))
            : string.concat("-", _weth(amountIn - r.back));
        string[4] memory completed = ["as predicted", "other gain", "loss", "break-even"];
        string memory kind = completed[r.outcome - AS_PREDICTED];
        return string.concat(
            head, kind, want, got, " | ", _share(r.arrived[0], r.sent[0]), ", ", _share(r.arrived[1], r.sent[1])
        );
    }

    /// `part` as a percentage of `whole`, with two decimals.
    function _share(uint256 part, uint256 whole) private pure returns (string memory) {
        if (whole == 0) return "n/a";
        if (part > 10 * whole) return "over 1000%";
        return string.concat(_decimal(part * 10_000 / whole, 2), "%");
    }

    /// Wei as WETH with six decimals.
    function _weth(uint256 amount) private pure returns (string memory) {
        return _decimal(amount / 1e12, 6);
    }

    function _decimal(uint256 scaled, uint256 places) private pure returns (string memory) {
        uint256 unit = 10 ** places;
        bytes memory fraction = bytes(vm.toString(unit + scaled % unit)); // "1" followed by the digits
        bytes memory digits = new bytes(places);
        for (uint256 i = 0; i < places; i++) {
            digits[i] = fraction[i + 1];
        }
        return string.concat(vm.toString(scaled / unit), ".", string(digits));
    }
}
