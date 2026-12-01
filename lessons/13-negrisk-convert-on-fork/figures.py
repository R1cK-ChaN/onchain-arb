"""Show where the five YES shares came from in each fork run."""

import argparse
import json
from pathlib import Path


# README.md, "Observed at Polygon block 98218571". The cuts and rises are
# in basis points. The run columns are NOs converted, pUSD split and pUSD returned.
BLOCK = 98_218_571
OUTCOMES = ("Cut ≥50", "Cut 25", "No change", "Rise 25", "Rise ≥50")
RUNS = ((1, 1, 0), (2, 2, 1))
UNIT = 1_000_000


def measured_figure(candidate, fork):
    """Join the selected questions with the balances checked in the fork traces."""
    for field in ("block", "blockHash", "eventId", "questionCount"):
        if candidate[field] != fork[field]:
            raise ValueError(f"Fork and Gamma inputs disagree on {field}")
    if candidate["block"] != BLOCK or candidate["eventId"] != "770450":
        raise ValueError("The figure describes event 770450 at Polygon block 98218571")
    if candidate["questionCount"] != len(OUTCOMES):
        raise ValueError("Expected five Fed decisions")

    questions = [q["question"].lower() for q in candidate["questions"]]
    decision_phrases = (
        "decrease interest rates by 50+ bps", "decrease interest rates by 25 bps",
        "no change in fed interest rates",
        "increase interest rates by 25 bps", "increase interest rates by 50+ bps",
    )
    if len(questions) != len(OUTCOMES):
        raise ValueError("Missing Fed question")
    for text, label, phrase in zip(questions, OUTCOMES, decision_phrases):
        if phrase not in text:
            raise ValueError(f"Gamma question differs from {label!r}: {text}")

    runs = []
    for run in fork["runs"]:
        if run["finalYes"] != [UNIT] * len(questions) or run["finalNo"] != [0] * len(questions):
            raise ValueError("The fork balances differ from the one-YES-per-outcome basket")
        split, split_remainder = divmod(run["splitPusd"], UNIT)
        returned, returned_remainder = divmod(run["returnedPusd"], UNIT)
        if split_remainder or returned_remainder:
            raise ValueError("The pUSD amounts in the figure must be whole units")
        runs.append((run["splitCount"], split, returned))
    if tuple(runs) != RUNS:
        raise ValueError(f"The observed conversion counts or pUSD amounts differ: {runs}")
    return render(block=candidate["block"], runs=runs)


def render(block=BLOCK, runs=RUNS):
    marks = []
    for index, outcome in enumerate(OUTCOMES):
        level = 158 + index * 24
        marks.append(f'  <text x="16" y="{level + 5}">{outcome}</text>')
    for column, (converted, split, returned) in enumerate(runs):
        center = 206 + column * 72
        marks.append(f'  <text x="{center}" y="134" text-anchor="middle">{converted}</text>')
        for index in range(len(OUTCOMES)):
            origin = "split" if index < split else "conversion"
            marks.append(f'  <use href="#{origin}" x="{center}" y="{158 + index * 24}"/>')
        marks.append(f'  <text x="{center}" y="289" text-anchor="middle">{split}</text>')
        marks.append(f'  <text x="{center}" y="313" text-anchor="middle">{returned}</text>')

    share_marks = "\n".join(marks)
    title = "Two routes to five YES shares"
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="400" height="405" viewBox="0 0 320 324"
     role="img" aria-labelledby="title desc" font-family="system-ui, sans-serif" font-size="14"
     color="#1e2c23" fill="currentColor">
  <title id="title">{title}</title>
  <desc id="desc">Both runs ended with one YES share per outcome. Converting one NO supplied four YES shares and returned no pUSD. Converting two NOs supplied three YES shares and returned one pUSD.</desc>
  <style>
    @media (prefers-color-scheme: dark) {{ svg {{ color: #f0f1e6; }} .paper {{ fill: #161d19; }} }}
  </style>
  <defs>
    <rect id="split" x="-6" y="-6" width="12" height="12" fill="#307da2"/>
    <circle id="conversion" r="6" fill="none" stroke="#ae702d" stroke-width="3"/>
  </defs>
  <rect class="paper" width="320" height="324" fill="#f8f7f1"/>
  <text x="16" y="26" font-size="19" font-weight="bold">{title}</text>
  <text x="16" y="48">Polygon fork at block {block}</text>
  <text x="16" y="72">Each mark is 1 YES share.</text>
  <use href="#split" x="22" y="91"/><text x="36" y="96">Kept from split</text>
  <use href="#conversion" x="161" y="91"/><text x="175" y="96">From conversion</text>
  <text x="242" y="116" text-anchor="middle">NO shares converted</text>
  <text x="16" y="134" font-weight="bold">Fed decision (bps)</text>
  <path d="M16 141H304 M16 269H304" stroke="currentColor"/>
{share_marks}
  <text x="16" y="289">pUSD split</text>
  <text x="16" y="313">pUSD returned</text>
</svg>
'''


if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="check the SVG against the replayed evidence")
    parser.add_argument("--candidate", type=Path, help="Gamma candidate JSON produced by pick_event.py")
    parser.add_argument("--fork-result", type=Path, help="measurement JSON produced by fork_run.py")
    parser.add_argument("--output", type=Path, help="destination SVG")
    args = parser.parse_args()
    if args.offline:
        if not args.candidate or not args.fork_result:
            parser.error("--offline needs --candidate and --fork-result")
        result = measured_figure(json.loads(args.candidate.read_bytes()), json.loads(args.fork_result.read_bytes()))
        output = args.output or root / "data" / "yes-basket.svg"
    else:
        if args.candidate or args.fork_result:
            parser.error("use --offline to render from the candidate and fork evidence")
        result = render()
        output = args.output or root / "figures" / "yes-basket.svg"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(result.encode("utf-8"))
