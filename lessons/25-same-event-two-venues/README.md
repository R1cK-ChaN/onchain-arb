# Lesson 25: the same event on two venues

Both venues ask whether the high in Dallas will be 60–61°F. Buy No on
Polymarket and Yes on Kalshi. If Dallas Love Field records 60°F and the
Dallas/Fort Worth report gives 62°F, both purchases pay zero. The date,
city and temperature range all match.

Gebele and Matthes found persistent average price differences of 2–4% for
markets they classified as equivalent in their 2018–2025 cross-venue data.
This lesson asks a narrower question. What would have to go right for a
Polymarket share and a Kalshi contract to pay one dollar between them?
[Paper, arXiv:2601.01706](https://arxiv.org/abs/2601.01706)

## Run it

Run these commands from the repository root with Python 3.10 or later.

```bash
cd lessons/25-same-event-two-venues
python3 capture.py --samples 5 --interval 30
python3 compare.py
```

`capture.py` reads public market data and prints the capture directory.
`compare.py` reads the newest local capture. It prints the rule
texts side by side, both books' best bids and asks, both purchase costs, and
the hold times. This command replays the published window from its original cache.

```bash
python3 compare.py data/20261130T100826297389Z --summary
```

Each run gets a separate directory under `data/`, ignored by Git. Only a
local copy can replay that exact window. A fresh checkout can read whichever
of the listed markets still trade. Closed or missing pairs are reported.

## What it does

1. Starts from seven hand-picked pairs. Each entry identifies one Gamma
   market, the Polymarket outcome that means Yes here, and one Kalshi ticker.
   For Tampa Bay that outcome is **Buccaneers**, the second token. The other
   token means Carolina. The names and the rule review travel with the
   capture. [Pair list](pairs.json)
2. Reads Polymarket's descriptions and token IDs, and Kalshi's event rules,
   full contract links and fees. It also checks Gamma for clarifications.
   Discovery used Gamma events (PF-18). Regular captures go straight to the
   chosen markets (PF-14, PF-97, PF-101).
3. Requests all Polymarket books together and then all Kalshi books together
   (PF-14, PF-98). Each sample saves both responses, both UTC request
   windows, and the Polymarket book hashes and change times. Kalshi supplies
   no book time. A sample spanning over ten seconds is excluded. The two
   Polymarket outcome timestamps must also agree. These are off-chain reads.
4. Prices two purchases for **100 shares on each venue**. **A** buys
   Polymarket Yes and Kalshi No. **B** buys Polymarket No and Kalshi Yes.
   At the best asks it takes the quantity available on both venues, up to
   100 units. It shows that quantity and the average cost after fees for
   that size, provided it meets the order minimum. Separately, it walks
   both books for 100 units. Each cost is in dollars per matched unit.
   A missing ask or insufficient depth leaves that direction unpriced.
5. Uses integer millionths for prices, sizes and money. It charges each
   venue's taker fee on the prices paid. The model rounds the Polymarket
   fee down and applies Kalshi's direct-member balance rounding (PF-16, PF-99).
   An unknown fee schedule leaves the pair unpriced. If a fill cannot be
   priced in whole millionths of a dollar, the report skips the quote
   that needs that fill and keeps the other quotes and reads.
   Each price level used counts as one fill. The fee accumulator starts
   empty for each Kalshi order. The comparison values one pUSD at one US
   dollar and assumes no account rebates.

Protocol sources and check dates are in
[docs/protocol-facts.md](../../docs/protocol-facts.md).

## Observed on November 30, 2026 (UTC)

All seven pairs were open in the metadata read from 10:08:14.294 to
10:08:26.297. Gamma returned zero clarifications for the market IDs and
their event IDs in separate reads from 10:08:26.306 to 10:08:27.763.

The first book read ran from 10:08:27.763 to 10:08:29.040. All quotes
below are dollars per share. A slash separates bid and ask. Every Polymarket
book reported a five-share minimum. The last two columns include depth and
fees for the full 100 units.

| Question | Poly Yes | Poly No | Kalshi Yes | Kalshi No | A cost | B cost |
|---|---:|---:|---:|---:|---:|---:|
| Espanyol wins | .46/.47 | .53/.54 | .46/.47 | .53/.54 | 1.048101 | 1.039857 |
| Tampa Bay wins | .63/.64 | .36/.37 | .63/.64 | .36/.37 | 1.037837 | 1.037783 |
| NYC high near 61°F | .62/.66 | .34/.38 | .14/.15 | .85/.86 | 1.5597976 | .6845172 |
| Dallas high 60–61°F | .38/.41 | .59/.62 | .32/.33 | .67/.68 | 1.1126709 | .988606 |
| Fed cuts 25 bp | .001/.002 | .998/.999 | —/.01 | .99/— | — | 1.0097029 |
| Boston wins the NBA title | .08/.09 | .91/.92 | .07/.08 | .92/.93 | 1.028652 | 1.008832 |
| Vance wins the presidency | .092/.093 | .907/.908 | .096/.098 | .902/.904 | 1.0072925 | 1.0163648 |

**Movement over the window.** The five paired reads ran from 10:08:27.763
to 10:10:34.581 UTC. Each took between 1.257 and 1.524 seconds. The Fed's
Kalshi No had no ask on any read, so 13 of 14 directions could be priced
each time. Of the 65 quotes for 100 units, nine cost less than $1 per unit.
New York B accounted for five and Dallas B for four.

| Question whose cost moved | A minimum–maximum | B minimum–maximum | B first → last |
|---|---:|---:|---:|
| NYC high | 1.5597976–1.5597976 | .5623328–.6845172 | .6845172 → .5708023 |
| Dallas high | 1.1126709–1.1176794 | .988606–1.0044948 | .988606 → 1.0044948 |

![Over five reads, New York B cost less than $1 per unit five times and Dallas B four times. Dallas B would pay zero if Love Field reported 60°F and Dallas/Fort Worth reported 62°F.](figures/weather-costs.svg)

The priced directions for Espanyol, Tampa Bay, the Fed, Boston and Vance
stayed at their first-read costs.

**Capital held until resolution.** The table uses the end of the first read,
10:08:29.040 UTC on November 30, as the purchase time. Polymarket's column
assumes a prompt, undisputed proposal at the reference time in `pairs.json`
and adds the challenge period (PF-101). For Kalshi it uses expected expiry
plus the published settlement timer (PF-100). The later column is how long
it would take to receive both payouts under those assumptions. Durations are
rounded down to minutes.

| Question | Polymarket | Kalshi | Later payout |
|---|---:|---:|---:|
| Espanyol | 12h 6m | 12h 51m | 12h 51m |
| Tampa Bay | 18h 21m | 18h 7m | 18h 21m |
| NYC high | 20h 51m | 1d 9h 56m | 1d 9h 56m |
| Dallas high | 20h 6m | 1d 9h 56m | 1d 9h 56m |
| December Fed | 9d 10h 51m | 9d 9h 1m | 9d 10h 51m |
| Boston | 212d 19h 50m | 243d 3h 56m | 243d 3h 56m |
| Vance | 708d 20h 50m | 783d 4h 56m | 783d 4h 56m |

For Boston the reference is Polymarket's declaration deadline. An early
elimination can release that leg sooner. For Vance the scenario uses a
Polymarket call on election night and Kalshi's expected January 2029
expiry. Both venues have rules that can change those dates.

## Reading the result

At the first read, Vance A cost $0.997 per unit before fees and $1.0072925
after fees. In Dallas, the best asks of $0.62 and $0.33 had seven matched
units. Those seven cost $6.77489 including fees, about $0.96784143 per unit.
Buying 100 across price levels cost $98.86060. If Love Field reports 60°F and
Dallas/Fort Worth reports 62°F, both legs pay zero and the full $98.86060
is lost.

The earlier November 30 run (09:42:06.134–09:50:53.250 UTC) reported Dallas B
below $1 on all 11 accepted reads for 100 units. Its first read showed ten
units at best asks of $0.63 and $0.32. Applying the fee model to those ten
gives $9.675710 in total, or $0.967571 per unit. The earlier raw books were
unavailable for replay. In the new window, the 100-unit cost rose from
$0.988606 to $1.0044948 per unit. The gap had closed by the last read.

The following are the conditions someone calling each pair a hedge would
have to accept. The full market descriptions and the date and time cutoffs
print together on replay.

| Pair | What would have to hold |
|---|---|
| Espanyol | The league result must stand within both deadlines. A regulation draw loses for Espanyol on both. A kickoff after 3 pm but before 11:59 pm ET on Dec 2 can still count on Polymarket. Kalshi's 48-hour window has ended and it can pay fair value. [Kalshi soccer terms](https://assets.kalshi.com/contract_terms/SOCCERGAMEWIN.pdf) |
| Tampa Bay | Both must have the ordinary NFL result, including overtime. A tie pays half on each. For a cancellation before kickoff, Polymarket splits in half. Kalshi uses fair value once 48 hours pass. [Kalshi football terms](https://assets.kalshi.com/contract_terms/FOOTBALLGAMEWIN.pdf) |
| NYC high | This is a deliberately loose match. Polymarket takes LaGuardia at 60–61°F and Kalshi takes Central Park at 61–62°F. Even with 60°F at both places, B pays zero. Their missing-data rules also differ. [Kalshi temperature terms](https://assets.kalshi.com/contract_terms/GLOBALTEMPERATURE.pdf) |
| Dallas high | Both say 60–61°F. Love Field's routine observations and The Weather Company's official `CLIDFW` value must land on the same side of the bracket. With missing data Polymarket can settle in its lowest bracket. Kalshi can assign a fair price. [Dallas/Fort Worth daily climate report](https://www.weather.gov/fwd/dfwclimo) |
| December Fed | Both need the same scheduled meeting and rate increment. A 12.5 bp cut rounds up into Polymarket's 25 bp bracket. Kalshi asks for a 25 bp cut on Dec 9. It treats a cancelled meeting as a hold, while Polymarket can wait until the next meeting for a statement. [Kalshi Fed terms](https://assets.kalshi.com/contract_terms/FEDDECISION.pdf) |
| Boston | The NBA must name one champion by June 30, 2027, 11:59 pm ET. A shared Boston/New York title gives Boston the full payout on Polymarket and half on Kalshi. A late title can count on Kalshi after Polymarket has resolved to Other. [Kalshi title terms](https://assets.kalshi.com/contract_terms/TITLE.pdf) |
| Vance | The media call and the first non-acting inauguration must agree. Polymarket accepts AP, Fox and NBC together. Kalshi can accelerate with four of eight named outlets and no contrary call. If the candidate dies, Kalshi's contract allows a price-based or committee payout. [Kalshi presidential terms](https://assets.kalshi.com/contract_terms/PRESPERSON.pdf) |

## What this lesson cannot tell

None of the seven reviews establishes equivalent claims. The dollar
benchmark assumes the two purchased sides sum to one at settlement. The
rules allow totals below one, including zero, and sometimes above one.

The snapshots show displayed orders in two separate reads. Orders can move
before either fill. The public ladders aggregate orders by price, so actual
fill splits and fee rounding are unknown. No order was placed and no payout
or cash withdrawal time was observed. The estimates omit transfers,
financing, collateral conversion and the cost of selling early.

Seven hand-picked pairs over a few minutes cannot establish how long a gap
lasts between reads, how common it is, or which part of a price difference
comes from the wording. Later rule updates and disputes can affect payout.

## Offline checks

Regenerate the figure with `python3 lessons/25-same-event-two-venues/figures.py`.

Run the tests from the repository root.

```bash
python3 -m unittest discover -s lessons/25-same-event-two-venues
```

The tests cover rounded fees on a thin best ask, the same fee exponent
written as `1` and `1.0`, a missing fee schedule followed by a valid pair,
and a fill that leaves the other direction and later reads priced.

With the original cache, this command in the lesson directory identifies
the exact book responses and request windows used above.

```bash
gzip -cd data/20261130T100826297389Z/sample-*.json.gz | sha256sum
```

The SHA-256 is `7624ae79dd69e92398c05606d27b91044c1ec7944cd17d0a45c22c913b55b8f7`.
