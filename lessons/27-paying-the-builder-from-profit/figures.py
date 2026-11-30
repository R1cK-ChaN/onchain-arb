from pathlib import Path


# README.md, "Observed on a fork of block 26499325". For each ordering of
# this local block, the table gives WETH kept and the ETH remainder in wei.
LOCAL_BLOCK = 26_499_332
GROSS_PROFIT_WETH = "0.325845573456188517"
ORDERS = (
    ("Bob 0%, then Alice 25%", 325_845_573_456_188_517, 0),
    ("Alice 25%, then Bob 75%", 244_384_180_092_141_388, 81_461_393_364_047_129),
    ("Bob 75%, then Alice 25%", 81_461_393_364_047_130, 244_384_180_092_141_387),
)


def profit_split():
    title = "Who gets the round-trip profit?"
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="304" viewBox="0 0 360 304"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="15">
  <title id="title">{title}</title>
  <desc id="desc">Both searchers set a zero profit floor. Only the first earns a profit. Its bid determines the share paid directly to the fee recipient, in addition to priority fees.</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
    .paid {{ fill: #168579; }}
    .kept {{ fill: none; stroke: #6e7f91; stroke-width: 1.5; }}
  </style>
  <text x="12" y="26" font-size="21" font-weight="bold">{title}</text>
  <text x="12" y="49">Local block {LOCAL_BLOCK:,}, zero profit floor</text>
  <rect x="12" y="68" width="16" height="11" class="paid"/>
  <text x="35" y="79">Direct payment (ETH)</text>
  <rect x="204" y="68" width="16" height="11" class="kept"/>
  <text x="227" y="79">Kept (WETH)</text>"""]

    left, width = 16, 328
    for index, (order, kept, paid) in enumerate(ORDERS):
        top = 111 + 47 * index
        paid_width = width * paid / (kept + paid)
        parts.append(f'  <text x="{left}" y="{top - 6}">{order}</text>')
        parts.append(f'  <rect x="{left}" y="{top}" width="{paid_width:.2f}" height="13" class="paid"/>')
        parts.append(f'  <rect x="{left + paid_width:.2f}" y="{top}" width="{width - paid_width:.2f}" height="13" class="kept"/>')

    parts.append(f'  <path d="M{left} 231h{width}" stroke="currentColor"/>')
    for tick in (0, 25, 50, 75, 100):
        x = left + width * tick // 100
        parts.append(f'  <path d="M{x} 231v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x}" y="253" text-anchor="middle">{tick}</text>')
    parts.append('  <text x="180" y="276" text-anchor="middle">Share of gross profit before gas (%)</text>')
    parts.append(f'  <text x="180" y="297" text-anchor="middle">Gross profit {GROSS_PROFIT_WETH} WETH</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "profit-split.svg").write_bytes(profit_split().encode("utf-8"))
