# lumen-print Implementation Plan

**Goal:** a window to add, set up and look after printers, for Lumen.
**Architecture:** `src/lumen_printers.py.in` (no GTK) holds everything about CUPS; `src/lumen-print.py.in` is the GTK 3 window
and calls it from threads. Layout, meson, tests and CI are those of `components/lumen-tasks`.
**Tech:** Python 3, GTK 3 (gi), pycups, CUPS's tools, `lumen_theme` and `lumen_distro` from lumen-common.
**Spec:** `docs/superpowers/specs/2026-12-25-lumen-print-design.md`

## Global constraints
- The spec's Rules, all of them. `#!/usr/bin/python3 -I`. Messages in English through gettext, `po/es.po` complete.
- Tests never talk to the system's CUPS nor to a real printer: a private `cupsd` (own directory, run unprivileged,
  `CUPS_SERVER` to its socket) and `ippeveprinter -r off` (nothing announced on the network). Never DISPLAY :0 or :2.
- Commits are semantic, on `main` of this repository, local. Files belong to madkoding.

## Interface of `lumen_printers`
```python
Printer = namedtuple("Printer", "name label model uri state reasons message accepting default")  # state: idle printing stopped
Found   = namedtuple("Found", "label uri kind model driverless queue")  # kind: network usb other; queue: set up as it, or None
Job     = namedtuple("Job", "id title printer state reasons size created")  # state: pending held printing stopped
Option  = namedtuple("Option", "key label choices current")             # choices: [(value, label)]
class PrintError(Exception): ...        # str() is what to show the user
class Cancelled(PrintError): ...        # the password dialog was closed
class NeedsDriver(PrintError): ...      # it cannot be added without one of drivers()
def server_state() -> str               # "running" "stopped" "missing"
def install_server() / start_server() -> None                       # administrator's
def printers() -> list[Printer];  def jobs() -> list[Job]            # jobs: this user's, unfinished
def state_text(printer) -> str;   def job_text(job) -> str           # plain translated words
def discover(timeout=6) -> list[Found]          # no password; without those already set up
def discover_all() -> list[Found]               # administrator's: lpinfo -v
def probe(address) -> list[Found]               # what answers at a host, IP or ipp:// address
def drivers(words) -> list[tuple[str, str]]     # (id, label) of CUPS's drivers that match
def add(found, label=None, driver=None, wanted=lambda: True) -> str  # the queue's name; driverless if driver is None.
                                                # administrator's; wanted() is asked before the password
def remove(name) / resume_printer(name) -> None                     # administrator's
def set_default(name) -> None;    def test_page(name) -> int
def options(name) -> list[Option];  def set_options(name, {key: value}) -> None
def hold(id) / release(id) / cancel(id) / retry(id) -> None
```

## Review focus (each gets a test)
1. A printer's name with markup, quotes, newline, a leading "-" or 300 characters: shown as text, safe queue name.
2. The printer is off or its address does not answer: a plain message in seconds, the window still alive.
3. The password dialog is closed: nothing changed, no error dialog.
4. CUPS stops while the window is open: it says so, and comes back by itself when CUPS does.
5. Two printers of the same model: two queues, neither overwritten.

## Tasks
1. **CUPS module** — `src/lumen_printers.py.in`, `meson.build`, `tests/print/printers_test.py`, `tests/print/cups.sh` (private
   server). Test first; every function against the private server; the administrator's commands through a stand-in `pkexec`
   first in PATH only in tests. `add` with a driver, without one, and against a printer that does not answer.
2. **Window** — `src/lumen-print.py.in`, `data/lumen-print.desktop`, `po/`, `tests/print/{run.sh,window_test.py}`. As the
   spec's "What the user sees"; developed on a fake module with the interface above, then on the real one.
3. **Lumen knows it** — in lumen-session, branch `feat/lumen-print` in a worktree: `components.txt`, `tools/install-deps`
   (cups, client, filters, ipp-usb, python3-cups in the four families), README, `docs/`, `dist/arch/PKGBUILD`, debian.
4. **Whole** — `tests/run.sh PREFIX` passes on a prefix built with `build.sh`; window looked at in pictures, light and dark.
