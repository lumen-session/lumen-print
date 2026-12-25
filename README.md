# lumen-print

lumen-print: set up printers and look after what they print.

Part of [Lumen](https://github.com/lumen-session/lumen-session). `src/lumen_printers.py.in` is everything about CUPS,
without GTK; `src/lumen-print.py.in` is the window, and `src/lumen_print_art.py.in` what it draws:
the printer, that shows how it is, the icons and the colours.

## Build

```sh
meson setup build --prefix=$PREFIX && meson install -C build
```

## Run

It needs CUPS with its tools (`lpadmin`, `lpinfo`, `lpoptions`, `ippfind`, `ipptool`), cups-filters with its
`driverless`, Python's CUPS module (pycups) and its cairo one for GTK, Avahi to find the printers of the network, and
`pkexec` with an agent of the session to ask for the administrator's password. With `ipp-usb`, today's USB printers are
found too. While its window is open it asks the driverless printers that rest how they are, every 15 seconds.

## Test

At run time and in its tests it uses: [lumen-common](https://github.com/lumen-session/lumen-common). From a checkout of
[lumen-session](https://github.com/lumen-session/lumen-session), with this repository in `components/lumen-print`:

```sh
./fetch.sh && ./build.sh $PREFIX lumen-print && ./test.sh $PREFIX lumen-print
```

The tests never touch the system's CUPS nor a real printer: `tests/print/cups.sh COMMAND` runs a command with a private
CUPS, a printer that is a program, and a stand-in for `pkexec`. It does not run as root.

`tests/print/art_test.py` looks at the drawings and the colours, `tests/print/window_test.py` tries the window on a fake
`lumen_printers` (`tests/print/fake`), and `tests/print/journey_test.py` on the real one, from adding a printer to
removing it; with `LUMEN_TEST_PICTURES=DIR` it leaves there a picture of each step.
