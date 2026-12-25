"""What the window's tests share: load the program, let it live, and find what it shows."""
import importlib.machinery, importlib.util

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk


def load(path):
    loader = importlib.machinery.SourceFileLoader("print_program", path)
    program = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(program)
    return program


def until(true, ms=5000):
    """Lets the window live until something is so, and says whether it came to be."""
    loop, end = GLib.MainLoop(), GLib.get_monotonic_time() + ms * 1000
    GLib.timeout_add(10, lambda: not (true() or GLib.get_monotonic_time() > end) or loop.quit())
    loop.run()
    return bool(true())


def run_for(ms):
    until(lambda: False, ms)


def inside(widget, kind):
    found = [widget] if isinstance(widget, kind) else []
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            found += inside(child, kind)
    return found


def seen(widget):
    """What can be read in it."""
    return [w.get_text() for w in inside(widget, Gtk.Label) if w.get_mapped()]


def button(widget, text):
    """The button that says so, itself or, one with only an icon, when it is pointed at or read aloud."""
    return next(b for b in inside(widget, Gtk.Button) if b.get_mapped()
                and text in (b.get_label(), b.get_tooltip_text(), b.get_accessible().get_name()))
