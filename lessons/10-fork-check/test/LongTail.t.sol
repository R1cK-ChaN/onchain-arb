// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

import {RoundTripProbe, IPair, IERC20, V2Math} from "../src/RoundTripProbe.sol";

interface IWETH is IERC20 {
    function deposit() external payable;
}

interface IFactory {
    function getPair(address tokenA, address tokenB) external view returns (address);
}

/// The Foundry cheatcodes this lesson uses. They exist only on the local fork.
interface Vm {
    function createSelectFork(string calldata url, uint256 blockNumber) external returns (uint256);
    function envOr(string calldata name, string calldata defaultValue) external view returns (string memory);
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

/// Executes, on a local copy of Ethereum mainnet, the round trips that the
/// census of lesson 9 found profitable by the swap formula. Nothing here
/// reaches a live network: the WETH is wrapped from conjured ETH.
contract LongTailTest {
    Vm private constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));

    // PF-1, PF-2, PF-3
    address private constant USDC = 0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48;
    address private constant WETH = 0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2;
    address private constant UNISWAP_FACTORY = 0x5C69bEe701ef814a2B6a3EDD4B1652CB9cc5aA6f;
    address private constant SUSHISWAP_FACTORY = 0xC0AEe478e3658e2610c5F7A4A2E1777cE9e4f2Ac;

    address private constant WHALE = address(0xCAFE);

    enum Outcome {
        AsPredicted,
        OtherGain,
        Loss,
        BuyReverts,
        SellReverts
    }

    struct Result {
        Outcome outcome;
        bool matchesCensus; // the formula on the fork gives the census's number
        bool viaProbe; // the direct route reverted and the longer one was tried
        bool smallBuyWorks; // a buy a thousand times smaller did go through
        uint256 held; // token balance of the first pool
        uint256 reserve; // token reserve the first pool reports
        uint256 sent; // tokens the first pool was asked to send
        uint256 arrived; // tokens that reached the second pool
        uint256 counted; // tokens the second pool saw as input
        uint256 back; // WETH that came back
        string reason; // revert reason, if a half reverted
    }

    RoundTripProbe private probe;
    string private json;

    event log(string);
    event log_named_uint(string key, uint256 val);
    event log_named_decimal_uint(string key, uint256 val, uint256 decimals);

    function setUp() public {
        string memory path = vm.envOr("CANDIDATES", string.concat(vm.projectRoot(), "/data/candidates.json"));
        json = vm.readFile(path);
        string memory url = vm.envOr("RPC_URL", string("https://ethereum-rpc.publicnode.com"));
        // The fork must be the block the census read, or its numbers mean nothing here.
        vm.createSelectFork(url, vm.parseJsonUint(json, ".block"));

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
        uint256 amountIn = _bestInput(first, second);
        require(amountIn > 0, "the large trade did not open a profitable gap");
        uint256 predicted = _formulaProfit(first, second, amountIn);

        Result memory result = _roundTrip(USDC, amountIn, predicted);
        require(result.outcome == Outcome.AsPredicted, "the probe disagrees with the formula on USDC");
        require(result.arrived == result.sent && result.counted == result.sent, "USDC did not arrive in full");
        require(!result.viaProbe && result.held == result.reserve, "USDC needed the longer route");
        emit log_named_decimal_uint("USDC control: predicted and actual profit (WETH)", predicted, 18);
    }

    // ---- The candidates ----------------------------------------------------

    function test_Candidates_RoundTripsFromTheCensus() public {
        address[] memory tokens = vm.parseJsonAddressArray(json, ".tokens");
        uint256[] memory inputs = vm.parseJsonUintArray(json, ".inputs");
        uint256[] memory predicted = vm.parseJsonUintArray(json, ".predicted");
        require(tokens.length == inputs.length && tokens.length == predicted.length, "malformed candidates file");

        uint256[5] memory count;
        uint256[5] memory predictedSum;
        uint256 gained;
        uint256 lost;
        uint256 mismatched;
        uint256 smallBuys;

        emit log("token | first pool holds, of its reserve | route | outcome | predicted gain | then:");
        emit log("  a loss or a gain: actual result | arrived of sent | counted of sent");
        emit log("  a revert: the reason | arrived of sent, if the buy went through");
        for (uint256 i = 0; i < tokens.length; i++) {
            Result memory r = _roundTrip(tokens[i], inputs[i], predicted[i]);
            uint256 kind = uint256(r.outcome);
            count[kind]++;
            predictedSum[kind] += predicted[i];
            if (!r.matchesCensus) mismatched++;
            if (r.smallBuyWorks) smallBuys++;
            if (r.back > inputs[i]) gained += r.back - inputs[i];
            else if (kind <= uint256(Outcome.Loss)) lost += inputs[i] - r.back;
            emit log(_line(tokens[i], inputs[i], predicted[i], r));
        }

        emit log("");
        emit log_named_uint("candidates", tokens.length);
        string[5] memory names =
            ["as predicted", "a gain, but not the predicted one", "a loss", "buy reverts", "sell reverts"];
        for (uint256 kind = 0; kind < 5; kind++) {
            emit log(string.concat(
                    names[kind], ": ", vm.toString(count[kind]), ", predicted ", _weth(predictedSum[kind]), " WETH"
                ));
        }
        emit log_named_uint("buy reverts, but a buy 1000 times smaller goes through", smallBuys);
        emit log_named_decimal_uint("WETH actually gained, all candidates", gained, 18);
        emit log_named_decimal_uint("WETH actually lost, all candidates", lost, 18);
        emit log_named_decimal_uint("1 WETH in USDC at the Uniswap price", _usdcPerWeth(), 6);
        require(mismatched == 0, "the fork is not in the state the census read");
    }

    // ---- Helpers -----------------------------------------------------------

    /// Runs one round trip with the probe and undoes it.
    function _roundTrip(address token, uint256 amountIn, uint256 predicted) private returns (Result memory r) {
        (IPair first, IPair second) = _direction(token);
        r.matchesCensus = _formulaProfit(first, second, amountIn) == predicted;

        (, r.reserve) = _reserves(first);
        try IERC20(token).balanceOf(address(first)) returns (uint256 held) {
            r.held = held;
        } catch {}

        // Straight from pool to pool first. If the token will not leave the
        // first pool that way, once more through the probe.
        uint256 snapshot = vm.snapshotState();
        _attempt(r, first, second, amountIn, predicted, false);
        vm.revertToState(snapshot);
        if (r.outcome == Outcome.BuyReverts) {
            snapshot = vm.snapshotState();
            r.viaProbe = true;
            _attempt(r, first, second, amountIn, predicted, true);
            vm.revertToState(snapshot);
        }
        // Still stuck: is it the size, or will the token not leave at all?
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
            try probe.sell(second, WETH, address(this)) returns (uint256 counted, uint256 back) {
                r.counted = counted;
                r.back = back;
                if (back == amountIn + predicted) r.outcome = Outcome.AsPredicted;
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
    function _direction(address token) private view returns (IPair first, IPair second) {
        IPair sushi = IPair(IFactory(SUSHISWAP_FACTORY).getPair(token, WETH));
        IPair uni = IPair(IFactory(UNISWAP_FACTORY).getPair(token, WETH));
        (uint256 sushiWeth, uint256 sushiToken) = _reserves(sushi);
        (uint256 uniWeth, uint256 uniToken) = _reserves(uni);
        return sushiWeth * uniToken < uniWeth * sushiToken ? (sushi, uni) : (uni, sushi);
    }

    /// (WETH reserve, token reserve)
    function _reserves(IPair pair) private view returns (uint256, uint256) {
        (uint112 reserve0, uint112 reserve1,) = pair.getReserves();
        return pair.token0() == WETH ? (uint256(reserve0), uint256(reserve1)) : (uint256(reserve1), uint256(reserve0));
    }

    function _formulaProfit(IPair first, IPair second, uint256 amountIn) private view returns (uint256) {
        (uint256 weth1, uint256 token1) = _reserves(first);
        (uint256 weth2, uint256 token2) = _reserves(second);
        uint256 back = V2Math.amountOut(V2Math.amountOut(amountIn, weth1, token1), token2, weth2);
        return back > amountIn ? back - amountIn : 0;
    }

    /// The WETH input with the largest round-trip profit. Same formula as
    /// lesson 3, used here only for the USDC control.
    function _bestInput(IPair first, IPair second) private view returns (uint256) {
        (uint256 weth1, uint256 token1) = _reserves(first);
        (uint256 weth2, uint256 token2) = _reserves(second);
        uint256 a = 997 * 997 * weth2 * token1;
        uint256 b = 1000 * 1000 * weth1 * token2;
        uint256 c = 997 * (1000 * token2 + 997 * token1);
        if (a <= b) return 0;
        uint256 root = _sqrt(a) * _sqrt(b);
        if (root <= b) return 0;
        return (root - b) / c;
    }

    function _usdcPerWeth() private view returns (uint256) {
        (uint256 wethReserve, uint256 usdcReserve) = _reserves(IPair(IFactory(UNISWAP_FACTORY).getPair(USDC, WETH)));
        return 1 ether * usdcReserve / wethReserve;
    }

    function _line(address token, uint256 amountIn, uint256 predicted, Result memory r)
        private
        pure
        returns (string memory)
    {
        string memory head = string.concat(
            vm.toString(token), " | ", _share(r.held, r.reserve), r.viaProbe ? " | via probe | " : " | direct | "
        );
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
        string memory kind = r.outcome == Outcome.AsPredicted
            ? "as predicted"
            : (r.outcome == Outcome.OtherGain ? "other gain" : "loss");
        return string.concat(head, kind, want, got, " | ", _share(r.arrived, r.sent), " | ", _share(r.counted, r.sent));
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
