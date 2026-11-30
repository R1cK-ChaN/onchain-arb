// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

interface Vm {
    function createSelectFork(string calldata url, uint256 blockNumber) external returns (uint256);
    function envOr(string calldata name, string calldata defaultValue) external view returns (string memory);
    function readFile(string calldata path) external view returns (string memory);
    function parseJsonUint(string calldata json, string calldata path) external pure returns (uint256);
    function parseJsonBytes32(string calldata json, string calldata path) external pure returns (bytes32);
    function toString(uint256 value) external pure returns (string memory);
    function roll(uint256 blockNumber) external;
    function prank(address sender) external;
    function startPrank(address sender) external;
    function stopPrank() external;
}

interface IERC20 {
    function approve(address spender, uint256 amount) external returns (bool);
    function transfer(address to, uint256 amount) external returns (bool);
    function balanceOf(address owner) external view returns (uint256);
    function decimals() external view returns (uint8);
}

interface IConditionalTokens {
    function setApprovalForAll(address operator, bool approved) external;
    function balanceOf(address owner, uint256 id) external view returns (uint256);
    function payoutDenominator(bytes32 conditionId) external view returns (uint256);
}

interface INegRiskAdapter {
    function ctf() external view returns (address);
    function col() external view returns (IERC20);
    function wcol() external view returns (address);
    function getQuestionCount(bytes32 marketId) external view returns (uint256);
    function getFeeBips(bytes32 marketId) external view returns (uint256);
    function getDetermined(bytes32 marketId) external view returns (bool);
    function getConditionId(bytes32 questionId) external view returns (bytes32);
    function getPositionId(bytes32 questionId, bool yes) external view returns (uint256);
}

interface ICollateralOnramp {
    function wrap(address asset, address to, uint256 amount) external;
}

interface INegRiskCtfCollateralAdapter {
    function NEG_RISK_ADAPTER() external view returns (address);
    function COLLATERAL_TOKEN() external view returns (address);
    function CONDITIONAL_TOKENS() external view returns (address);
    function USDCE() external view returns (address);
    function WRAPPED_COLLATERAL() external view returns (address);
    function splitPosition(
        address collateral,
        bytes32 parent,
        bytes32 conditionId,
        uint256[] calldata partition,
        uint256 amount
    ) external;
    function convertPositions(bytes32 marketId, uint256 indexSet, uint256 amount) external;
}

function amountAfterFee(uint256 amount, uint256 feeBips) pure returns (uint256) {
    return amount - amount * feeBips / 10_000;
}

contract FeeRoundingTest {
    function test_FloorsConversionFee() public pure {
        require(amountAfterFee(19_999, 1) == 19_998, "wrong net amount");
    }
}

contract NegRiskTest {
    Vm private constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));

    INegRiskAdapter private constant LEGACY = INegRiskAdapter(0xd91E80cF2E7be2e162c6513ceD06f1dD0dA35296);
    INegRiskCtfCollateralAdapter private constant ADAPTER =
        INegRiskCtfCollateralAdapter(0xadA2005600Dec949baf300f4C6120000bDB6eAab);
    IConditionalTokens private constant CTF = IConditionalTokens(0x4D97DCd97eC945f40cF65F87097ACe5EA0476045);
    IERC20 private constant PUSD = IERC20(0xC011a7E12a19f7B1f670d46F03B03f3342E82DFB);
    ICollateralOnramp private constant ONRAMP = ICollateralOnramp(0x93070a847efEf7F70739046A929D47a521F5B8ee);
    address private constant ACTOR = address(uint160(uint256(keccak256("lesson 13 fork actor"))));
    uint256 private constant UNIT = 1_000_000;

    struct Question {
        bytes32 condition;
        uint256 yes;
        uint256 no;
    }

    Question[] private questions;
    bytes32 private marketId;
    uint256 private feeBips;

    event log_named_uint(string label, uint256 value);

    function setUp() public {
        string memory json = vm.readFile("data/candidates.json");
        uint256 height = vm.parseJsonUint(json, ".block");
        string memory url = vm.envOr("RPC_URL", "https://tenderly.rpc.polygon.community");
        vm.createSelectFork(url, height);
        require(block.chainid == 137 && block.number == height, "wrong Polygon fork");
        // BLOCKHASH can read a previous block. Move only the local height, then restore it.
        vm.roll(height + 1);
        require(blockhash(height) == vm.parseJsonBytes32(json, ".blockHash"), "wrong fork block hash");
        vm.roll(height);
        require(ADAPTER.NEG_RISK_ADAPTER() == address(LEGACY), "wrong negative-risk adapter");
        require(ADAPTER.CONDITIONAL_TOKENS() == address(CTF) && LEGACY.ctf() == address(CTF), "wrong CTF");
        require(ADAPTER.COLLATERAL_TOKEN() == address(PUSD) && PUSD.decimals() == 6, "wrong pUSD");
        require(
            ADAPTER.USDCE() == address(LEGACY.col()) && ADAPTER.WRAPPED_COLLATERAL() == LEGACY.wcol(),
            "wrong collateral wiring"
        );

        marketId = vm.parseJsonBytes32(json, ".marketId");
        uint256 count = LEGACY.getQuestionCount(marketId);
        require(count >= 3 && count == vm.parseJsonUint(json, ".questionCount"), "incomplete CTF event");
        require(!LEGACY.getDetermined(marketId), "event already determined");
        feeBips = LEGACY.getFeeBips(marketId);
        for (uint256 i; i < count; ++i) {
            string memory prefix = string.concat(".questions[", vm.toString(i), "].");
            bytes32 questionId = vm.parseJsonBytes32(json, string.concat(prefix, "questionId"));
            require(questionId == bytes32(uint256(marketId) + i), "wrong question index");
            Question memory q = Question({
                condition: vm.parseJsonBytes32(json, string.concat(prefix, "conditionId")),
                yes: vm.parseJsonUint(json, string.concat(prefix, "yesToken")),
                no: vm.parseJsonUint(json, string.concat(prefix, "noToken"))
            });
            require(LEGACY.getConditionId(questionId) == q.condition, "wrong condition ID");
            require(LEGACY.getPositionId(questionId, true) == q.yes, "wrong YES ID");
            require(LEGACY.getPositionId(questionId, false) == q.no, "wrong NO ID");
            require(CTF.payoutDenominator(q.condition) == 0, "question already resolved");
            require(CTF.balanceOf(ACTOR, q.yes) == 0 && CTF.balanceOf(ACTOR, q.no) == 0, "actor holds positions");
            questions.push(q);
        }
        _fundActor(2 * UNIT);
    }

    function test_OneNo() public {
        _splitAndConvert(1);
    }

    function test_TwoNos() public {
        _splitAndConvert(2);
    }

    function _fundActor(uint256 amount) private {
        IERC20 usdce = LEGACY.col();
        // Move existing collateral on the local fork, then wrap it into pUSD.
        vm.prank(LEGACY.wcol());
        require(usdce.transfer(ACTOR, amount), "fork funding failed");
        vm.startPrank(ACTOR);
        require(usdce.approve(address(ONRAMP), amount), "onramp approval failed");
        ONRAMP.wrap(address(usdce), ACTOR, amount);
        require(PUSD.balanceOf(ACTOR) == amount, "wrong starting pUSD");
        require(PUSD.approve(address(ADAPTER), amount), "pUSD approval failed");
        CTF.setApprovalForAll(address(ADAPTER), true);
        vm.stopPrank();
    }

    function _splitAndConvert(uint256 splitCount) private {
        uint256[] memory partition = new uint256[](2);
        partition[0] = 1;
        partition[1] = 2;

        vm.startPrank(ACTOR);
        uint256 splitGas;
        for (uint256 i; i < splitCount; ++i) {
            Question memory q = questions[i];
            uint256 beforeCall = gasleft();
            ADAPTER.splitPosition(address(PUSD), bytes32(0), q.condition, partition, UNIT);
            splitGas += beforeCall - gasleft();
            require(CTF.balanceOf(ACTOR, q.yes) == UNIT && CTF.balanceOf(ACTOR, q.no) == UNIT, "wrong split pair");
        }
        uint256 unspent = (2 - splitCount) * UNIT;
        require(PUSD.balanceOf(ACTOR) == unspent, "wrong pUSD spent on splits");

        bytes32 eventId = marketId;
        uint256 indexSet = (uint256(1) << splitCount) - 1;
        uint256 beforeConvert = gasleft();
        ADAPTER.convertPositions(eventId, indexSet, UNIT);
        uint256 convertGas = beforeConvert - gasleft();
        vm.stopPrank();

        uint256 afterFee = amountAfterFee(UNIT, feeBips);
        for (uint256 i; i < questions.length; ++i) {
            Question memory q = questions[i];
            require(CTF.balanceOf(ACTOR, q.yes) == (i < splitCount ? UNIT : afterFee), "wrong final YES balance");
            require(CTF.balanceOf(ACTOR, q.no) == 0, "NO remaining");
        }
        uint256 returned = PUSD.balanceOf(ACTOR) - unspent;
        require(returned == (splitCount - 1) * afterFee, "wrong pUSD returned");
        emit log_named_uint("Polygon block", block.number);
        emit log_named_uint("questions", questions.length);
        emit log_named_uint("conversion fee (bps)", feeBips);
        emit log_named_uint("NO positions converted", splitCount);
        emit log_named_uint("each complementary YES (base units)", afterFee);
        emit log_named_uint("pUSD returned (base units)", returned);
        emit log_named_uint("split gas", splitGas);
        emit log_named_uint("convert gas", convertGas);
        emit log_named_uint("split plus convert gas", splitGas + convertGas);
    }
}
