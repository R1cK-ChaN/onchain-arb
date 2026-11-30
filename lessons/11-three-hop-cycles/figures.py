from pathlib import Path


# README.md, "Observed at block 26527920", three-pool rate ranking and fork outcomes.
BLOCK = 26_527_920
RANKED_CYCLES = 3_088
BEST_PROFIT_RATE_RANK = 422
PREDICTED_GAINERS = 20
LOWER_MEDIAN_RATE_RANK = 727


def rank_position(rank):
    return 24 + (rank - 1) * 312 / (RANKED_CYCLES - 1)


def rate_ranks():
    best = rank_position(BEST_PROFIT_RATE_RANK)
    median = rank_position(LOWER_MEDIAN_RATE_RANK)
    title = "Cycle ranks by zero-size rate"
    fork_result = f"None of the {PREDICTED_GAINERS} gained WETH on the fork."
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="272" viewBox="0 0 360 272"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="15">
  <title id="title">{title}</title>
  <desc id="desc">At block {BLOCK:,}, {RANKED_CYCLES:,} cycles had a zero-size rate above one. The largest tested gross quote ranked {BEST_PROFIT_RATE_RANK} by rate. The lower median rank among the {PREDICTED_GAINERS} quotes above the gas allowance was {LOWER_MEDIAN_RATE_RANK:,}. {fork_result}</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
  </style>
  <text x="12" y="26" font-size="21" font-weight="bold">{title}</text>
  <text x="12" y="49">Three-pool cycles at block {BLOCK:,}</text>
  <text x="12" y="78" font-weight="bold">Rank by zero-size rate (rates above 1)</text>
  <text x="12" y="107">Largest tested gross quote</text>
  <text x="{best:.2f}" y="127" text-anchor="middle" font-weight="bold">{BEST_PROFIT_RATE_RANK}</text>
  <path d="M24 147H336 M24 142v10 M336 142v10" fill="none" stroke="currentColor"/>
  <path d="M{best:.2f} 132V147 M{median:.2f} 147v26" fill="none" stroke="currentColor"/>
  <circle cx="{best:.2f}" cy="147" r="5" fill="#168579"/>
  <rect x="{median - 4.5:.2f}" y="142.5" width="9" height="9" fill="#6e7f91"/>
  <text x="24" y="171">1 (highest)</text>
  <text x="336" y="171" text-anchor="end">{RANKED_CYCLES:,}</text>
  <g text-anchor="middle">
    <text x="{median:.2f}" y="190" font-weight="bold">{LOWER_MEDIAN_RATE_RANK:,}</text>
    <text x="{median:.2f}" y="210">Lower median for the</text>
    <text x="{median:.2f}" y="228">{PREDICTED_GAINERS} screened candidates</text>
  </g>
  <text x="12" y="261">{fork_result}</text>
</svg>
"""


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "rate-ranks.svg").write_bytes(rate_ranks().encode("utf-8"))
