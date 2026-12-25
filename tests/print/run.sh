#!/bin/bash
# The printers' window, on Xvfb and on the fake module of fake/: nothing here reaches CUPS, a printer or the network.
#
#   tests/print/run.sh PREFIX
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
PREFIX=$(cd "${1:-/usr/local}" && pwd)
WORK=$(mktemp -d)
trap 'kill $(jobs -p) 2>/dev/null; wait 2>/dev/null; rm -rf "$WORK"' EXIT
export HOME=$WORK/home XDG_CONFIG_HOME=$WORK/home/.config XDG_RUNTIME_DIR=$WORK NO_AT_BRIDGE=1 GSETTINGS_BACKEND=memory \
  DISPLAY=${DISP:-:97} DBUS_SESSION_BUS_ADDRESS=disabled: CUPS_SERVER=$WORK/no-cups.sock
mkdir -p "$HOME"
n=0 fails=0
ok() { n=$((n + 1)); if [ "$1" = 0 ]; then echo "ok $n - $2"; else fails=$((fails + 1)); echo "not ok $n - $2"; fi; }
until_() { local i; for i in $(seq 60); do "$@" && return 0; sleep 0.1; done; return 1; }
TITLE='^(Impresoras|Printers)$'
opened() { xdotool search --onlyvisible --name "$TITLE" >/dev/null 2>&1; }
closed() { ! opened; }
Xvfb "$DISPLAY" -screen 0 1000x900x24 -nolisten tcp >/dev/null 2>&1 &
until_ xprop -root >/dev/null 2>&1

po=$HERE/../../po/es.po
[ -z "$(msgattrib --untranslated --no-obsolete "$po")$(msgattrib --only-fuzzy --no-obsolete "$po")" ]
ok $? "every message has its Spanish"
xgettext -L Python --from-code=UTF-8 --keyword=_ --keyword=N_ -o "$WORK/print.pot" "$HERE/../../src/"*.py.in &&
  msgcmp "$po" "$WORK/print.pot" 2>"$WORK/po"; ok $? "and none is missing"; cat "$WORK/po" 2>/dev/null
python3 -B -W ignore::DeprecationWarning "$HERE/window_test.py" "$PREFIX/bin/lumen-print" 2>"$WORK/tests"; r=$?
[ $r = 0 ] || cat "$WORK/tests"
ok $r "the window's own tests"
! grep -E 'CRITICAL|Gtk-WARNING' "$WORK/tests"; ok $? "without a complaint from GTK"
for scene in full three printing empty stopped missing; do
  FAKE_PRINT=$scene python3 -B -W ignore::DeprecationWarning "$HERE/fake/run.py" "$PREFIX/bin/lumen-print" 2>"$WORK/err" &
  pid=$!
  until_ opened; ok $? "$scene: the window opens"
  W=$(xdotool search --onlyvisible --name "$TITLE" | head -1)
  sleep 1.5
  import -window "$W" "$WORK/shot.png"
  [ "$(convert "$WORK/shot.png" -format %w info:)" -ge 600 ] && [ "$(convert "$WORK/shot.png" -format %k info:)" -ge 20 ]
  ok $? "$scene: with something drawn in it"
  ! grep -E 'Traceback|Error|CRITICAL|WARNING' "$WORK/err"; ok $? "$scene: with nothing to complain about"
  kill $pid; wait $pid 2>/dev/null
  until_ closed
done
echo "1..$n"
[ "$fails" = 0 ]
