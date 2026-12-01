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

`capture.py` prints its directory under the Git-ignored `data/`. It saves
the pair list, sample count and interval in `run.json`. Under `raw/`, each
provider and request has a journal and the original response bytes for
each attempt. The journal records the method, URL, POST parameters, UTC
times, attempt number, HTTP status, `Retry-After` and response SHA-256.
To resume, pass the same directory with `--directory`. The request times
are preserved across retries and restarts.

`compare.py` reads the newest local capture. It prints the rules, best
bids and asks, purchase costs and hold estimates. It lists closed or
missing markets. Pass a capture directory to select another run.
To query the published historical windows, give `history.py` that capture
directory and a separate directory under `data/` for the history replies.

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
   no book time. A sample spanning over ten seconds is excluded. Pricing
   requires two distinct Polymarket token IDs. Each book must have a hash
   and a change timestamp, and the two timestamps must match. These are
   off-chain reads.
4. Prices two purchases for **100 shares on each venue**. **A** buys
   Polymarket Yes and Kalshi No. **B** buys Polymarket No and Kalshi Yes.
   At the best asks it caps the smaller displayed size at 100 units, then
   rounds down to Kalshi's contract increment (PF-248). If that quantity
   meets the order minimum, it reports the size and its average cost after fees.
   Separately, it walks both books for 100 units. Each cost is in dollars
   per matched unit. The 100-unit quote requires enough depth on both venues.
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

All seven pairs were open in the metadata read from 12:00:08.565 to
12:00:21.602. Gamma returned zero clarifications for the market IDs and
their event IDs in separate reads from 12:00:21.611 to 12:00:25.174.

The first book read ran from 12:00:25.174 to 12:00:26.548. A slash
separates a venue's bid and ask in dollars per share or contract. Every
Polymarket book reported a five-share minimum. The last two columns show
dollars per matched unit when buying 100 on each venue, including depth and fees.

| Question | Poly Yes | Poly No | Kalshi Yes | Kalshi No | A cost | B cost |
|---|---:|---:|---:|---:|---:|---:|
| Espanyol wins | .46/.47 | .53/.54 | .46/.47 | .53/.54 | 1.039843 | 1.039857 |
| Tampa Bay wins | .63/.64 | .36/.37 | .63/.64 | .36/.37 | 1.037837 | 1.037783 |
| NYC high near 61°F | .58/.64 | .36/.42 | .13/.14 | .86/.87 | 1.5402047 | .581047 |
| Dallas high 60–61°F | .42/.47 | .53/.58 | .38/.40 | .60/.62 | 1.1310122 | 1.028594 |
| Fed cuts 25 bp | .001/.002 | .998/.999 | —/.01 | .99/— | — | 1.0097029 |
| Boston wins the NBA title | .08/.09 | .91/.92 | .07/.08 | .92/.93 | 1.028652 | 1.008832 |
| Vance wins the presidency | .092/.093 | .907/.908 | .096/.098 | .902/.904 | 1.0072925 | 1.0163648 |

**Movement over the window.** The five paired reads ran from 12:00:25.174
to 12:02:32.414 UTC. Each took between 1.230 and 1.621 seconds. The Fed's
Kalshi No had no ask on any read, so 13 of 14 directions could be priced
each time. Five of the 65 quotes for 100 units cost less than $1 per unit.
All five were New York B.

| Question whose cost moved | A minimum–maximum | B minimum–maximum | B first → last |
|---|---:|---:|---:|
| NYC high | 1.5396864–1.5565789 | .581047–.6002562 | .581047 → .599114 |
| Dallas high | 1.127039–1.1310122 | 1.02819–1.028594 | 1.028594 → 1.02819 |

![On the first read, buying 100 matched units in direction B across both books cost $0.581047 per unit in NYC and $1.028594 in Dallas, including fees. Dallas B would pay zero if Love Field reported 60°F and Dallas/Fort Worth reported 62°F.](figures/weather-costs.svg)

The priced directions for Espanyol, Tampa Bay, the Fed, Boston and Vance
stayed at their first-read costs.

**Capital held until resolution.** The table uses the end of the first read,
12:00:26.548 UTC on November 30, as the purchase time. Polymarket's column
assumes a prompt, undisputed proposal at the reference time in `pairs.json`
and adds the challenge period (PF-101). For Kalshi it uses expected expiry
plus the published settlement timer (PF-100). The later column is how long
it would take to receive both payouts under those assumptions. Durations are
rounded down to minutes.

| Question | Polymarket | Kalshi (expected expiry) | Later payout |
|---|---:|---:|---:|
| Espanyol | 10h 14m | 10h 59m | 10h 59m |
| Tampa Bay | 16h 29m | 16h 15m | 16h 29m |
| NYC high | 18h 59m | 1d 8h 4m | 1d 8h 4m |
| Dallas high | 18h 14m | 1d 8h 4m | 1d 8h 4m |
| December Fed | 9d 8h 59m | 9d 7h 9m | 9d 8h 59m |
| Boston | 212d 17h 58m | 243d 2h 4m | 243d 2h 4m |
| Vance | 708d 18h 58m | 783d 3h 4m | 783d 3h 4m |

Both Kalshi weather markets showed the same timing conflict (PF-100).
The table uses their expected expiry of December 1 at 20:00 UTC (3 pm ET).
Their written rule uses the first 7 or 8 am ET after the data release, or
one week after November 30, whichever comes first. If the report qualifies
the next morning and the result is determined then without dispute, the
300-second timer gives a payout at 12:05 or 13:05 UTC on December 1.
The corresponding holds are 1d 0h 4m or 1d 1h 4m for either city. The
capture did not observe the report release or either payout.

For Boston the reference is Polymarket's declaration deadline. An early
elimination can release that leg sooner. For Vance the scenario uses a
Polymarket call on election night and Kalshi's expected January 2029
expiry. Both venues have rules that can change those dates.

## Reading the result

At the first read, Vance A cost $0.997 per unit before fees and $1.0072925
after fees. For Dallas B, the $0.58 Polymarket ask and the $0.40 Kalshi
ask summed to $0.98. Kalshi showed only one unit at that price, below
Polymarket's five-share minimum for a matched purchase. Walking the books
for 100 units gave $100.9014 before fees. Adding $0.2436 on Polymarket
and $1.7144 on Kalshi brought the total to $102.8594. If Love Field
reports 60°F and Dallas/Fort Worth reports 62°F, both legs pay zero and
the full $102.8594 is lost.

Earlier November 30 windows reported Dallas B below $1 per unit for a
100-unit purchase on 11 of 11 reads (09:42:06.134–09:50:53.250 UTC) and
four of five (10:08:27.763–10:10:34.581 UTC). Their raw books were
unavailable for replay. In the 12:00–12:02 UTC window, Dallas B was
reported above $1 on all five reads.
The size correction applies only to the best-ask quote.

When both venues give Yes the same payout, either direction pays $1 per
matched unit. The examples below show where the rules agree or diverge.
The full descriptions and deadlines print together on replay.

| Pair | How the settlement rules compare |
|---|---|
| Espanyol | The league result must stand within both deadlines. A regulation draw loses for Espanyol on both. A kickoff after 3 pm but before 11:59 pm ET on Dec 2 can still count on Polymarket. Kalshi's 48-hour window has ended and it can pay fair value. [Kalshi soccer terms](https://assets.kalshi.com/contract_terms/SOCCERGAMEWIN.pdf) |
| Tampa Bay | Both must have the ordinary NFL result, including overtime. A tie pays half on each. For a cancellation before kickoff, Polymarket splits in half. Kalshi uses fair value once 48 hours pass. [Kalshi football terms](https://assets.kalshi.com/contract_terms/FOOTBALLGAMEWIN.pdf) |
| NYC high | This is a deliberately loose match. Polymarket takes LaGuardia at 60–61°F and Kalshi takes Central Park at 61–62°F. Even with 60°F at both places, B pays zero. Their missing-data rules also differ. [Kalshi temperature terms](https://assets.kalshi.com/contract_terms/GLOBALTEMPERATURE.pdf) |
| Dallas high | Both say 60–61°F. Love Field's routine observations and The Weather Company's official `CLIDFW` value must land on the same side of the bracket. With missing data Polymarket can settle in its lowest bracket. Kalshi can assign a fair price. [Dallas/Fort Worth daily climate report](https://www.weather.gov/fwd/dfwclimo) |
| December Fed | Both need the same scheduled meeting and rate increment. A 12.5 bp cut rounds up into Polymarket's 25 bp bracket. Kalshi asks for a 25 bp cut on Dec 9. It treats a cancelled meeting as a hold, while Polymarket can wait until the next meeting for a statement. [Kalshi Fed terms](https://assets.kalshi.com/contract_terms/FEDDECISION.pdf) |
| Boston | A single champion by June 30, 2027, 11:59 pm ET gives the same Boston Yes payout on both venues. If two other teams share the title on time, both Boston Yes claims pay zero and either direction pays $1. If Boston and New York share it, Boston Yes pays $1 on Polymarket and $0.50 on Kalshi. A then pays $1.50 and B pays $0.50 (PF-249). A late title can count on Kalshi after Polymarket has resolved to Other. [Kalshi title terms](https://assets.kalshi.com/contract_terms/TITLE.pdf) |
| Vance | The media call and the first non-acting inauguration must agree. Polymarket accepts AP, Fox and NBC together. Kalshi can accelerate with four of eight named outlets and no contrary call. If the candidate dies, Kalshi's contract allows a price-based or committee payout. [Kalshi presidential terms](https://assets.kalshi.com/contract_terms/PRESPERSON.pdf) |

## What this lesson cannot tell

On 2026-12-01 UTC we found no original book files or request records for
any of the three November 30 windows. We re-read the seven Gamma market IDs
and Kalshi tickers. The opening and closing fields place all seven pairs
inside their trading windows at the published metadata read. Gamma still
listed a five-share minimum for each market and returned zero clarifications
for both searches. Using the published 12:00:26.548 UTC purchase time, the
saved terms and the reference times in `pairs.json` reproduced all 21 hold
estimates and both weather timing scenarios.

We also read the seven market descriptions and all six distinct Kalshi
contract PDFs. The 7 or 8 am ET weather scenarios use the individual
markets' early-close fields (PF-100, PF-496). The December 1 documents
support the rule examples. Their November 30 versions were unavailable.
Polymarket reported No for Espanyol, Tampa Bay and NYC. For Dallas its
resolution record omitted the payout vector, but the CLOB marked Yes as
the winner (PF-95). Kalshi reported No for both sports markets. Its
two weather markets had closed and still had no result.

For the three November 30 windows in time order, Polymarket returned 126,
19 and 28 chart points inside the stated times (PF-94). Kalshi returned
37, 11 and 15 one-minute candles overlapping those windows (PF-497).
In the minute ending at 12:01 UTC the reported Yes bid and ask each had
equal highs and lows for Espanyol, Tampa Bay, NYC, Dallas and Boston.
Those prices and their No complements agree with all 20 Kalshi prices in
those five rows. Fed and Vance had no candle for that minute.

These checks used each venue's own public feeds. Neither history supplies
the two original ladders with sizes. The 65
depth quotes, their ranges and counts below $1, and the two costs plotted
in the figure cannot be read again. The Dallas fee breakdown adds up
using the printed amounts. Its fills, the original request times, any
retries and the Polymarket timestamp and hash checks remain unverified.

None of the seven reviews establishes equivalent claims. The dollar
benchmark assumes the two purchased sides sum to one at settlement. The
rules allow totals below one, including zero, and sometimes above one.

The snapshots show displayed orders in two separate reads. Orders can move
before either fill. The public ladders aggregate orders by price, so actual
fill splits and fee rounding are unknown. No order was placed. Neither
the original capture nor the later checks measured when a trader received
or withdrew cash. The estimates omit transfers,
financing, collateral conversion and the cost of selling early.

Seven hand-picked pairs over a few minutes cannot establish how long a gap
lasts between reads, how common it is, or which part of a price difference
comes from the wording. Later rule updates and disputes can affect payout.

## Offline checks

The figure uses the printed first-read costs. To compare the drawing
with the published SVG, run this from the repository root.

```bash
L=lessons/25-same-event-two-venues
python3 -B "$L/figures.py" --offline | cmp - "$L/figures/weather-costs.svg"
```

Run the tests from the repository root.

```bash
python3 -m unittest discover -s lessons/25-same-event-two-venues
```

The best-ask tests include a 5.1234-share ask, a matched quote for 5.12
units, and a size that falls below the minimum after rounding. Other tests
cover fees, partially priced reads, both Kalshi timing fields in replay,
and the weather figure and its descriptions in both languages.

With the saved evidence installed, run this from the repository root.

```bash
sh lessons/25-same-event-two-venues/data/replay.sh
```

To inspect the outputs separately, run these commands in the lesson directory.

```bash
python3 -B capture.py --offline --directory data/20261201-rerun --output-directory data/rebuilt/books
python3 -B compare.py --offline data/20261201-rerun
python3 -B history.py --offline data/20261201-rerun data/history-20261201
python3 -B audit.py --offline data/20261201-rerun data/history-20261201
```

`data/published.tsv` lists each published value, its comparison and the
evidence used. The published digest of the original five book files was
`970c2fc80e7db668df79f4305af779595fa234f36df0dafdc7ec89b4bbb3b2b7`.
Those files were missing on 2026-12-01.

**Separate sample, 2026-12-01 UTC.** We started with an empty `data/` and
the same seven pairs, five reads, 30-second interval and 100-unit orders.
From 10:40:32.487 to 10:42:37.830 UTC, only the Fed, Boston and Vance
pairs were still open on both venues. The four closed pairs could supply
no new paired books. Across the three open pairs, 23 of 30 direction
quotes could be priced. The Fed had no Kalshi No ask on all five reads.
Vance's two Polymarket timestamps differed on the first read. None of the
23 priced quotes cost less than $1. The capture made 28 requests and
the historical checks made 14. All 42 returned HTTP 200 on the first
attempt. The five paired reads and the pricing and history reports
rebuilt byte for byte offline.
