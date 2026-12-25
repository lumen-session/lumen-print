"""A stand-in for lumen_printers, with its interface and no CUPS: what the window is developed and tried on.

The tests change what it holds, make a call fail (errors), or hold it back (gates), and read what was asked (calls)."""
import collections, os, threading, time

ES = {"Ready": "Lista", "Printing": "Imprimiendo", "Stopped": "Detenida", "Out of paper": "Sin papel",
      "Waiting": "En espera", "On hold": "En pausa", "Paper": "Papel", "Letter": "Carta", "Color": "Color",
      "Black and white": "Blanco y negro", "Two sides": "Doble cara", "One side": "Una cara", "Both sides": "Dos caras"}


def _(text):
    """The real module has its words in po; these are only for the pictures."""
    return ES.get(text, text) if os.environ.get("LANG", "").startswith("es") else text

Printer = collections.namedtuple("Printer", "name label model uri state reasons message accepting default")
Found = collections.namedtuple("Found", "label uri kind model driverless queue", defaults=[None])
Job = collections.namedtuple("Job", "id title printer state reasons size created")
Option = collections.namedtuple("Option", "key label choices current")


class PrintError(Exception):
    pass


class Cancelled(PrintError):
    pass


class NeedsDriver(PrintError):
    pass


server, printer_list, job_list, near, deep, answers, option_list, driver_list = "running", [], [], [], [], {}, [], []
errors, gates, calls = {}, {}, []


def reset():
    global server
    server = "running"
    for held in gates.values():
        held.set()
    for kept in (printer_list, job_list, near, deep, answers, option_list, driver_list, errors, gates, calls):
        kept.clear()


def hold_back(name):
    """The next calls of this name wait until the event returned is set."""
    gates[name] = threading.Event()
    return gates[name]


def _call(name, *args):
    calls.append((name,) + args)
    error = errors.get(name)
    answer = globals()["_" + name](*args) if error is None and "_" + name in globals() else None
    if name in gates:
        gates[name].wait(20)
    if error is not None:
        raise error
    return answer


def asked(name):
    return [c[1:] for c in calls if c[0] == name]


def printer(name, label=None, state="idle", default=False, model="Brother DCP-T510W", reasons=(), message=""):
    return Printer(name, label or name, model, "ipp://%s.local/ipp/print" % name, state, list(reasons), message, True,
                   default)


def _server_state():
    return server


def _printers():
    return list(printer_list)


def _jobs():
    return list(job_list)


def _discover(timeout=6):
    return [f for f in near if f.uri not in [p.uri for p in printer_list]]


def _discover_all():
    return near + deep


def _probe(address):
    return list(answers.get(address, []))


def _drivers(words):
    return [d for d in driver_list if all(w in d[1].lower() for w in words.lower().split())]


def _add(found, label, driver):
    name = "queue%d" % (len(printer_list) + 1)
    printer_list.append(Printer(name, label or found.label, found.model, found.uri, "idle", [], "", True, False))
    return name


def _remove(name):
    printer_list[:] = [p for p in printer_list if p.name != name]


def _set_default(name):
    printer_list[:] = [p._replace(default=p.name == name) for p in printer_list]


def _resume_printer(name):
    printer_list[:] = [p._replace(state="idle", reasons=[]) if p.name == name else p for p in printer_list]


def _options(name):
    return list(option_list)


def _test_page(name):
    return 7


def _start_server():
    global server
    server = "running"


_install_server = _start_server


def _job(ident, state):
    job_list[:] = [j._replace(state=state) if j.id == ident else j for j in job_list]


def _hold(ident):
    _job(ident, "held")


def _release(ident):
    _job(ident, "pending")


_retry = _release


def _cancel(ident):
    job_list[:] = [j for j in job_list if j.id != ident]


def server_state(): return _call("server_state")
def install_server(): return _call("install_server")
def start_server(): return _call("start_server")
def printers(): return _call("printers")
def jobs(): return _call("jobs")
def discover(timeout=6): return _call("discover", timeout)
def discover_all(): return _call("discover_all")
def probe(address): return _call("probe", address)
def drivers(words): return _call("drivers", words)
def add(found, label=None, driver=None, wanted=lambda: True):
    if "describe" in gates:         # the printer says what it can do, before the password
        gates["describe"].wait(20)
    if not wanted():
        raise Cancelled("cancelled")
    return _call("add", found, label, driver)
def remove(name): return _call("remove", name)
def resume_printer(name): return _call("resume_printer", name)
def set_default(name): return _call("set_default", name)
def test_page(name): return _call("test_page", name)
def options(name): return _call("options", name)
def set_options(name, values): return _call("set_options", name, values)
def hold(id): return _call("hold", id)
def release(id): return _call("release", id)
def cancel(id): return _call("cancel", id)
def retry(id): return _call("retry", id)


def state_text(p):
    if "media-empty" in p.reasons:
        return _("Out of paper")
    return {"idle": _("Ready"), "printing": _("Printing")}.get(p.state, _("Stopped"))


def job_text(job):
    return {"pending": _("Waiting"), "held": _("On hold"), "printing": _("Printing")}.get(job.state, _("Stopped"))


def scene(name):
    """What the pictures and the run by hand show."""
    global server
    if name in ("missing", "stopped"):
        server = name
        return
    if name == "empty":
        return
    printer_list.extend([printer("Brother_DCP_T510W", "Brother DCP-T510W", default=True),
                         printer("Laser_office", "HP LaserJet 1020 (<b>office</b>)", "stopped", False, "HP LaserJet 1020",
                                 ["media-empty"])])
    near.append(Found("EPSON ET-2850 Series", "dnssd://EPSON._ipp._tcp.local/", "network", "EPSON ET-2850", True))
    deep.append(Found("Samsung ML-1660", "usb://Samsung/ML-1660", "usb", "Samsung ML-1660", False))
    now = time.time()
    job_list.extend([Job(41, "informe-anual.pdf", "Brother_DCP_T510W", "printing", [], 2411724, now - 60),
                     Job(42, "fotos del viaje.odt", "Brother_DCP_T510W", "held", [], 810000, now - 30),
                     Job(43, "receta.txt", "Laser_office", "stopped", [], 1200, now - 90000)])
    option_list.extend([
        Option("PageSize", _("Paper"), [("A4", "A4"), ("Letter", _("Letter"))], "A4"),
        Option("ColorModel", _("Color"), [("RGB", _("Color")), ("Gray", _("Black and white"))], "RGB"),
        Option("Duplex", _("Two sides"), [("None", _("One side")), ("DuplexNoTumble", _("Both sides"))], "None")])
    driver_list.extend([("drv:%d" % i, "Samsung ML-%d, SpliX 2.0" % n) for i, n in enumerate((1610, 1640, 1660, 1665))])
    answers["192.168.1.50"] = [Found("Canon G3010 series", "ipp://192.168.1.50/ipp/print", "network", "Canon G3010",
                                     True)]


if os.environ.get("FAKE_PRINT"):
    scene(os.environ["FAKE_PRINT"])
