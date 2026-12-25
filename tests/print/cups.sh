#!/bin/bash
# Run a command with a print server of its own: never the system's, and nothing is announced on the network.
#
#   tests/print/cups.sh COMMAND...
#
# The command gets
#   CUPS_SERVER         the socket of a private, unprivileged cupsd
#   CUPS_SERVERROOT     its settings
#   HOME                an empty one
#   PATH                with a stand-in pkexec first: it asks nothing, and is how the server knows an administrator;
#                       starting the service through it starts the private one
#   LUMEN_TEST_DIR      a directory that is removed at the end, with
#     pkexec.log          what pkexec was asked to run, a line each
#     pkexec.mode         write "closed" or "denied" in it, for the password dialog's other ends
#     devices             write in it what lpinfo should say after what it found by itself, which is nothing
#     server start|stop   starts and stops the server
#   LUMEN_TEST_PRINTER  the address of a driverless printer that is on, with colour and two sides
set -u
[ $# -gt 0 ] || { echo "usage: tests/print/cups.sh COMMAND..." >&2; exit 2; }
[ "$(id -u)" != 0 ] || { echo "cups.sh: not as root: the server would be a privileged one" >&2; exit 2; }
for t in cupsd ippeveprinter lpadmin; do
    PATH=$PATH:/usr/sbin command -v $t >/dev/null || { echo "cups.sh: $t is missing" >&2; exit 2; }
done
WORK=$(mktemp -d /tmp/lumen-print.XXXXXX)
printer=
cleanup() {
    [ -n "$printer" ] && kill "$printer" 2>/dev/null
    "$WORK/server" stop
    wait 2>/dev/null
    rm -rf "$WORK"
}
trap cleanup EXIT
trap 'exit 1' INT TERM
cd "$(dirname "$0")/../.." || exit 2
mkdir -p "$WORK"/{home,bin,etc,state,cache,spool,tmp,out} "$WORK"/lib/{backend,driver}

# CUPS's own programs (AppArmor lets cupsd run no others), but only the backends that look for nothing on the network
LIB=$(cups-config --serverbin 2>/dev/null) || LIB=/usr/lib/cups
for d in "$LIB"/*; do
    case ${d##*/} in backend*|driver) ;; *) ln -s "$d" "$WORK/lib/" ;; esac
done
for b in ipp ipps socket; do ln -s "$LIB/backend/$b" "$WORK/lib/backend/"; done

cat >"$WORK/etc/cups-files.conf" <<EOF
ServerRoot $WORK/etc
ServerBin $WORK/lib
StateDir $WORK/state
CacheDir $WORK/cache
RequestRoot $WORK/spool
TempDir $WORK/tmp
AccessLog $WORK/access_log
ErrorLog $WORK/error_log
PageLog $WORK/page_log
User $(id -un)
Group $(id -gn)
SystemGroup $(id -gn)
EOF
# as Debian's, but the administrator is known by a name that only the stand-in pkexec gives
cat >"$WORK/etc/cupsd.conf" <<EOF
LogLevel debug
MaxLogSize 0
Listen $WORK/cups.sock
Browsing No
DefaultShared No
WebInterface No
ErrorPolicy retry-job
JobRetryInterval 5
<Location />
  Order deny,allow
</Location>
<Policy default>
  JobPrivateAccess default
  JobPrivateValues default
  <Limit CUPS-Add-Modify-Printer CUPS-Delete-Printer CUPS-Add-Modify-Class CUPS-Delete-Class CUPS-Set-Default Pause-Printer Resume-Printer Enable-Printer Disable-Printer CUPS-Accept-Jobs CUPS-Reject-Jobs>
    Require user lumen-test-admin
    Order deny,allow
  </Limit>
  <Limit Send-Document Send-URI Hold-Job Release-Job Restart-Job Set-Job-Attributes Cancel-Job Cancel-My-Jobs>
    Require user @OWNER lumen-test-admin
    Order deny,allow
  </Limit>
  <Limit All>
    Order deny,allow
  </Limit>
</Policy>
EOF
cat >"$WORK/server" <<EOF
#!/bin/bash
# start or stop the private cupsd
export PATH=\$PATH:/usr/sbin
case \$1 in
start)
    [ -s "$WORK/cupsd.pid" ] && kill -0 "\$(cat "$WORK/cupsd.pid")" 2>/dev/null && exit 0
    setsid cupsd -f -c "$WORK/etc/cupsd.conf" -s "$WORK/etc/cups-files.conf" </dev/null >>"$WORK/out/cupsd" 2>&1 &
    echo \$! >"$WORK/cupsd.pid"
    for i in \$(seq 100); do
        CUPS_SERVER=$WORK/cups.sock lpstat -r 2>/dev/null | grep -q . && [ -S "$WORK/cups.sock" ] && exit 0
        sleep 0.1
    done
    echo "cups.sh: the private cupsd did not start" >&2; tail -20 "$WORK/error_log" "$WORK/out/cupsd" >&2; exit 1 ;;
stop)
    [ -s "$WORK/cupsd.pid" ] || exit 0
    p=\$(cat "$WORK/cupsd.pid"); rm -f "$WORK/cupsd.pid"
    kill "\$p" 2>/dev/null
    for i in \$(seq 100); do kill -0 "\$p" 2>/dev/null || break; sleep 0.1; done
    kill -9 "\$p" 2>/dev/null
    rm -f "$WORK/cups.sock" ;;
esac
exit 0
EOF
# like the real one: a clean environment, 126 when the dialog is closed and 127 when it is not allowed
cat >"$WORK/bin/pkexec" <<EOF
#!/bin/bash
printf '%q ' "\$@" >>"$WORK/pkexec.log"; echo >>"$WORK/pkexec.log"
while [ "\${1#--}" != "\$1" ]; do shift; done
case \$(cat "$WORK/pkexec.mode" 2>/dev/null) in
closed) echo "Error executing command as another user: Request dismissed" >&2; exit 126 ;;
denied) echo "Error executing command as another user: Not authorized" >&2; exit 127 ;;
esac
case \${1##*/} in
systemctl) exec "$WORK/server" start ;;         # never the system's own service
lp*|cups*) ;;
*) echo "the stand-in pkexec does not run \$1" >&2; exit 1 ;;
esac
admin() { env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin HOME="$WORK/home/root" LC_ALL="\${LC_ALL:-C}" CUPS_USER=lumen-test-admin "\$@"; }
admin "\$@"; status=\$?
[ "\${1##*/}" = lpinfo ] && cat "$WORK/devices" 2>/dev/null
exit \$status
EOF
chmod 755 "$WORK/server" "$WORK/bin/pkexec"

unset LPDEST PRINTER CUPS_USER DISPLAY WAYLAND_DISPLAY DBUS_SESSION_BUS_ADDRESS
# its own folder of settings too: the system's says which printer is the default there
export CUPS_SERVERROOT=$WORK/etc CUPS_SERVER=$WORK/cups.sock HOME=$WORK/home LUMEN_TEST_DIR=$WORK PATH=$WORK/bin:$PATH
export XDG_CONFIG_HOME=$HOME/.config
"$WORK/server" start || exit 1
for i in 1 2 3 4 5; do
    port=$((20000 + RANDOM % 20000))
    mkdir -p "$WORK/printer"
    PATH=$PATH:/usr/sbin ippeveprinter -r off -2 -s 10,5 -M Acme -m "Jet 100" -n localhost -p $port -k -d "$WORK/printer" \
        -vv -f image/pwg-raster,image/urf "Acme Jet 100" </dev/null >"$WORK/out/printer" 2>&1 &
    printer=$!
    for j in $(seq 50); do
        kill -0 "$printer" 2>/dev/null || break
        (exec 3<>"/dev/tcp/localhost/$port") 2>/dev/null && break 2
        sleep 0.1
    done
    kill "$printer" 2>/dev/null; printer=
done
[ -n "$printer" ] || { echo "cups.sh: ippeveprinter did not start" >&2; cat "$WORK/out/printer" >&2; exit 1; }
export LUMEN_TEST_PRINTER=ipp://localhost:$port/ipp/print
"$@"
