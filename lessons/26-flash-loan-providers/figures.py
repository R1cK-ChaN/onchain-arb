import argparse
import json
from pathlib import Path


# README.md, "Observed on a fork of block 26527187", funding comparison.
BLOCK = 26_527_187
GAS_USED = (
    (("Own WETH",), 135_849),
    (("Uniswap V2", "flash swap"), 162_544),
    (("Balancer V2 Vault",), 192_151),
    (("Aave V3 Core",), 266_341),
)
AAVE_FEE_WEI = 2_205_851_964_688_411


def weth(wei):
    whole, fraction = divmod(wei, 10**18)
    return f"{whole}.{fraction:018d}".rstrip("0").rstrip(".")


AAVE_FEE_WETH = weth(AAVE_FEE_WEI)


def funding_costs(report=None):
    if report is None:
        report = {
            "block_number": BLOCK,
            "routes": {" ".join(label): {"gas": gas, "fee_wei": 0} for label, gas in GAS_USED},
        }
        report["routes"]["Aave V3 Core"]["fee_wei"] = AAVE_FEE_WEI

    block, routes = report["block_number"], report["routes"]
    labels = {" ".join(label): label for label, _ in GAS_USED}
    if type(block) is not int or set(routes) != set(labels):
        raise ValueError("expected a block number and four funding routes")
    for row in routes.values():
        if any(type(row[key]) is not int or row[key] < 0 for key in ("gas", "fee_wei")):
            raise ValueError("gas and fee must be nonnegative integers")

    order = sorted(labels, key=lambda name: routes[name]["gas"])
    title = "Gas per funding route"
    desc = "The bars show gas per round trip in ascending order."
    if order == list(labels) and len({row["gas"] for row in routes.values()}) == len(order):
        title = "Aave used the most gas"
        desc = ("The self-funded route used the least gas, followed by the Uniswap V2 flash swap, "
                "Balancer V2 Vault and Aave V3 Core.")
    fees = {name: weth(routes[name]["fee_wei"]) for name in order if routes[name]["fee_wei"]}
    if set(fees) == {"Aave V3 Core"}:
        desc += " Only Aave charged an extra lender fee."
        caption = ["Only Aave charged an extra lender fee of", f"{fees['Aave V3 Core']} WETH."]
    elif fees:
        caption = ["Extra lender fees in WETH"] + [f"{name}: {amount}" for name, amount in fees.items()]
    else:
        caption = ["All four routes had zero extra lender fee."]

    height = max(317, 277 + 20 * len(caption))
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="{height}" viewBox="0 0 360 {height}"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="15">
  <title id="title">{title}</title>
  <desc id="desc">{desc}</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
  </style>
  <text x="12" y="26" font-size="21" font-weight="bold">{title}</text>
  <text x="12" y="49">Same round trip on a fork of block {block}</text>
  <text x="12" y="79" font-weight="bold">Funding source</text>
  <path d="M140 87V220H308" fill="none" stroke="currentColor"/>"""]

    max_gas = routes[order[-1]]["gas"]
    scale = max(1, (max_gas + 299_999) // 300_000) * 300_000
    for index, name in enumerate(order):
        label_lines, gas = labels[name], routes[name]["gas"]
        center = 101 + index * 34
        label_y = center + 5 - (len(label_lines) - 1) * 8
        for line_number, line in enumerate(label_lines):
            parts.append(f'  <text x="12" y="{label_y + 16 * line_number}">{line}</text>')
        width = 168 * gas / scale
        parts.append(f'  <rect x="140" y="{center - 5}" width="{width:.2f}" height="10" fill="#168579"/>')
        parts.append(f'  <text x="{146 + width:.2f}" y="{center + 5}">{gas:,}</text>')

    for tick in range(4):
        x = 140 + 168 * tick // 3
        label = f"{tick * scale // 3_000}k" if tick else "0"
        parts.append(f'  <path d="M{x} 220v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x}" y="242" text-anchor="middle">{label}</text>')
    parts.append('  <text x="224" y="264" text-anchor="middle">Gas per round trip</text>')
    for index, line in enumerate(caption):
        parts.append(f'  <text x="12" y="{289 + 20 * index}">{line}</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    lesson = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description="Draw the four routes' funding costs.")
    parser.add_argument("--offline", action="store_true", help="draw the measured rows from a saved report")
    parser.add_argument("--report", type=Path, help="measured rows (default: data/measurement.json)")
    parser.add_argument("--output", type=Path, help="destination SVG file")
    args = parser.parse_args()
    if args.report and not args.offline:
        parser.error("--report requires --offline")
    if args.offline:
        report_file = args.report or lesson / "data" / "measurement.json"
        report = json.loads(report_file.read_bytes())
        output = args.output or lesson / "data" / "funding-costs.svg"
    else:
        report = None
        output = args.output or lesson / "figures" / "funding-costs.svg"
    svg = funding_costs(report)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(svg.encode("utf-8"))
