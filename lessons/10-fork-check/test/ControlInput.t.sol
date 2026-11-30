// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

import {controlInput} from "./LongTail.t.sol";

contract ControlOfflineTest {
    /// USDC/WETH reserves after the control's 5 WETH sale at block 26499575.
    function test_ControlInputRoundsTheProductRootOnce() public pure {
        uint256 input =
            controlInput(4_924_279_937_179_320_806_940, 8_394_237_162_820, 69_553_436_100_027_321_357, 102_034_902_582);
        require(input == 4_445_815_148_406_821_265, "wrong control input");
    }
}
