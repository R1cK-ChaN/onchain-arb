from pathlib import Path


# README.md, "Observed": UTC windows, clock slots and wins by bidder in 2026.
WINDOWS = (
    ("Jan 18, full day", 1_440, {"Selini": 636, "Wintermute": 592, "Kairos": 32, "Unattributed": 5}),
    ("Mar 1, 00:00–02:00", 120, {"Selini": 11, "Wintermute": 9, "Kairos": 100}),
    ("Sep 22, full day", 1_440, {"Kairos": 268}),
    ("Nov 30, 00:00–09:00", 540, {}),
)
COLORS = {
    "Selini": "#168579",
    "Wintermute": "#a56a2a",
    "Kairos": "#7f6cb5",
    "Unattributed": "#718296",
}


def clock_slot_winners():
    title = "Bidders’ share of all clock slots"
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="368" viewBox="0 0 360 368"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="15">
  <title id="title">{title}</title>
  <desc id="desc">Each bar spans all express lane clock slots in its 2026 UTC window. Selini and Wintermute won 1,228 of 1,440 slots on January 18. Kairos won 100 of 120 slots from 00:00 to 02:00 on March 1 and 268 of 1,440 slots on September 22. The retired contract recorded no wins in 540 slots from 00:00 to 09:00 on November 30.</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
  </style>
  <text x="16" y="26" font-size="21" font-weight="bold">{title}</text>"""]

    legend = (("Selini", 16, 43), ("Wintermute", 140, 43), ("Kairos", 258, 43), ("Unattributed", 16, 66))
    for bidder, x, y in legend:
        parts.append(f'  <rect x="{x}" y="{y}" width="14" height="12" fill="{COLORS[bidder]}"/>')
        parts.append(f'  <text x="{x + 20}" y="{y + 12}">{bidder}</text>')
    parts.append("""  <rect x="140" y="66" width="14" height="12" fill="none" stroke="currentColor"/>
  <text x="160" y="78">No winner</text>
  <text x="16" y="108" font-weight="bold">2026 UTC window</text>
  <text x="344" y="108" text-anchor="end" font-weight="bold">Wins / slots</text>""")

    left, width = 16, 328
    for row, (window, slots, winners) in enumerate(WINDOWS):
        y = 133 + row * 44
        parts.append(f'  <text x="{left}" y="{y}">{window}</text>')
        parts.append(f'  <text x="344" y="{y}" text-anchor="end">{sum(winners.values()):,} / {slots:,}</text>')
        start = 0
        for bidder, wins in winners.items():
            x = left + width * start / slots
            bar_width = width * wins / slots
            parts.append(f'  <rect x="{x:.3f}" y="{y + 6}" width="{bar_width:.3f}" height="14" fill="{COLORS[bidder]}"/>')
            start += wins
        parts.append(f'  <rect x="{left}" y="{y + 6}" width="{width}" height="14" fill="none" stroke="currentColor"/>')

    parts.append('  <path d="M16 296H344" stroke="currentColor"/>')
    for tick in (0, 25, 50, 75, 100):
        x = left + width * tick // 100
        parts.append(f'  <path d="M{x} 296v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x}" y="318" text-anchor="middle">{tick}</text>')
    parts.append("""  <text x="180" y="338" text-anchor="middle">Share of all clock slots (%)</text>
  <text x="16" y="361">November shows clock ticks after retirement.</text>
</svg>""")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "clock-slot-winners.svg").write_bytes(clock_slot_winners().encode("utf-8"))
