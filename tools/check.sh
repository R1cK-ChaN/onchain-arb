#!/usr/bin/env bash
set -euo pipefail
shopt -s nullglob

cd -- "$(dirname -- "$0")/.."
export PYTHONDONTWRITEBYTECODE=1

checks=0
failures=0
run() {
    local label=$1
    shift
    printf '\n==> %s\n' "$label"
    checks=$((checks + 1))
    if ! "$@"; then
        printf 'FAILED: %s\n' "$label" >&2
        failures=$((failures + 1))
    fi
}

run "Protocol facts" python3 tools/check_facts.py
run "Markdown links" python3 tools/check_links.py
run "Checker tests" python3 -m unittest discover -s tools -p 'test_*.py'

for lesson in lessons/*/; do
    tests=("$lesson"test_*.py)
    if (( ${#tests[@]} )); then
        run "${lesson%/} Python tests" python3 -m unittest discover -s "${lesson%/}" -p 'test_*.py'
    fi
done

projects=(lessons/*/foundry.toml)
if (( ${#projects[@]} )); then
    forge=$(command -v forge || true)
    if [[ -z $forge ]]; then
        forge="$HOME/.foundry/bin/forge"
    fi
    if [[ ! -x $forge ]]; then
        printf 'Foundry projects require forge on PATH or at ~/.foundry/bin/forge.\n' >&2
        exit 1
    fi
    build_dir=$(mktemp -d)
    trap 'rm -rf -- "$build_dir"' EXIT
    for config in "${projects[@]}"; do
        lesson=${config%/foundry.toml}
        run "$lesson format" "$forge" fmt --check --root "$lesson"
        run "$lesson build" "$forge" build --offline --root "$lesson" \
            --out "$build_dir/$lesson/out" --cache-path "$build_dir/$lesson/cache"
    done
fi

printf '\nSummary: %d checks, %d failed.\n' "$checks" "$failures"
(( failures == 0 ))
