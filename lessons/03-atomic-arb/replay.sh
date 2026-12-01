#!/bin/sh
set -eu
lesson=lessons/03-atomic-arb
data=$lesson/data
differs() {
    printf 'REPLAY DIFFERS: %s\n' "$1"
    exit 1
}
python3 -B "$lesson/measure.py" --offline > "$data/replay.json" || differs "report inputs"
cmp -s "$data/replay.json" "$data/online.json" || differs "report"
python3 -B "$lesson/figures.py" --offline > "$data/replay.svg" || differs "figure inputs"
cmp -s "$data/replay.svg" "$data/online.svg" || differs "figure"
printf 'REPLAY OK\n'
