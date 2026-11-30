## Change

<!-- Describe the change and link the issue if there is one. For a lesson,
give the one question it answers and the free public source you used. -->

## Evidence

<!-- Give the block, snapshot or time window. Report what you measured,
including failures, and identify anything you could not check. List each
verification command and its result, including make check when available. -->

## Lesson checklist

<!-- Use CONTRIBUTING.md for the full instructions. Remove items that do
not apply to this change. -->

- [ ] One mechanism runs on its own in the assigned lesson directory. Only
  the agreed paths changed.
- [ ] Live access is read-only. State changes use a local fork. The work
  uses no funded account, private key, paid service or new external account.
- [ ] Offline tests use fixed inputs. Python uses the standard library, with
  `unittest` tests beside the script. Foundry uses `libs = []`, declares the
  cheatcodes it needs in a local `Vm` interface and passes `forge fmt --check`.
- [ ] Amounts use integers in the token's smallest unit and match contract
  rounding. Comparisons share a pinned block or identify the observed snapshot
  or time window.
- [ ] Contract reads use Multicall3 where applicable (PF-22) and back off on
  HTTP 429. Downloads stay in the ignored lesson `data/` directory. The
  changes contain no secrets or downloaded data.
- [ ] Protocol claims cite PF IDs. New facts use assigned IDs and give a
  source and check date in `docs/protocol-facts.md`.
- [ ] The English README has **Run it**, **What it does**, **Observed**,
  **Reading the result**, **What this lesson cannot tell** and **Offline
  checks**. Observations give the block or window, outcomes and failures.

<!-- For a new lesson, paste the proposed root README table row here.
Include the number, linked title, needs and status. The maintainer adds it
when merging. -->
