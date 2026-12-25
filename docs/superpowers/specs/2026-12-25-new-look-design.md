# The printers' window, made attractive

**Why.** The first window works, and is plain: grey cards, much text, half of it empty. The user asked for a more attractive
one and approved this design. All the rules of the first design stand.

## What the user sees
- **The printer first.** A big header: a drawing of the printer, its name, its state with a coloured dot, "Default · Wi-Fi".
- **The drawing tells the state**: a sheet comes out while it prints; it goes dim when it does not answer; a mark when it
  needs something (paper, ink, a cover). Drawn with cairo in the theme's colours, not a picture file.
- **State colours**: green ready, the theme's accent printing, amber needs something, red a fault. Never colour alone: the
  words stay.
- **Options in sight**: paper, colour, quality, paper type (and two sides, where there is) as pills under the header, each
  opening its few choices in place; one click changes it. No options dialog.
- **Less noise**: search, add by address and deeper search behind a **+** button; remove, make default and other rare things in
  a **⋯** menu. The queue is only there when it has something.
- **Queue**: icon, title, state, a moving bar while printing (activity: this printer tells no page nor ink), pause and cancel
  as icon buttons with tooltips.
- **Gentle movement**: jobs come and go with a short transition; nothing moves when animations are off
  (`gtk-enable-animations`).
- **Several printers**: the default is the big one, the others small below; pressing one makes it the big one.
- **No printer yet**: the drawing, one sentence, and what was found nearby right there with Add.
- The window is as tall as it needs, no big empty space.

## Rules
Lumen's theme gives every colour but green, amber and red, which must read on each installed theme, light and dark. Text
contrast at least 4.5:1. Everything by keyboard, with names for screen readers. The double click guard, late answers, closing
half way and CUPS going away keep working as now, with their tests.

## Builder's calls
The drawing in a module of its own (`lumen_print_art.py`). A printer that is off is known by asking it, time limited and
read only, only while the window is open. Local branch `feat/new-look`; shown to the user in pictures before it is installed.
