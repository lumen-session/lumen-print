"""The real window on the real lumen_printers, from adding a printer to removing it. Run by cups.sh:

    tests/print/cups.sh python3 tests/print/journey_test.py PROGRAM [CLASS...]

With LUMEN_TEST_PICTURES=DIR it leaves there a picture of each step."""
import os, signal, socket, subprocess, sys, threading, unittest
from unittest import mock

WORK = os.environ.get("LUMEN_TEST_DIR", "")
if not WORK or os.environ.get("CUPS_SERVER") != WORK + "/cups.sock":
    sys.exit("journey_test.py: only under tests/print/cups.sh, never against the system's CUPS")
JET, PICTURES = os.environ["LUMEN_TEST_PRINTER"], os.environ.get("LUMEN_TEST_PICTURES")
# a display of its own, and nothing found on the real network
ready, tell = os.pipe()
xvfb = subprocess.Popen(["Xvfb", "-displayfd", str(tell), "-screen", "0", "1000x900x24", "-nolisten", "tcp"],
                        pass_fds=[tell], stderr=subprocess.DEVNULL)
os.close(tell)
os.environ.update(DISPLAY=":" + os.read(ready, 20).decode().strip(), DBUS_SESSION_BUS_ADDRESS="disabled:",
                  GSETTINGS_BACKEND="memory", NO_AT_BRIDGE="1", XDG_RUNTIME_DIR=WORK, GDK_BACKEND="x11")
with open(WORK + "/bin/ippfind", "w") as f:
    f.write("#!/bin/sh\nexit 1\n")
os.chmod(WORK + "/bin/ippfind", 0o755)

from helpers import button, load, run_for, seen, until

program = load(sys.argv.pop(1))
program.dress()
cups, _ = program.cups, program._
words = cups._


def write(name, text):
    with open(os.path.join(WORK, name), "w") as f:
        f.write(text)


def admin(*args):
    subprocess.run([WORK + "/bin/pkexec", args[0], "-h", os.environ["CUPS_SERVER"], *args[1:]], check=True,
                   capture_output=True)


def server(what):
    subprocess.run([WORK + "/server", what], check=True)


def closed_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Case(unittest.TestCase):
    def setUp(self):
        server("start")
        write("pkexec.mode", "")
        write("pkexec.log", "")
        self.assertEqual(cups.printers(), [])
        self.addCleanup(self.clean)
        self.window = program.Printers()
        self.addCleanup(self.window.destroy)
        self.assertTrue(until(lambda: self.window.server == "running" and not self.window.nearby.busy))

    def clean(self):
        write("pkexec.mode", "")
        server("start")
        for p in cups.printers():
            admin("lpadmin", "-x", p.name)
        if os.path.exists(os.environ["HOME"] + "/.cups/lpoptions"):
            os.unlink(os.environ["HOME"] + "/.cups/lpoptions")

    def picture(self, name, window=None):
        if PICTURES:
            run_for(300)
            window = window or self.window
            subprocess.run(["import", "-window", str(window.get_window().get_xid()), "%s/%s.png" % (PICTURES, name)])

    def idle(self):
        self.assertTrue(until(lambda: not self.window.busy and not self.window.state.busy, 40000))

    def notice(self):
        return self.window.notice_text.get_text() if self.window.notice_bar.get_visible() else ""

    def sheet(self):
        self.assertTrue(until(lambda: self.window.sheets and self.window.sheets[-1].get_mapped()))
        return self.window.sheets[-1]

    def names(self):
        return [p.name for p in self.window.printers or []]

    def line(self, name):
        """The header, with that printer in it."""
        self.assertTrue(until(lambda: name in self.names()))
        self.window.choose(name)
        self.assertEqual(self.window.header.printer.name, name)
        return self.window.header

    def choice(self, key, value=None):
        """What an option of the big printer says; with a value, presses it first."""
        choices = self.window.choices
        self.assertTrue(until(lambda: key in choices.pills and not choices.look.busy))
        if value:
            choices.pills[key].clicked()
            self.assertTrue(until(choices.drawer.get_child_revealed))
            self.picture("choosing-" + key)
            button(choices.grid, next(text for v, text in choices.options[key].choices if v == value)).clicked()
            self.idle()
        return choices.pills[key].value.get_text()

    def ways(self):
        """Where printers are added: right there without any, and behind the + with one."""
        if self.names():
            self.window.show_adding(True)
        return self.window

    def job(self, text, ms=15000):
        """The only line of the queue, once it says text."""
        lines = self.window.job_lines.lines
        self.assertTrue(until(lambda: len(lines) == 1 and text in next(iter(lines.values())).detail.get_text(), ms),
                        [seen(line) for line in lines.values()])
        return next(iter(lines.values()))

    def add(self):
        """The test's printer, by its address."""
        button(self.ways(), _("Add by address")).clicked()
        sheet = self.sheet()
        sheet.entry.set_text(JET)
        sheet.entry.activate()
        self.assertTrue(until(lambda: sheet.lines.lines, 15000), sheet.message.get_text())
        self.picture("address", sheet)
        button(sheet.lines, _("Add")).clicked()
        self.idle()
        self.assertTrue(sheet.gone, sheet.message.get_text())
        return self.line("Acme_Jet_100")

    def off(self, name):
        """A printer with a driver, that is off."""
        uri = "socket://127.0.0.1:%d" % closed_port()
        admin("lpadmin", "-p", name, "-v", uri, "-m", "drv:///sample.drv/generic.ppd", "-o",
              "printer-error-policy=retry-job", "-E")
        return self.line(name)


class First(Case):
    def test_from_adding_it_to_removing_it(self):
        w = self.window
        self.assertEqual(w.header.title.get_text(), _("No printer is set up yet"))
        self.picture("empty")
        line = self.add()
        self.assertIn("Acme Jet 100", self.notice())
        self.assertTrue(until(lambda: _("Default") in line.detail.get_text()))      # the first one is the default
        self.assertIn(words("Ready"), seen(line))
        self.picture("added")

        self.assertEqual(self.choice("PageSize", "A5"), "A5")
        self.assertEqual(self.choice("ColorModel", "Gray"), words("Black and white"))
        self.assertLessEqual({"PageSize", "ColorModel", "Duplex"}, set(w.choices.pills))
        self.picture("options")
        now = {o.key: o.current for o in cups.options("Acme_Jet_100")}
        self.assertEqual((now["PageSize"], now["ColorModel"]), ("A5", "Gray"))

        line.test.clicked()
        self.job(words("Printing"))
        self.assertIn("Acme Jet 100", self.notice())
        self.picture("printing")
        self.assertTrue(until(lambda: not w.job_lines.lines, 40000))
        self.assertTrue(until(lambda: words("Ready") in seen(line)))
        self.assertEqual(line.art.condition, "ready")
        self.assertEqual(len(os.listdir(WORK + "/printer")), 1)

        other = self.off("Laser")
        other.default.clicked()
        self.idle()
        self.assertTrue(until(lambda: _("Default") in other.detail.get_text()))
        self.assertNotIn(_("Default"), self.line("Acme_Jet_100").detail.get_text())
        self.assertIn("Default Laser", open(os.environ["HOME"] + "/.cups/lpoptions").read())

        line.remove_.clicked()
        self.picture("remove", self.sheet())
        button(self.sheet(), _("Remove")).clicked()
        self.idle()
        self.assertTrue(until(lambda: self.names() == ["Laser"]))
        self.assertEqual([p.name for p in cups.printers()], ["Laser"])

    def test_an_old_one_with_its_driver(self):
        w = self.window
        uri = "socket://127.0.0.1:%d" % closed_port()
        write("devices", "Device: uri = %s\n        class = network\n        info = Old Laser\n"
              "        make-and-model = Generic Laser 5\n" % uri)
        self.addCleanup(write, "devices", "")
        button(w, _("Search deeper")).clicked()
        self.idle()
        self.assertEqual(list(w.found_lines.lines), [uri])
        button(w.found_lines, _("Add")).clicked()
        sheet = self.sheet()
        self.assertTrue(until(lambda: len(sheet.store) > 1, 20000))      # the maker's, as the model has none
        self.picture("driver", sheet)
        sheet.entry.set_text("generic postscript printer")
        self.assertTrue(until(lambda: len(sheet.store) == 1, 20000), len(sheet.store))
        sheet.button.clicked()
        self.idle()
        self.assertTrue(sheet.gone, sheet.message.get_text())
        self.assertIn("Generic PostScript Printer", self.line("Old_Laser").detail.get_text())
        self.assertEqual(w.found_lines.lines, {})


class Trouble(Case):
    def test_a_stopped_printer_and_its_queue(self):
        line = self.add()
        admin("cupsdisable", "Acme_Jet_100")
        self.assertTrue(until(lambda: line.resume.get_mapped()))
        line.test.clicked()
        job = self.job(words("Waiting: the printer is stopped"))
        self.picture("stopped-printer")
        button(job, _("Hold")).clicked()
        self.job(words("On hold"))
        button(job, _("Resume")).clicked()
        self.job(words("Waiting: the printer is stopped"))
        line.resume.clicked()
        self.idle()
        self.assertTrue(until(lambda: not self.window.job_lines.lines, 40000))
        self.assertFalse(line.resume.get_mapped())

    def test_one_that_is_off_and_cancelling(self):
        line = self.off("Laser")
        line.test.clicked()
        self.assertTrue(until(lambda: words("Off or not answering") in seen(line), 20000), seen(line))
        self.picture("off")
        button(self.job(""), _("Cancel")).clicked()
        self.assertTrue(until(lambda: not self.window.job_lines.lines, 20000))

    def test_a_job_that_failed_is_tried_again(self):
        backend = WORK + "/lib/backend/socket"
        real = os.readlink(backend)
        line = self.off("Laser")
        os.unlink(backend)
        os.symlink("/usr/bin/false", backend)
        got = []
        try:
            line.test.clicked()
            job = self.job(words("It failed. It will be tried again"))
            self.picture("failed")
        finally:
            os.unlink(backend)
            os.symlink(real, backend)
        port = int(cups.printers()[0].uri.rpartition(":")[2])
        with socket.create_server(("127.0.0.1", port)) as s:
            s.settimeout(30)
            button(job, _("Retry")).clicked()

            def printer():
                c, _who = s.accept()
                with c:
                    while data := c.recv(65536):
                        got.append(data)
            t = threading.Thread(target=printer, daemon=True)
            t.start()
            self.assertTrue(until(lambda: not self.window.job_lines.lines, 30000))
            t.join(5)
        self.assertIn(b"%!PS", b"".join(got))

    def test_nothing_at_that_address_and_the_window_alive(self):
        button(self.window, _("Add by address")).clicked()
        sheet, beats = self.sheet(), []
        timer = program.GLib.timeout_add(20, lambda: beats.append(1) or True)
        self.addCleanup(program.GLib.source_remove, timer)
        with socket.create_server(("127.0.0.1", 0)) as mute:        # it takes the question and says nothing
            sheet.entry.set_text("ipp://127.0.0.1:%d/ipp/print" % mute.getsockname()[1])
            sheet.find.clicked()
            run_for(1000)
            self.picture("asking", sheet)
            self.assertTrue(until(lambda: "127.0.0.1" in sheet.message.get_text(), 15000))
        self.assertGreater(len(beats), 100)
        sheet.entry.set_text("ipp://127.0.0.1:%d/ipp/print" % closed_port())
        sheet.find.clicked()
        self.assertTrue(until(lambda: "127.0.0.1" in sheet.message.get_text(), 3000))
        self.picture("no-answer", sheet)
        sheet.entry.set_text("not an address")
        sheet.find.clicked()
        self.assertTrue(until(lambda: "192.168.1.50" in sheet.message.get_text()))

    def test_the_password_dialog_closed_and_denied(self):
        button(self.window, _("Add by address")).clicked()
        sheet = self.sheet()
        sheet.entry.set_text(JET)
        sheet.entry.activate()
        self.assertTrue(until(lambda: sheet.lines.lines, 15000))
        for times, mode, said in ((1, "closed", ""), (2, "denied", words(
                "You are not allowed to do that: it needs an administrator's password."))):
            write("pkexec.mode", mode)
            button(sheet.lines, _("Add")).clicked()
            self.idle()
            self.assertEqual((sheet.gone, self.notice(), sheet.message.get_text()), (False, "", said))
            with open(WORK + "/pkexec.log") as f:
                self.assertEqual(len(f.readlines()), times)
        self.assertEqual(cups.printers(), [])

    def test_without_pkexec_it_says_what_to_install(self):
        real = cups._tool
        with mock.patch.object(cups, "_tool", lambda name: None if name == "pkexec" else real(name)):
            button(self.window, _("Search deeper")).clicked()
            self.idle()
        self.assertIn("pkexec", self.notice())
        self.picture("no-pkexec")


    def test_one_that_rejects_jobs(self):
        line = self.off("Laser")
        admin("cupsreject", "Laser")
        self.assertTrue(until(lambda: words("It does not accept jobs") in seen(line)))
        button(line, _("Resume")).clicked()
        self.idle()
        self.assertTrue(until(lambda: words("Ready") in seen(line)))

    def test_a_description_that_cannot_be_made_leads_to_the_drivers(self):
        with open(WORK + "/bin/driverless", "w") as f:
            f.write("#!/bin/sh\nexit 1\n")
        os.chmod(WORK + "/bin/driverless", 0o755)
        self.addCleanup(os.unlink, WORK + "/bin/driverless")
        button(self.window, _("Add by address")).clicked()
        sheet = self.sheet()
        sheet.entry.set_text(JET)
        sheet.entry.activate()
        self.assertTrue(until(lambda: sheet.lines.lines, 15000))
        button(sheet.lines, _("Add")).clicked()
        self.idle()
        self.assertIsInstance(self.sheet(), program.DriverSheet)
        self.picture("needs-driver", self.sheet())


    def test_a_driverless_one_that_is_off_is_known_without_printing(self):
        admin("lpadmin", "-p", "Gone", "-v", "ipp://127.0.0.1:%d/ipp/print" % closed_port(), "-m",
              "drv:///sample.drv/generic.ppd", "-E")
        line = self.line("Gone")
        self.assertTrue(until(lambda: words("Off or not answering") in seen(line), 15000))
        self.assertEqual(line.art.condition, "off")
        self.picture("off-at-rest")


    def test_an_option_changed_outside_the_window(self):
        line = self.off("Laser")
        first = self.choice("PageSize")
        w = self.window
        value, text = next(c for c in w.choices.options["PageSize"].choices if c[1] != first)
        subprocess.run(["lpoptions", "-p", "Laser", "-o", "PageSize=" + value], check=True, capture_output=True)
        self.assertTrue(until(lambda: self.choice("PageSize") == text, 8000), self.choice("PageSize"))
        self.assertIs(line, w.header)

    def test_one_known_to_be_off_never_seems_to_print(self):
        admin("lpadmin", "-p", "Gone", "-v", "ipp://127.0.0.1:%d/ipp/print" % closed_port(), "-m",
              "drv:///sample.drv/generic.ppd", "-E")
        line, shown = self.line("Gone"), set()
        self.assertTrue(until(lambda: line.art.condition == "off", 15000))
        line.test.clicked()
        self.job("")
        self.assertFalse(until(lambda: shown.add(line.art.condition) or shown != {"off"}, 14000), shown)


class Server(Case):
    def test_cups_goes_silent_and_comes_back(self):
        line = self.off("Laser")
        with open(WORK + "/cupsd.pid") as f:
            pid = int(f.read())
        self.addCleanup(os.kill, pid, signal.SIGCONT)
        with mock.patch.object(program, "LATE", 2, create=True):
            os.kill(pid, signal.SIGSTOP)
            self.assertTrue(until(lambda: self.notice() == _(
                "The printing service does not answer. What is shown here may be old."), 15000))
            self.picture("silent")
            os.kill(pid, signal.SIGCONT)
            self.assertTrue(until(lambda: self.notice() == "", 15000))
        self.assertIn(words("Ready"), seen(line))

    def test_cups_stops_and_comes_back(self):
        w, line = self.window, self.off("Laser")
        line.remove_.clicked()
        self.sheet()
        for back in (lambda: server("start"), lambda: w.server_button.clicked()):
            server("stop")
            self.assertTrue(until(lambda: w.stack.get_visible_child_name() == "server", 10000))
            self.assertEqual((w.sheets, self.notice(), w.server), ([], "", "stopped"))
            self.picture("server")
            back()
            self.assertTrue(until(lambda: w.stack.get_visible_child_name() == "main", 20000), self.notice())
            self.assertTrue(until(lambda: "Laser" in self.names()))
        self.assertEqual(self.notice(), "")


if __name__ == "__main__":
    try:
        unittest.main()
    finally:
        xvfb.terminate()
        xvfb.wait()
