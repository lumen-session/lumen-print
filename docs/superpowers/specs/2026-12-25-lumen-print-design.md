# lumen-print: set up and look after printers

**Why.** Lumen has nothing to set up a printer with. The user wants to print without a terminal or CUPS's web page.
Their printer is a Brother DCP-T510W on the network (driverless IPP); any other should work too.

## What the user sees
One window, "Printers", in the start menu, looking like Lumen's other programs (`lumen_theme`):
- **Printers set up**: name, state in plain words (ready, printing, out of paper, off or not answering…), which is the
  default. Test page, Options, Make default, Remove (asks first).
- **Found nearby**: driverless printers on the network and USB, one click to add. "Not listed?": add by address, and a
  deeper search (asks for the password) for older ones.
- **Queue**: jobs of this user; hold, resume, cancel, retry.
- **Options**: paper, colour, two sides, quality, paper type; only what the printer offers.
- **CUPS missing or stopped**: says so and offers to install or start it (password).

## Rules
- Driverless first. An old printer without it: choose maker and model from the drivers CUPS has.
- Default printer and options are the user's own (`lpoptions`), so they need no password. Adding, removing, resuming a
  stopped printer and the deep search are administrator's: `pkexec` with an argument list, never a shell.
- Names, addresses and states that come from the network are not trusted: checked, never markup, never an option.
- The window never blocks: slow work goes in threads.
- Nothing is printed unless the user presses Test page.
- English source, Spanish translation, domain `lumen-print`.

## Not in the first version
Scanning, ink levels, sharing the printer, print dialogs of other programs.

## Approaches
1. **Own program over CUPS (pycups + CUPS's tools)** — chosen: fits "a program for each thing", works for every printer CUPS
   supports, is testable with `ippeveprinter`. Cost: one more repository.
2. A page in lumen-settings — less visible, and the queue does not belong among settings.
3. Install system-config-printer — no work, but it does not look like Lumen and is hard to follow.

## Builder's calls
Two modules: `lumen_printers.py` (no GTK: CUPS, discovery, administrator's commands, plain words) and the window
`lumen-print`. Discovery without password with `ippfind`; `ipp-usb` makes modern USB printers appear there too.
Queues keep the DNS-SD address, which survives a change of IP.
Local only: no GitHub repository until the user asks.
