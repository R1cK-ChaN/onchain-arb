// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

import {V2Math} from "../src/FlashSwapArb.sol";
import {Sizing} from "./Sizing.sol";

contract SizingTest {
    function test_RoundingAtBlock26499359() public pure {
        // Reserves on the fork after the local sale of 5 WETH into SushiSwap.
        uint256 usdc1 = 8_387_776_067_430;
        uint256 weth1 = 4_928_061_714_331_568_094_561;
        uint256 usdc2 = 102_020_670_104;
        uint256 weth2 = 69_563_105_774_355_640_912;
        uint256 published = 4_411_703_929_376_820_811;
        uint256 middle = V2Math.amountOut(published, weth1, usdc1);
        require(middle == 7_479_709_944, "published USDC");
        uint256 back = V2Math.amountOut(middle, usdc2, weth2);
        require(back == 4_738_405_875_040_498_085, "published WETH");

        uint256 candidate = Sizing.candidate(usdc1, weth1, usdc2, weth2);
        require(candidate == 4_411_703_929_230_475_491, "excess WETH for the chosen USDC output");
        require(V2Math.amountOut(candidate, weth1, usdc1) == middle, "changed USDC output");
        require(V2Math.amountOut(candidate - 1, weth1, usdc1) < middle, "a smaller input buys the same USDC");
        require(back - candidate == 326_701_945_810_022_594, "gross profit");
        require(published - candidate == 146_345_320, "wei saved");
    }

    function test_NeighborAtBlock26527219() public pure {
        uint256 usdc1 = 8_272_881_997_871;
        uint256 weth1 = 5_000_324_133_293_795_890_742;
        uint256 usdc2 = 100_719_773_619;
        uint256 weth2 = 70_490_295_246_670_939_076;
        uint256 candidate = Sizing.candidate(usdc1, weth1, usdc2, weth2);
        uint256 middle = V2Math.amountOut(candidate, weth1, usdc1);
        require(middle == 7_262_568_333, "adjacent USDC output earns one more wei");
        require(candidate == 4_406_744_034_496_239_460, "WETH input for the better quote");
        require(V2Math.amountOut(middle, usdc2, weth2) - candidate == 320_952_741_832_085_754, "gross profit");
    }
}
