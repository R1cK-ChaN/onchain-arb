# Position and swap observations

Ethereum blocks 20,002,048 through 20,002,247, inclusive. Each position is identified by its block and the log indices of its mint and burn. Linked log indices open the transaction receipt.

Pool ranks follow swap counts in this window. Each pair below lists token0 then token1.

1. [Pool 0x11b815ef…](https://etherscan.io/address/0x11b815efb8f581194ae79006d24e0d814b7697f6) with [WETH](https://etherscan.io/address/0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2) / [USDT](https://etherscan.io/address/0xdac17f958d2ee523a2206206994597c13d831ec7) and fee tier 500.
2. [Pool 0x88e6a0c2…](https://etherscan.io/address/0x88e6a0c2ddd26feeb64f039a2c41296fcb3f5640) with [USDC](https://etherscan.io/address/0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48) / [WETH](https://etherscan.io/address/0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2) and fee tier 500.
3. [Pool 0xc7bbec68…](https://etherscan.io/address/0xc7bbec68d12a0d1830360f8ec58fa599ba1b0e9b) with [WETH](https://etherscan.io/address/0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2) / [USDT](https://etherscan.io/address/0xdac17f958d2ee523a2206206994597c13d831ec7) and fee tier 100.
4. [Pool 0x37ea8f11…](https://etherscan.io/address/0x37ea8f1188ab0fae47cba3469a295e8da5442189) with [PEW](https://etherscan.io/address/0x382ea807a61a418479318efd96f1efbc5c1f2c21) / [WETH](https://etherscan.io/address/0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2) and fee tier 3000.
5. [Pool 0x8107fca5…](https://etherscan.io/address/0x8107fca5494375fc743a9fc4d4844353a1af3d94) with [TURBO](https://etherscan.io/address/0xa35923162c49cf95e6bf26623385eb431ad920d3) / [WETH](https://etherscan.io/address/0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2) and fee tier 3000.

## Position accounts

Fees show raw token0 units above raw token1 units. Inventory change values the change in principal at the final enclosed swap price. It uses WETH wei when the pool contains WETH, otherwise raw token1 units. Gas, direct ETH paid to the fee recipient after outflows, and the remainder are in wei. Each remainder charges the full transactions, including gas for other swaps they contain. A row marked “shared receipts” leaves the individual remainder unknown.

| Block · mint/burn | Pool and ticks | Fees 0 / 1 | Inventory change | Gas | Direct ETH | Remainder |
|---|---|---:|---:|---:|---:|---:|
| 20002064 · [8](https://etherscan.io/tx/0xad54dd6ca52c24d0ca642e9ae7de1ec90c48d42944cbb4ec49dc2d62cc8b5c2a#eventlog)/[108](https://etherscan.io/tx/0x222b120b578381e9b69c52addd26a3768ab4f551d04dd6de7f957cd2cb198753#eventlog) | 4<br>[-179880, -179640) | 0<br>1977527639406383 | -5863647722156420 | 37112840890965647 | 0 | -40998960973715684 |

## Enclosed swaps

The amount columns show gross input above output, both in raw token units. The token numbers refer to the pool list above. The share is the minted position’s fraction of active liquidity at the start of the swap. A second line gives the minimum and maximum across paid steps when these differ from the opening share. Percentages are rounded to four decimal places.

The limit is the call’s scaled square root price. “Edge” uses the protocol extreme for that direction. “Assumed edge” marks a receipt-only benchmark. The alternate quote removes this mint. It carries state forward while earlier calls are verified and fill the same fixed input or output. A row marked “single swap” starts from the observed pre-swap price and is excluded from the outcome counts.

| Block · mint/burn | Swap log | Token in → out | Fixed amount and limit | LP share | Observed in / out | Without mint, in / out |
|---|---:|---|---|---:|---:|---:|
| 20002064 · 8/108 | [46](https://etherscan.io/tx/0xb234033b3152904164fe2d6ddce00fc45970275ef6aedb95b523de3c7c15a173#eventlog) | 1 → 0 | exact input<br>edge | 55.3042% | 1191910239400145046<br>76104500621729533858335353 | 1191910239400145046<br>75280764047851277620634473 |
