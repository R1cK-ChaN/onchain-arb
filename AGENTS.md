# Working rules for this repository

This is a learning project about on-chain arbitrage. It exists to understand
the mechanism by reading live chain state and by simulating on a local fork.
It is not a trading system. These rules apply to people and to coding agents.

## Never do these

1. **Do not send a transaction to a live network.** No mainnet, no L2, no
   sidechain. Anything that changes state runs against a local fork only.
2. **No funded private key enters the repository, a test, a log, a command
   line or a model's context.** Do not ask for one and do not read one. Local
   fork accounts that the fork tool generates are fine.
3. **Do not spend money.** Use free public RPC endpoints that need no account.
   No paid RPC plans, no paid data.
4. **Do not create external accounts** or sign up for services.
5. **Do not push** without being asked.
6. **Do not commit secrets or downloaded data.**

## Language

Code, comments, documentation and commit messages are written in English.

## Engineering rules

- **Protocol facts.** A statement about how a protocol or chain behaves
  (formulas, fees, addresses, ordering rules) is written once in
  `docs/protocol-facts.md` with its source and the date it was checked.
  Lessons cite the entry instead of restating it.
- **Integer arithmetic for amounts.** Token amounts and reserves are integers
  in the token's smallest unit, with the same rounding the contract uses.
  Floats are for display only.
- **Pin the block.** Every read that feeds a comparison names one block
  number, so two pools are compared at the same state and a result can be
  reproduced.
- **One lesson, one mechanism.** Each directory under `lessons/` shows one
  thing and runs on its own. Do not build shared frameworks ahead of need.
