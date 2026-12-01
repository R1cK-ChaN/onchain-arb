pragma solidity 0.8.30;

interface Token {
    function balanceOf(address owner) external view returns (uint256);
    function transfer(address to, uint256 amount) external returns (bool);
}

interface Wrapped is Token {
    function deposit() external payable;
}

interface Pair {
    function token0() external view returns (address);
    function token1() external view returns (address);
    function getReserves() external view returns (uint112, uint112, uint32);
    function swap(uint256 out0, uint256 out1, address to, bytes calldata data) external;
}

interface Vm {
    function envOr(string calldata name, string calldata fallbackValue) external view returns (string memory);
    function createSelectFork(string calldata url, uint256 height) external returns (uint256);
    function deal(address account, uint256 amount) external;
    function prank(address sender, address origin) external;
    function snapshotState() external returns (uint256);
    function revertToStateAndDelete(uint256 snapshot) external returns (bool);
    function roll(uint256 height) external;
    function warp(uint256 timestamp) external;
    function projectRoot() external view returns (string memory);
    function readFile(string calldata path) external view returns (string memory);
    function parseJsonUint(string calldata json, string calldata key) external pure returns (uint256);
    function keyExistsJson(string calldata json, string calldata key) external view returns (bool);
    function parseJsonUintArray(string calldata json, string calldata key) external pure returns (uint256[] memory);
    function parseJsonAddressArray(string calldata json, string calldata key) external pure returns (address[] memory);
}

abstract contract Probe {
    Vm internal constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));
    Wrapped internal constant WETH = Wrapped(0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2);
    address internal constant BUYER = address(uint160(uint256(keccak256("lesson 14 buyer"))));
    address internal constant PEER = address(uint160(uint256(keccak256("lesson 14 peer"))));
    bytes32 internal constant OK = "ok";

    struct Pool {
        Pair pair;
        Token token;
        bool wethFirst;
        uint256 wethReserve;
        uint256 tokenReserve;
    }

    struct Reading {
        bool known;
        uint256 amount;
    }

    struct Leg {
        bytes32 status;
        uint256 asked;
        uint256 beforeAmount;
        uint256 afterAmount;
    }

    struct Sale {
        bytes32 status;
        uint256 usable;
        uint256 back;
    }

    function pool(address pair, address token) internal view returns (Pool memory result) {
        result.pair = Pair(pair);
        result.token = Token(token);
        address first = result.pair.token0();
        result.wethFirst = first == address(WETH);
        require(
            first == (result.wethFirst ? address(WETH) : token)
                && result.pair.token1() == (result.wethFirst ? token : address(WETH)),
            "wrong token pair"
        );
        (result.wethReserve, result.tokenReserve) = reserves(result);
    }

    function reserves(Pool memory venue) internal view returns (uint256, uint256) {
        (uint112 reserve0, uint112 reserve1,) = venue.pair.getReserves();
        return venue.wethFirst ? (reserve0, reserve1) : (reserve1, reserve0);
    }

    function read(Token token, address account) internal view returns (Reading memory result) {
        (bool ok, bytes memory data) = address(token).staticcall(abi.encodeCall(token.balanceOf, (account)));
        if (ok && data.length >= 32) return Reading(true, abi.decode(data, (uint256)));
    }

    function undo(uint256 snapshot) internal {
        require(vm.revertToStateAndDelete(snapshot), "snapshot not restored");
    }

    function emptyStep() internal {
        vm.roll(block.number + 1);
        vm.warp(block.timestamp + 12);
    }

    function quote(uint256 input, uint256 reserveIn, uint256 reserveOut) internal pure returns (uint256) {
        return input * 997 * reserveOut / (reserveIn * 1000 + input * 997);
    }

    function cost(Pool memory venue, uint256 tokens) internal pure returns (uint256) {
        uint256 denominator = 997 * (venue.tokenReserve - tokens);
        return (1000 * venue.wethReserve * tokens + denominator - 1) / denominator;
    }

    function swapOut(Pool memory venue, bool tokenOut, uint256 output, address to) private returns (bytes32) {
        bool firstOut = tokenOut != venue.wethFirst;
        vm.prank(BUYER, BUYER);
        try venue.pair.swap(firstOut ? output : 0, firstOut ? 0 : output, to, "") {
            return OK;
        } catch Error(string memory reason) {
            bytes32 reasonHash = keccak256(bytes(reason));
            if (reasonHash == keccak256("UniswapV2: TRANSFER_FAILED")) return "pair-transfer";
            if (reasonHash == keccak256("UniswapV2: K")) return "K";
            if (reasonHash == keccak256("UniswapV2: OVERFLOW")) return "overflow";
            return "swap-revert";
        } catch {
            return "swap-revert";
        }
    }

    function finish(Leg memory leg, Token token, address to) private view {
        Reading memory afterRead = read(token, to);
        leg.afterAmount = afterRead.amount;
        if (!afterRead.known) leg.status = "unreadable";
        else if (leg.afterAmount == leg.beforeAmount) leg.status = "zero-credit";
        else if (leg.afterAmount < leg.beforeAmount) leg.status = "decrease";
    }

    function buy(Pool memory venue, uint256 input, uint256 output, address to) internal returns (Leg memory leg) {
        leg.asked = output;
        if (output == 0) {
            leg.status = "dust";
            return leg;
        }
        Reading memory beforeRead = read(venue.token, to);
        if (!beforeRead.known) {
            leg.status = "unreadable";
            return leg;
        }
        leg.beforeAmount = beforeRead.amount;
        vm.deal(BUYER, input);
        vm.prank(BUYER, BUYER);
        WETH.deposit{value: input}();
        vm.prank(BUYER, BUYER);
        require(WETH.transfer(address(venue.pair), input), "WETH payment failed");
        leg.status = swapOut(venue, true, output, to);
        if (leg.status == OK) finish(leg, venue.token, to);
    }

    function move(Token token, address to, uint256 amount) internal returns (Leg memory leg) {
        leg.asked = amount;
        Reading memory beforeRead = read(token, to);
        if (!beforeRead.known) {
            leg.status = "unreadable";
            return leg;
        }
        leg.beforeAmount = beforeRead.amount;
        vm.prank(BUYER, BUYER);
        (bool ok, bytes memory data) = address(token).call(abi.encodeCall(token.transfer, (to, amount)));
        if (!ok || (data.length != 0 && (data.length < 32 || abi.decode(data, (uint256)) != 1))) {
            leg.status = "token-refused";
            return leg;
        }
        leg.status = OK;
        finish(leg, token, to);
    }

    function sell(Pool memory venue, Leg memory received) internal returns (Sale memory result) {
        result.status = received.status;
        if (result.status != OK) return result;
        (uint256 wethReserve, uint256 tokenReserve) = reserves(venue);
        result.usable = min(usableInput(received, tokenReserve), type(uint112).max);
        if (result.usable == 0) {
            result.status = "no-input";
            return result;
        }
        uint256 output = quote(result.usable, tokenReserve, wethReserve);
        if (output == 0) {
            result.status = "dust";
            return result;
        }
        uint256 beforeWeth = WETH.balanceOf(BUYER);
        result.status = swapOut(venue, false, output, BUYER);
        if (result.status == OK) result.back = WETH.balanceOf(BUYER) - beforeWeth;
    }

    function usableInput(Leg memory received, uint256 reserve) internal pure returns (uint256) {
        if (received.afterAmount <= received.beforeAmount || received.afterAmount <= reserve) return 0;
        uint256 fresh = received.afterAmount - received.beforeAmount;
        return min(min(fresh, received.asked), received.afterAmount - reserve);
    }

    function min(uint256 left, uint256 right) internal pure returns (uint256) {
        return left < right ? left : right;
    }
}
