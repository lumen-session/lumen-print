#!/bin/bash
# All of this repository's tests: tests/run.sh PREFIX (where it and what it
# needs are installed; see lumen-session/test.sh). Its parts run four at a time.
set -u
PREFIX=$(cd "${1:?usage: tests/run.sh PREFIX}" && pwd)
HERE=$(cd "$(dirname "$0")" && pwd)
export LUMEN_PREFIX=$PREFIX PYTHONPATH=$PREFIX/share/lumen-wm
cd "$HERE/.."
OUT=$(mktemp -d)
trap 'rm -rf "$OUT"' EXIT
n=0 fail=0
t() {
    [ "$n" -lt 4 ] || wait -n
    n=$((n + 1))
    { echo "== $*"; timeout 300 "$@" || { echo "FAILED: $*"; touch "$OUT/failed"; }; } >"$OUT/$n" 2>&1 &
}
cups() { t tests/print/cups.sh python3 -B -W ignore::ResourceWarning -W ignore::DeprecationWarning "$@"; }
cups tests/print/printers_test.py Adding
cups tests/print/printers_test.py Finding
cups tests/print/printers_test.py Printing
cups tests/print/printers_test.py Choosing Server Words
cups tests/print/journey_test.py "$PREFIX/bin/lumen-print" First Server
cups tests/print/journey_test.py "$PREFIX/bin/lumen-print" Trouble
t python3 -B tests/print/art_test.py
t tests/print/run.sh "$PREFIX"
wait
for i in $(seq "$n"); do cat "$OUT/$i"; done
[ -e "$OUT/failed" ] && fail=1
exit $fail
