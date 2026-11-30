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

The one exception is translation. A lesson may carry a Chinese translation of
its README as `README.zh.md` next to the English one, and the site has a
Chinese locale built from those files. The English text is the source: change
it first, then the translation. Code, comments and commit messages stay in
English.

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

## The site

`site/` builds the public site from the lesson READMEs and
`docs/protocol-facts.md`. The READMEs stay the source of truth: a lesson is
edited in its own directory, never in a copy under `site/`. The site is
static and is served by GitHub Pages. It uses no paid service and no
analytics that need an account.

## Working in parallel

Several people or agents may work at once, each on its own branch.

- **One owner per directory.** A task names the paths it owns and changes
  nothing else. A lesson directory has one task at a time.
- **Do not edit the root `README.md`.** The lesson table is updated when a
  branch is merged.
- **Protocol fact ids are handed out, not taken.** A task is given a range of
  ids and uses only those. Entries for Ethereum mainnet go directly above the
  first venue heading (`## Binance`), in ascending id order; entries for another chain or venue go in that
  venue's section at the end of the file.
- **Lesson numbers are handed out the same way.**
- **Be gentle with the public endpoints.** They are shared and rate limited.
  Batch reads (PF-22), cache what you fetched under the lesson's `data/`
  directory, which is ignored, and back off on HTTP 429.
