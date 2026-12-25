#!/bin/bash
# All of this repository's tests: tests/run.sh PREFIX (where it and what it
# needs are installed; see lumen-session/test.sh).
set -u
PREFIX=$(cd "${1:?usage: tests/run.sh PREFIX}" && pwd)
HERE=$(cd "$(dirname "$0")" && pwd)
export LUMEN_PREFIX=$PREFIX PYTHONPATH=$PREFIX/share/lumen-wm
cd "$HERE/.."
fail=0
t() { echo "== $*"; timeout 900 "$@" || { echo "FAILED: $*"; fail=1; }; }
t tests/print/cups.sh python3 -B -W ignore::ResourceWarning tests/print/printers_test.py
t tests/print/run.sh "$PREFIX"
exit $fail
