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
python3 capture.py --samples 12 --interval 45
python3 compare.py
```

`capture.py` reads public market data and prints the capture directory.
`compare.py` reads the newest local capture. It prints the rule
texts side by side, both books' best bids and asks, both purchase costs, and
the hold times. This command replays the published window from its original cache.

```bash
python3 compare.py data/20261130T094206125457Z --summary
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
   The report first shows the best asks with both fees and the size
   available there. It then walks the asks in price order until both legs
   have 100. All reported costs are dollars per matched unit. A missing ask
   or insufficient total depth leaves just that direction unpriced.
5. Uses integer millionths for prices, sizes and money. It charges each
   venue's taker fee on the prices paid, including the Polymarket rounding
   convention and Kalshi's direct-member balance rounding (PF-16, PF-99).
   Each price level used counts as one fill. The fee accumulator starts
   empty for each Kalshi order. The comparison values one pUSD at one US
   dollar and assumes no account rebates.

Protocol sources and check dates are in
[docs/protocol-facts.md](../../docs/protocol-facts.md).

## Observed on November 30, 2026 (UTC)

All seven pairs were open in the metadata read from 09:41:53 to 09:42:06.
Gamma returned zero clarifications for the seven market IDs and their
event IDs in separate reads from 09:43:32 to 09:43:59.

The first book read ran from 09:42:06.134 to 09:42:07.829. All quotes
below are dollars per share. A slash separates bid and ask. Every Polymarket
book reported a five-share minimum. The last two columns include depth and
fees for the full 100 units.

| Question | Poly Yes | Poly No | Kalshi Yes | Kalshi No | A cost | B cost |
|---|---:|---:|---:|---:|---:|---:|
| Espanyol wins | .46/.47 | .53/.54 | .46/.47 | .53/.54 | 1.048101 | 1.039857 |
| Tampa Bay wins | .63/.64 | .36/.37 | .63/.64 | .36/.37 | 1.037837 | 1.037783 |
| NYC high near 61°F | .61/.64 | .36/.39 | .13/.14 | .86/.87 | 1.5455984 | .5622802 |
| Dallas high 60–61°F | .37/.41 | .59/.63 | .31/.32 | .68/.69 | 1.120114 | .9861767 |
| Fed cuts 25 bp | .001/.002 | .998/.999 | —/.01 | .99/— | — | 1.0097029 |
| Boston wins the NBA title | .08/.09 | .91/.92 | .07/.08 | .92/.93 | 1.028652 | 1.008832 |
| Vance wins the presidency | .092/.093 | .907/.908 | .096/.098 | .902/.904 | 1.0072925 | 1.0163648 |

**Movement over the window.** The 12 reads ran from 09:42:06.134 to
09:50:53.250 UTC. The third read took 15.049 seconds across venues
and was excluded. The other 11 gave 143 priced directions. The Fed's
Kalshi No had no ask on any of them. New York B and Dallas B each cost
less than $1 on every included read, accounting for all 22 sub-dollar totals.

| Question whose cost moved | A minimum–maximum | B minimum–maximum | B first → last |
|---|---:|---:|---:|
| Espanyol | 1.039843–1.048101 | 1.039857–1.039857 | 1.039857 → 1.039857 |
| NYC high | 1.5425994–1.5458824 | .5582713–.5629187 | .5622802 → .5626750 |
| Dallas high | 1.1155360–1.1254539 | .9851527–.9911847 | .9861767 → .9911847 |

![New York B and Dallas B cost less than $1 on all 11 included reads. Dallas B would pay zero if Love Field reported 60°F and Dallas/Fort Worth reported 62°F.](figures/weather-costs.svg)

The priced directions for Tampa Bay, the Fed, Boston and Vance stayed
at their first-read costs. Dallas B finished 0.88 cents below $1, down
from 1.38 cents below at the first read. An earlier six-pair run also saw
NYC B below $1 on all 16 reads from 09:32:27 to 09:48:10 UTC
($0.5578174–$0.5717827). The two windows overlap.

**Capital held until resolution.** The table uses the end of the first read,
09:42:07.829 UTC on November 30, as the purchase time. Polymarket's column
assumes a prompt, undisputed proposal at the reference time in `pairs.json`
and adds the challenge period (PF-101). For Kalshi it uses expected expiry
plus the published settlement timer (PF-100). The later column is how long
it would take to receive both payouts under those assumptions. Durations are
rounded down to minutes.

| Question | Polymarket | Kalshi | Later payout |
|---|---:|---:|---:|
| Espanyol | 12h 32m | 13h 17m | 13h 17m |
| Tampa Bay | 18h 47m | 18h 33m | 18h 47m |
| NYC high | 21h 17m | 1d 10h 22m | 1d 10h 22m |
| Dallas high | 20h 32m | 1d 10h 22m | 1d 10h 22m |
| December Fed | 9d 11h 17m | 9d 9h 27m | 9d 11h 17m |
| Boston | 212d 20h 16m | 243d 4h 22m | 243d 4h 22m |
| Vance | 708d 21h 16m | 783d 5h 22m | 783d 5h 22m |

For Boston the reference is Polymarket's declaration deadline. An early
elimination can release that leg sooner. For Vance the scenario uses a
Polymarket call on election night and Kalshi's expected January 2029
expiry. Both venues have rules that can change those dates.

## Reading the result

At the first read, Vance A cost $0.997 before fees. The two fees added
$0.0102925 per unit. In Dallas, B looked cheaper at the best asks even
after fees ($0.967563), but only ten units were available at those prices.
Buying 100 cost $98.61767 in total. If both contracts pay out as in the
Dallas example, the entire $98.61767 is lost.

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

The tests use invented books, including a team in the second outcome slot,
an empty bid ladder, a thin best ask and a fractional Kalshi fill.

With the original cache, this command in the lesson directory identifies
the exact book responses and request windows used above.

```bash
gzip -cd data/20261130T094206125457Z/sample-*.json.gz | sha256sum
```

The SHA-256 is `71581db29a2f811cb6e44e3abe8312a6c54edf952764c7c5f087de02a0d957fb`.
