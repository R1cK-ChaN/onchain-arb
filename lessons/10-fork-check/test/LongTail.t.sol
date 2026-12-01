// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

import {RoundTripProbe, IPair, IERC20, V2Math} from "../src/RoundTripProbe.sol";

interface IWETH is IERC20 {
    function deposit() external payable;
}

interface IFactory {
    function getPair(address tokenA, address tokenB) external view returns (address);
}

/// The Foundry cheatcodes used in the local test process.
interface Vm {
    function createSelectFork(string calldata url, uint256 blockNumber) external returns (uint256);
    function loadAllocs(string calldata path) external;
    function envOr(string calldata name, string calldata defaultValue) external view returns (string memory);
    function envOr(string calldata name, bool defaultValue) external view returns (bool);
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

/// Shared by the pinned fork and the offline candidate fixtures.
abstract contract CandidateCheck {
    Vm internal constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));

    // PF-1, PF-2, PF-3
    address internal constant USDC = 0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48;
    address internal constant WETH = 0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2;
    address internal constant UNISWAP_FACTORY = 0x5C69bEe701ef814a2B6a3EDD4B1652CB9cc5aA6f;
    address internal constant SUSHISWAP_FACTORY = 0xC0AEe478e3658e2610c5F7A4A2E1777cE9e4f2Ac;

    uint256 internal constant PUBLISHED_BLOCK = 26_527_251;
    bytes32 internal constant PUBLISHED_CANDIDATES = 0x122978aac0adde64d7ddfa9542e6a0acf3daf0ab6424bff579c9c6fea2e4d648;

    address internal constant WHALE = address(0xCAFE);

    enum Outcome {
        AsPredicted,
        OtherGain,
        Loss,
        BreakEven,
        BuyReverts,
        SellReverts
    }

    struct Result {
        Outcome outcome;
        bool matchesCensus; // the formula on the fork gives the census's number
        bool viaProbe; // the direct route reverted and the longer one was tried
        bool smallBuyWorks; // a buy a thousand times smaller did go through
        bool balanceAvailable; // the first pool balance read succeeded
        uint256 held; // token balance of the first pool
        uint256 reserve; // token reserve the first pool reports
        uint256 sent; // tokens the first pool was asked to send
        uint256 arrived; // tokens that reached the second pool
        uint256 excess; // pre-swap balance above the second pool's token reserve
        uint256 back; // WETH that came back
        string reason; // revert reason, if a half reverted
    }

    RoundTripProbe internal probe;

    event log(string);
    event log_named_uint(string key, uint256 val);
    event log_named_decimal_uint(string key, uint256 val, uint256 decimals);

    // ---- The candidates ----------------------------------------------------

    struct Totals {
        uint256[6] count;
        uint256[6] predictedSum;
        uint256 gained;
        uint256 lost;
        uint256 smallBuys;
    }

    function _checkCandidates(string memory json, bool checkPublished) internal returns (Totals memory totals) {
        address[] memory tokens = vm.parseJsonAddressArray(json, ".tokens");
        uint256[] memory inputs = vm.parseJsonUintArray(json, ".inputs");
        uint256[] memory predicted = vm.parseJsonUintArray(json, ".predicted");
        require(tokens.length == inputs.length && tokens.length == predicted.length, "malformed candidates file");

        if (checkPublished) {
            require(block.number == PUBLISHED_BLOCK, "wrong block for published census");
            require(
                keccak256(abi.encode(tokens, inputs, predicted)) == PUBLISHED_CANDIDATES,
                "published candidate arrays changed"
            );
        }

        emit log("token | first pool holds, of its reserve | route | outcome | predicted gain | then:");
        emit log("  a completed round trip: actual result | arrived of sent | pre-swap excess of sent");
        emit log("  a revert: the reason | arrived of sent, if the buy went through");
        for (uint256 i = 0; i < tokens.length; i++) {
            Result memory r = _roundTrip(tokens[i], inputs[i], predicted[i]);
            uint256 kind = uint256(r.outcome);
            require(r.matchesCensus, "the fork is not in the state the census read");
            totals.count[kind]++;
            totals.predictedSum[kind] += predicted[i];
            if (r.smallBuyWorks) totals.smallBuys++;
            if (r.back > inputs[i]) totals.gained += r.back - inputs[i];
            else if (r.outcome == Outcome.Loss) totals.lost += inputs[i] - r.back;
            emit log(_line(tokens[i], inputs[i], predicted[i], r));
        }

        emit log("");
        emit log_named_uint("candidates", tokens.length);
        string[6] memory names = [
            "as predicted", "a gain, but not the predicted one", "a loss", "break even", "buy reverts", "sell reverts"
        ];
        for (uint256 kind = 0; kind < names.length; kind++) {
            emit log(string.concat(
                    names[kind],
                    ": ",
                    vm.toString(totals.count[kind]),
                    ", predicted ",
                    _weth(totals.predictedSum[kind]),
                    " WETH"
                ));
        }
        emit log_named_uint("buy reverts, but a buy 1000 times smaller goes through", totals.smallBuys);
        emit log_named_decimal_uint("WETH actually gained, all candidates", totals.gained, 18);
        emit log_named_decimal_uint("WETH actually lost, all candidates", totals.lost, 18);

        if (checkPublished) {
            uint256[6] memory expected = [uint256(0), 0, 6, 0, 21, 2]; // Outcome order
            for (uint256 kind = 0; kind < expected.length; kind++) {
                require(totals.count[kind] == expected[kind], names[kind]);
            }
            require(totals.smallBuys == 0, "published small-buy count");
            require(totals.gained == 0, "published WETH gain in wei");
            require(totals.lost == 682_714_027_822_631, "published WETH loss in wei");
            emit log("Published census totals matched.");
        }
    }

    // ---- Helpers -----------------------------------------------------------

    /// Runs one round trip with the probe and undoes it.
    function _roundTrip(address token, uint256 amountIn, uint256 predicted) internal returns (Result memory r) {
        (IPair first, IPair second) = _direction(token);
        r.matchesCensus = _formulaProfit(first, second, amountIn) == predicted;

        (, r.reserve) = _reserves(first);
        try IERC20(token).balanceOf(address(first)) returns (uint256 held) {
            r.balanceAvailable = true;
            r.held = held;
        } catch {}

        // Retry through the probe only if the direct buy reverted.
        uint256 snapshot = vm.snapshotState();
        _attempt(r, first, second, amountIn, predicted, false);
        vm.revertToState(snapshot);
        if (r.outcome == Outcome.BuyReverts) {
            snapshot = vm.snapshotState();
            r.viaProbe = true;
            r.reason = "";
            _attempt(r, first, second, amountIn, predicted, true);
            vm.revertToState(snapshot);
        }
        // After two full-size buy reverts, try only the buy via the probe at a smaller input.
        if (r.outcome == Outcome.BuyReverts) {
            snapshot = vm.snapshotState();
            try probe.buy(first, second, WETH, amountIn / 1000, true) {
                r.smallBuyWorks = true;
            } catch {}
            vm.revertToState(snapshot);
        }
    }

    function _attempt(Result memory r, IPair first, IPair second, uint256 amountIn, uint256 predicted, bool viaProbe)
        private
    {
        try probe.buy(first, second, WETH, amountIn, viaProbe) returns (uint256 sent, uint256 arrived) {
            r.sent = sent;
            r.arrived = arrived;
            try probe.sell(second, WETH, address(this)) returns (uint256 excess, uint256 back) {
                r.excess = excess;
                r.back = back;
                if (back == amountIn) r.outcome = Outcome.BreakEven;
                else if (back == amountIn + predicted) r.outcome = Outcome.AsPredicted;
                else if (back > amountIn) r.outcome = Outcome.OtherGain;
                else r.outcome = Outcome.Loss;
            } catch Error(string memory reason) {
                r.outcome = Outcome.SellReverts;
                r.reason = reason;
            } catch {
                r.outcome = Outcome.SellReverts;
                r.reason = "no reason given";
            }
        } catch Error(string memory reason) {
            r.outcome = Outcome.BuyReverts;
            r.reason = reason;
        } catch {
            r.outcome = Outcome.BuyReverts;
            r.reason = "no reason given";
        }
    }

    /// The pool where the token is cheaper comes first: WETH buys the token
    /// there and the token is sold in the other pool.
    function _direction(address token) internal view returns (IPair first, IPair second) {
        IPair sushi = IPair(IFactory(SUSHISWAP_FACTORY).getPair(token, WETH));
        IPair uni = IPair(IFactory(UNISWAP_FACTORY).getPair(token, WETH));
        (uint256 sushiWeth, uint256 sushiToken) = _reserves(sushi);
        (uint256 uniWeth, uint256 uniToken) = _reserves(uni);
        return sushiWeth * uniToken < uniWeth * sushiToken ? (sushi, uni) : (uni, sushi);
    }

    /// (WETH reserve, token reserve)
    function _reserves(IPair pair) internal view returns (uint256, uint256) {
        (uint112 reserve0, uint112 reserve1,) = pair.getReserves();
        return pair.token0() == WETH ? (uint256(reserve0), uint256(reserve1)) : (uint256(reserve1), uint256(reserve0));
    }

    function _formulaProfit(IPair first, IPair second, uint256 amountIn) internal view returns (uint256) {
        (uint256 weth1, uint256 token1) = _reserves(first);
        (uint256 weth2, uint256 token2) = _reserves(second);
        uint256 back = V2Math.amountOut(V2Math.amountOut(amountIn, weth1, token1), token2, weth2);
        return back > amountIn ? back - amountIn : 0;
    }

    function _line(address token, uint256 amountIn, uint256 predicted, Result memory r)
        internal
        pure
        returns (string memory)
    {
        string memory held = r.balanceAvailable ? _share(r.held, r.reserve) : "unavailable";
        string memory head =
            string.concat(vm.toString(token), " | ", held, r.viaProbe ? " | via probe | " : " | direct | ");
        string memory want = string.concat(" | ", _weth(predicted), " | ");
        if (r.outcome == Outcome.BuyReverts) {
            return string.concat(head, "buy reverts", want, r.reason, r.smallBuyWorks ? " | a small buy works" : "");
        }
        if (r.outcome == Outcome.SellReverts) {
            return string.concat(head, "sell reverts", want, r.reason, " | ", _share(r.arrived, r.sent));
        }
        string memory got = r.back >= amountIn
            ? string.concat("+", _weth(r.back - amountIn))
            : string.concat("-", _weth(amountIn - r.back));
        string memory kind = "break even";
        if (r.outcome == Outcome.AsPredicted) kind = "as predicted";
        else if (r.outcome == Outcome.OtherGain) kind = "other gain";
        else if (r.outcome == Outcome.Loss) kind = "loss";
        return string.concat(head, kind, want, got, " | ", _share(r.arrived, r.sent), " | ", _share(r.excess, r.sent));
    }

    /// `part` as a percentage of `whole`, with two decimals.
    function _share(uint256 part, uint256 whole) private pure returns (string memory) {
        if (whole == 0) return "n/a";
        if (part > 10 * whole) return "over 1000%";
        return string.concat(_decimal(part * 10_000 / whole, 2), "%");
    }

    /// Wei as WETH, retaining the last wei.
    function _weth(uint256 amount) private pure returns (string memory) {
        return _decimal(amount, 18);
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

/// The smooth two-pool curve selects floor((sqrt(a*b) - b) / c).
/// Each swap in the control still rounds its actual output down (PF-4).
function controlInput(uint256 weth1, uint256 token1, uint256 weth2, uint256 token2) pure returns (uint256) {
    uint256 a = 997 * 997 * weth2 * token1;
    uint256 b = 1000 * 1000 * weth1 * token2;
    uint256 c = 997 * (1000 * token2 + 997 * token1);
    if (a <= b) return 0;

    // Search for the last input x with (b + c*x)^2 <= a*b.
    // The root lies between b and a, which each fit in 244 bits for V2 reserves.
    (uint256 productHigh, uint256 productLow) = fullProduct(a, b);
    uint256 lo = 0;
    uint256 hi = (a - b) / c;
    while (lo < hi) {
        uint256 mid = (lo + hi + 1) / 2;
        uint256 candidate = b + c * mid;
        (uint256 high, uint256 low) = fullProduct(candidate, candidate);
        if (high < productHigh || (high == productHigh && low <= productLow)) lo = mid;
        else hi = mid - 1;
    }
    return lo;
}

/// Return both halves of x*y. Modulo 2^256-1, the two halves add together.
function fullProduct(uint256 x, uint256 y) pure returns (uint256 high, uint256 low) {
    unchecked {
        low = x * y;
        uint256 sum = mulmod(x, y, type(uint256).max);
        high = sum - low - (sum < low ? 1 : 0);
    }
}

/// Reads the census block through RPC. Both swaps run in the local test process.
contract LongTailTest is CandidateCheck {
    string private json;

    function setUp() public {
        string memory path = vm.envOr("CANDIDATES", string.concat(vm.projectRoot(), "/data/candidates.json"));
        json = vm.readFile(path);
        uint256 height = vm.parseJsonUint(json, ".block");
        string memory allocation = vm.envOr("FORK_CHECK_ALLOCS", string(""));
        if (bytes(allocation).length == 0) {
            string memory url = vm.envOr("RPC_URL", string("https://ethereum-rpc.publicnode.com"));
            vm.createSelectFork(url, height);
        } else {
            vm.loadAllocs(allocation);
        }
        require(block.number == height, "wrong census block");

        probe = new RoundTripProbe();
        vm.deal(address(this), 10_000 ether);
        IWETH(WETH).deposit{value: 10_000 ether}(); // PF-8
        IERC20(WETH).approve(address(probe), type(uint256).max);
        emit log_named_uint("fork block", block.number);
    }

    // ---- The instrument, checked on a token known to behave ----------------

    /// USDC moves what it is told to move. After a made-up large trade opens a
    /// gap (as in lesson 3), the probe must return the formula's number
    /// exactly. If it does not, nothing it says about other tokens counts.
    function test_PlainToken_ProbeReturnsExactlyThePrediction() public {
        IPair sushi = IPair(IFactory(SUSHISWAP_FACTORY).getPair(USDC, WETH));
        vm.deal(WHALE, 5 ether);
        vm.prank(WHALE);
        IWETH(WETH).deposit{value: 5 ether}();
        (uint256 wethReserve, uint256 usdcReserve) = _reserves(sushi);
        uint256 usdcOut = V2Math.amountOut(5 ether, wethReserve, usdcReserve);
        vm.prank(WHALE);
        require(IERC20(WETH).transfer(address(sushi), 5 ether), "WETH transfer failed");
        sushi.swap(usdcOut, 0, WHALE, ""); // USDC is token0 (PF-3)

        (IPair first, IPair second) = _direction(USDC);
        uint256 amountIn = _controlInput(first, second);
        require(amountIn > 0, "the large trade did not open a profitable gap");
        uint256 predicted = _formulaProfit(first, second, amountIn);
        require(predicted > 0, "the control must predict a gain at the selected input");

        Result memory result = _roundTrip(USDC, amountIn, predicted);
        require(result.outcome == Outcome.AsPredicted, "the probe disagrees with the formula on USDC");
        require(result.arrived == result.sent && result.excess == result.sent, "USDC did not arrive in full");
        require(
            !result.viaProbe && result.balanceAvailable && result.held == result.reserve, "USDC needed the longer route"
        );
        emit log_named_uint("USDC control input (wei)", amountIn);
        emit log_named_decimal_uint("USDC control: predicted and actual profit (WETH)", predicted, 18);
    }

    function test_Candidates_RoundTripsFromTheCensus() public {
        _checkCandidates(json, vm.envOr("CHECK_PUBLISHED", block.number == PUBLISHED_BLOCK));
        emit log_named_decimal_uint("1 WETH in USDC at the Uniswap price", _usdcPerWeth(), 6);
    }

    function _controlInput(IPair first, IPair second) internal view returns (uint256) {
        (uint256 weth1, uint256 token1) = _reserves(first);
        (uint256 weth2, uint256 token2) = _reserves(second);
        return controlInput(weth1, token1, weth2, token2);
    }

    function _usdcPerWeth() private view returns (uint256) {
        (uint256 wethReserve, uint256 usdcReserve) = _reserves(IPair(IFactory(UNISWAP_FACTORY).getPair(USDC, WETH)));
        return 1 ether * usdcReserve / wethReserve;
    }
}
