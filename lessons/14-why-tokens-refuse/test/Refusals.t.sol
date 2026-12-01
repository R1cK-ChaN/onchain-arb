pragma solidity 0.8.30;

import {Pair, Probe, Token} from "../src/Probe.sol";

interface Factory {
    function getPair(address token, address weth) external view returns (address);
}

abstract contract SizeSearch is Probe {
    struct Capacity {
        uint256 ceiling;
        uint256 largest;
        uint256 sample;
        bytes32 failure;
        uint256 uncredited;
    }

    function trySize(Pool memory venue, uint256 size) internal virtual returns (bytes32) {
        uint256 snapshot = vm.snapshotState();
        Leg memory leg = buy(venue, cost(venue, size), size, BUYER);
        undo(snapshot);
        return leg.status;
    }

    function checkSize(Pool memory venue, Capacity memory cap, uint256 size) private returns (bytes32 status) {
        status = trySize(venue, size);
        if ((status == "zero-credit" || status == "decrease") && size > cap.uncredited) cap.uncredited = size;
    }

    function capacity(Pool memory venue, uint256 ceiling, uint256 referenceSize)
        internal
        returns (Capacity memory cap)
    {
        cap.ceiling = ceiling;
        if (ceiling == 0) {
            cap.failure = "empty-domain";
            return cap;
        }
        if (referenceSize > 0 && referenceSize <= ceiling && checkSize(venue, cap, referenceSize) == OK) {
            cap.sample = referenceSize;
            cap.largest = referenceSize;
        }
        uint256 upper = ceiling + 1;
        for (uint256 size = ceiling; size > cap.largest; size = size < 16 ? 1 : size / 16) {
            bytes32 outcome = checkSize(venue, cap, size);
            if (outcome == OK) {
                cap.largest = size;
                break;
            }
            upper = size;
            cap.failure = outcome;
            if (size == 1) break;
        }
        if (cap.largest == 0) return cap;
        if (cap.sample == 0) cap.sample = cap.largest;
        while (upper <= ceiling && upper - cap.largest > 1) {
            uint256 middle = cap.largest + (upper - cap.largest) / 2;
            bytes32 outcome = checkSize(venue, cap, middle);
            if (outcome == OK) {
                cap.largest = middle;
            } else {
                upper = middle;
                cap.failure = outcome;
            }
        }
    }

    function receiptRank(bytes32 status) private pure returns (uint256) {
        if (status == OK) return 2;
        if (status == "zero-credit" || status == "decrease") return 1;
        return 0;
    }

    function outgoing(Pool memory venue, bool peer, uint256 wallet)
        internal
        returns (Leg memory chosen, Sale memory chosenSale)
    {
        for (uint256 size = wallet; size > 0; size = size < 16 ? 1 : size / 16) {
            uint256 snapshot = vm.snapshotState();
            Leg memory leg = move(venue.token, peer ? PEER : address(venue.pair), size);
            Sale memory sale;
            if (!peer) sale = sell(venue, leg);
            undo(snapshot);
            bool worked = leg.status == OK && (peer || sale.status == OK);
            if (size == wallet || worked || receiptRank(leg.status) > receiptRank(chosen.status)) {
                chosen = leg;
                chosenSale = sale;
            }
            if (worked || size == 1) break;
        }
    }
}

contract RefusalsTest is SizeSearch {
    address private constant USDC = 0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48;
    Factory private constant SUSHI = Factory(0xC0AEe478e3658e2610c5F7A4A2E1777cE9e4f2Ac);
    Factory private constant UNI = Factory(0x5C69bEe701ef814a2B6a3EDD4B1652CB9cc5aA6f);
    string private sample;

    event log_named_bytes(string key, bytes value);

    function setUp() public {
        sample = vm.readFile(vm.envOr("LESSON14_SAMPLE", string.concat(vm.projectRoot(), "/data/sample.json")));
        uint256 height = vm.parseJsonUint(sample, ".block");
        vm.createSelectFork(vm.envOr("LESSON14_RPC", string("archive")), height);
        require(block.chainid == 1 && block.number == height, "wrong fork");
        require(BUYER.code.length == 0 && PEER.code.length == 0, "expected ordinary addresses");
    }

    function test_USDCControl() public {
        Pool memory sushi = pool(SUSHI.getPair(USDC, address(WETH)), USDC);
        Pool memory uni = pool(UNI.getPair(USDC, address(WETH)), USDC);
        uint256 shove = 5 ether;
        Leg memory opened = buy(sushi, shove, quote(shove, sushi.wethReserve, sushi.tokenReserve), PEER);
        require(opened.status == OK, "control gap");
        (sushi.wethReserve, sushi.tokenReserve) = reserves(sushi);
        uint256 input = 0.01 ether;
        uint256 output = quote(input, uni.wethReserve, uni.tokenReserve);
        uint256 expected = quote(output, sushi.tokenReserve, sushi.wethReserve);
        require(expected > input, "expected positive control");
        for (uint256 route = 0; route < 2; ++route) {
            (Sale memory sale,,) = trip(uni, sushi, input, route == 1);
            require(sale.status == OK && sale.usable == output && sale.back == expected, "USDC round trip");
        }
        Leg memory funded = buy(uni, cost(uni, output), output, BUYER);
        require(funded.status == OK && funded.afterAmount - funded.beforeAmount == output, "USDC payout");
        for (uint256 target = 0; target < 3; ++target) {
            Pool memory venue = target == 0 ? uni : sushi;
            (Leg memory leg, Sale memory sale) = outgoing(venue, target == 2, output);
            require(leg.status == OK && leg.afterAmount - leg.beforeAmount == output, "USDC receipt");
            require(target == 2 || (sale.status == OK && sale.back > 0), "USDC sale");
        }
        emit log_named_bytes("control", abi.encode(block.number, input, expected));
    }

    function test_CensusSample() public {
        address[] memory tokens = vm.parseJsonAddressArray(sample, ".tokens");
        address[] memory sushi = vm.parseJsonAddressArray(sample, ".sushi");
        address[] memory uni = vm.parseJsonAddressArray(sample, ".uni");
        uint256[] memory inputs = vm.parseJsonUintArray(sample, ".inputs");
        uint256[] memory predicted = vm.parseJsonUintArray(sample, ".predicted");
        require(
            tokens.length == sushi.length && tokens.length == uni.length && tokens.length == inputs.length
                && tokens.length == predicted.length,
            "bad sample"
        );
        emit log_named_bytes("sample", abi.encode(block.number, block.timestamp, block.basefee, tokens.length));
        if (vm.keyExistsJson(sample, ".gasUnits")) {
            emit log_named_bytes("gasUnits", abi.encode(vm.parseJsonUint(sample, ".gasUnits")));
        }
        for (uint256 index = 0; index < tokens.length; ++index) {
            uint256 snapshot = vm.snapshotState();
            measure(pool(sushi[index], tokens[index]), pool(uni[index], tokens[index]), inputs[index], predicted[index]);
            undo(snapshot);
        }
    }

    function measure(Pool memory sushi, Pool memory uni, uint256 input, uint256 predicted) private {
        bool sushiFirst = sushi.wethReserve * uni.tokenReserve < uni.wethReserve * sushi.tokenReserve;
        (Pool memory cheap, Pool memory dear) = sushiFirst ? (sushi, uni) : (uni, sushi);
        uint256 nominal = quote(input, cheap.wethReserve, cheap.tokenReserve);
        require(quote(nominal, dear.tokenReserve, dear.wethReserve) == input + predicted, "census mismatch");
        emit log_named_bytes(
            "token",
            abi.encode(
                address(cheap.token),
                sushiFirst,
                cheap.wethReserve,
                cheap.tokenReserve,
                dear.wethReserve,
                dear.tokenReserve,
                input,
                predicted
            )
        );
        idle(cheap, dear);
        Capacity memory cheapCap = payout(cheap, input);
        Capacity memory dearCap = payout(dear, input);
        if (cheapCap.sample != 0) directions(cheap, dear, cheapCap.sample, true);
        else if (dearCap.sample != 0) directions(dear, cheap, dearCap.sample, false);
        sweep(cheap, dear, input, cheapCap.largest);
    }

    function idle(Pool memory cheap, Pool memory dear) private {
        Reading memory beforeCheap = read(cheap.token, address(cheap.pair));
        Reading memory beforeDear = read(dear.token, address(dear.pair));
        uint256 snapshot = vm.snapshotState();
        emptyStep();
        Reading memory afterCheap = read(cheap.token, address(cheap.pair));
        Reading memory afterDear = read(dear.token, address(dear.pair));
        undo(snapshot);
        emit log_named_bytes("idle", abi.encode(beforeCheap, beforeDear, afterCheap, afterDear));
    }

    function payout(Pool memory venue, uint256 input) private returns (Capacity memory cap) {
        uint256 wethHeld = WETH.balanceOf(address(venue.pair));
        uint256 room = wethHeld < type(uint112).max ? type(uint112).max - wethHeld : 0;
        cap = capacity(
            venue,
            quote(room, venue.wethReserve, venue.tokenReserve),
            quote(input, venue.wethReserve, venue.tokenReserve)
        );
        Leg memory leg;
        uint256 size = cap.sample != 0 ? cap.sample : cap.uncredited;
        if (size != 0) {
            uint256 snapshot = vm.snapshotState();
            leg = buy(venue, cost(venue, size), size, BUYER);
            undo(snapshot);
            require(
                cap.sample != 0 ? leg.status == OK : leg.status == "zero-credit" || leg.status == "decrease",
                "payout did not repeat"
            );
        }
        emit log_named_bytes("payout", abi.encode(cap, leg));
    }

    function directions(Pool memory source, Pool memory other, uint256 size, bool cheapSource) private {
        uint256 snapshot = vm.snapshotState();
        Reading memory beforeBuy = read(source.token, address(other.pair));
        Leg memory seed = buy(source, cost(source, size), size, BUYER);
        require(seed.status == OK, "funding did not repeat");
        Reading memory afterBuy = read(source.token, address(other.pair));
        uint256 wallet = seed.afterAmount - seed.beforeAmount;
        uint256 peerSize;
        for (uint256 target = 0; target < 3; ++target) {
            Pool memory venue = target == (cheapSource ? 0 : 1) ? source : other;
            (Leg memory leg, Sale memory sale) = outgoing(venue, target == 2, wallet);
            if (target == 2) peerSize = leg.asked;
            emit log_named_bytes("outgoing", abi.encode(target, leg, sale));
        }
        Leg memory peer = move(source.token, PEER, peerSize);
        Reading memory afterPeer = read(source.token, address(other.pair));
        undo(snapshot);
        emit log_named_bytes("watch", abi.encode(cheapSource, beforeBuy, afterBuy, peer.status, afterPeer));
    }

    function trip(Pool memory cheap, Pool memory dear, uint256 input, bool viaWallet)
        private
        returns (Sale memory sale, uint256 asked, bytes32 stage)
    {
        uint256 snapshot = vm.snapshotState();
        asked = quote(input, cheap.wethReserve, cheap.tokenReserve);
        Leg memory leg = buy(cheap, input, asked, viaWallet ? BUYER : address(dear.pair));
        stage = "buy";
        if (viaWallet && leg.status == OK) {
            stage = "transfer";
            uint256 credit = min(leg.afterAmount - leg.beforeAmount, asked);
            leg = move(cheap.token, address(dear.pair), credit);
        }
        if (leg.status == OK) stage = "sell";
        sale = sell(dear, leg);
        undo(snapshot);
    }

    function sweep(Pool memory cheap, Pool memory dear, uint256 censusInput, uint256 largest) private {
        uint256 upper = dear.wethReserve - 1;
        if (upper == 0) return;
        uint256[] memory sizes = new uint256[](128);
        uint256 count;
        for (uint256 size = 1; size <= upper; size *= 2) {
            sizes[count++] = size;
        }
        sizes[count++] = upper;
        sizes[count++] = censusInput;
        if (largest > 0) {
            sizes[count++] = cost(cheap, largest);
            if (largest + 1 < cheap.tokenReserve) {
                uint256 boundary = cost(cheap, largest + 1);
                sizes[count++] = boundary - 1;
                sizes[count++] = boundary;
            }
        }
        for (uint256 index = 0; index < count; ++index) {
            uint256 size = sizes[index];
            if (size == 0 || size > upper) continue;
            bool seen;
            for (uint256 previous = 0; previous < index; ++previous) {
                if (sizes[previous] == size) seen = true;
            }
            if (seen) continue;
            for (uint256 route = 0; route < 2; ++route) {
                (Sale memory sale, uint256 asked, bytes32 stage) = trip(cheap, dear, size, route == 1);
                emit log_named_bytes("trip", abi.encode(size, route, stage, asked, sale));
            }
        }
    }
}

contract ReceiptFixture {
    mapping(address => uint256) private credits;
    uint256 private immutable limit;

    constructor(uint256 maxTransfer) {
        limit = maxTransfer;
    }

    function balanceOf(address owner) external view returns (uint256) {
        return credits[owner] + block.number + block.timestamp;
    }

    function transfer(address to, uint256 amount) external returns (bool) {
        require(msg.sender == tx.origin, "expected ordinary sender");
        if (amount > limit) return false;
        credits[to] += amount / 2;
        return true;
    }
}

contract SearchTest is SizeSearch {
    uint256 private threshold;

    function trySize(Pool memory, uint256 size) internal view override returns (bytes32) {
        return size <= threshold ? OK : bytes32("pair-transfer");
    }

    function test_BoundsAndOneUnitPayout() public {
        Pool memory venue;
        uint256[5] memory limits = [uint256(0), 1, 7, 129, 1024];
        for (uint256 index = 0; index < limits.length; ++index) {
            threshold = limits[index];
            Capacity memory cap = capacity(venue, 1024, 128);
            require(cap.largest == threshold && cap.sample <= threshold, "wrong payout bound");
            require((threshold == 0) == (cap.sample == 0), "unfunded sample");
            require((cap.failure == bytes32(0)) == (threshold == cap.ceiling), "wrong boundary failure");
        }
    }

    function test_ExactOutputFundingRoundsUp() public pure {
        Pool memory venue;
        venue.wethReserve = 997;
        venue.tokenReserve = 2000;
        for (uint256 output = 1; output < venue.tokenReserve; ++output) {
            uint256 input = cost(venue, output);
            require(quote(input, venue.wethReserve, venue.tokenReserve) >= output, "underfunded");
            require(quote(input - 1, venue.wethReserve, venue.tokenReserve) < output, "overfunded");
        }
    }

    function test_SellCountsOnlyThisTransfersInput() public pure {
        require(usableInput(Leg(OK, 100, 1300, 1350), 1000) == 50, "counted old excess");
        require(usableInput(Leg(OK, 100, 980, 1050), 1000) == 50, "ignored old deficit");
        require(usableInput(Leg(OK, 100, 1000, 1200), 1000) == 100, "counted extra credit");
        require(usableInput(Leg(OK, 100, 1000, 900), 1000) == 0, "negative arrival");
        require(usableInput(Leg(OK, 100, 900, 950), 1000) == 0, "still below reserve");
    }

    function test_SeparateShortZeroAndRefusedTransfers() public {
        Token token = Token(address(new ReceiptFixture(100)));
        Leg memory short = move(token, PEER, 100);
        require(short.status == OK && short.afterAmount - short.beforeAmount == 50, "short receipt");
        Leg memory zero = move(token, PEER, 1);
        require(zero.status == "zero-credit" && zero.afterAmount == zero.beforeAmount, "zero receipt");
        require(move(token, PEER, 101).status == "token-refused", "returned false");
    }

    function test_OutgoingKeepsSmallerZeroCredit() public {
        Pool memory venue;
        venue.token = Token(address(new ReceiptFixture(1)));
        for (uint256 target = 0; target < 2; ++target) {
            bool peer = target == 1;
            (Leg memory leg, Sale memory sale) = outgoing(venue, peer, 16);
            require(leg.asked == 1 && leg.status == "zero-credit", "16-unit refusal hid accepted 1-unit transfer");
            require(leg.beforeAmount == leg.afterAmount, "recipient balance changed");
            require(peer || sale.status == "zero-credit", "wrong sale");
        }
    }

    function getReserves() external pure returns (uint112, uint112, uint32) {
        return (1, 1000, 0);
    }

    function test_OutgoingPrefersPositiveCreditEvenWhenTheSaleFails() public {
        Pool memory venue;
        venue.pair = Pair(address(this));
        venue.wethFirst = true;
        venue.token = Token(address(new ReceiptFixture(16)));
        (Leg memory leg, Sale memory sale) = outgoing(venue, false, 256);
        require(leg.asked == 16 && leg.status == OK && leg.afterAmount - leg.beforeAmount == 8, "lost positive credit");
        require(sale.status != OK, "unexpected sale");
    }

    function test_DustUsesTheOutputAssetOfEachLeg() public {
        Pool memory venue;
        // One wei into row 7's cheap pool at Ethereum block 26,499,575.
        uint256 tokens = quote(1, 559_903_090_621_938_760, 14_559_945_439_097_102);
        Leg memory bought = buy(venue, 1, tokens, BUYER);
        require(tokens == 0 && bought.asked == 0 && bought.status == "dust", "buy dust is zero token output");

        venue.pair = Pair(address(this));
        venue.wethFirst = true;
        Sale memory sale = sell(venue, Leg(OK, 1, 1000, 1001));
        require(sale.usable == 1 && sale.status == "dust" && sale.back == 0, "sell dust is zero WETH output");
    }

    function test_EmptyStepCanDetectDriftAndRestoresTheClock() public {
        Token token = Token(address(new ReceiptFixture(100)));
        uint256 before = read(token, PEER).amount;
        uint256 snapshot = vm.snapshotState();
        emptyStep();
        require(read(token, PEER).amount == before + 13, "idle change missed");
        undo(snapshot);
        require(read(token, PEER).amount == before, "idle change leaked");
    }
}
