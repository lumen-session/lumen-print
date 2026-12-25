"""lumen_printers against a private CUPS and printers that are programs. Run by cups.sh, which makes them:

    tests/print/cups.sh python3 tests/print/printers_test.py [CLASS...]"""
import collections, json, os, plistlib, re, socket, struct, subprocess, sys, threading, time, unittest
from unittest import mock

WORK = os.environ.get("LUMEN_TEST_DIR", "")
if not WORK or os.environ.get("CUPS_SERVER") != WORK + "/cups.sock":
    sys.exit("printers_test.py: only under tests/print/cups.sh, never against the system's CUPS")
os.environ["LC_ALL"] = "C.UTF-8"        # the words looked for are the English ones
os.environ.pop("LANGUAGE", None)

import cups
import lumen_printers as lp

JET = os.environ["LUMEN_TEST_PRINTER"]
GENERIC = "drv:///sample.drv/generic.ppd"
IDLE = lp.Printer("p", "P", "M", "ipp://x/", "idle", [], "", True, False)
WAITING = lp.Job(1, "t", "p", "pending", [], 0, 0)


def path(name):
    return os.path.join(WORK, name)


def write(name, text):
    with open(path(name), "w") as f:
        f.write(text)


def asked():
    """What pkexec was asked to run, without its own option."""
    try:
        with open(path("pkexec.log")) as f:
            return [line.replace("--disable-internal-agent ", "").strip() for line in f]
    except OSError:
        return []


def admin(*args):
    subprocess.run([path("bin/pkexec"), args[0], "-h", os.environ["CUPS_SERVER"], *args[1:]], check=True,
                   capture_output=True)


def until(what, seconds=15):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        got = what()
        if got:
            return got
        time.sleep(0.1)
    raise AssertionError("it did not happen in %d seconds" % seconds)


def closed_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Listener:
    """An old network printer: it takes what comes, or with forward, passes the first caller on and then is mute."""

    def __init__(self, test, forward=None):
        self.got, self.calls, self.forward = b"", 0, forward
        self.socket = socket.create_server(("127.0.0.1", 0))
        self.port = self.socket.getsockname()[1]
        test.addCleanup(self.socket.close)
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        self.held = []
        while True:
            try:
                c, _who = self.socket.accept()
            except OSError:
                return
            self.calls += 1
            if self.forward is None:
                threading.Thread(target=self.read, args=(c,), daemon=True).start()
            elif self.calls == 1:
                other = socket.create_connection(("localhost", self.forward))
                for a, b in ((c, other), (other, c)):
                    threading.Thread(target=self.pump, args=(a, b), daemon=True).start()
            else:
                self.held.append(c)

    def read(self, c):
        with c:
            while data := c.recv(65536):
                self.got += data

    @staticmethod
    def pump(a, b):
        try:
            while data := a.recv(65536):
                b.sendall(data)
            b.shutdown(socket.SHUT_WR)
        except OSError:
            pass


class Case(unittest.TestCase):
    def setUp(self):
        self.addCleanup(self.clean)
        self.clean()

    def clean(self):
        write("pkexec.mode", "")
        write("devices", "")
        c = cups.Connection()
        for number in c.getJobs(which_jobs="not-completed"):
            try:
                c.cancelJob(number)
            except cups.IPPError:
                pass
        for name in c.getPrinters():
            admin("lpadmin", "-x", name)
        for name in ("home/.cups/lpoptions", "pkexec.log"):
            if os.path.exists(path(name)):
                os.unlink(path(name))

    def found(self, uri=JET, label="Acme Jet 100", driverless=True):
        return lp.Found(label, uri, "network", "Acme Jet 100", driverless)

    def old(self, label="Old Laser", port=None):
        return lp.add(self.found("socket://127.0.0.1:%d" % (port or closed_port()), label, False), driver=GENERIC)

    def printer(self, name):
        return next(p for p in lp.printers() if p.name == name)

    def job(self, number):
        return next((j for j in lp.jobs() if j.id == number), None)

    def says(self, text, call, *args, **kwargs):
        with self.assertRaises(lp.PrintError) as caught:
            call(*args, **kwargs)
        self.assertRegex(str(caught.exception), text)
        self.assertNotIsInstance(caught.exception, lp.Cancelled)


class Adding(Case):
    def test_without_a_driver(self):
        name = lp.add(self.found())
        self.assertEqual(name, "Acme_Jet_100")
        p = self.printer(name)
        self.assertEqual((p.label, p.uri, p.state, p.accepting, p.default), ("Acme Jet 100", JET, "idle", True, True))
        self.assertEqual(lp.state_text(p), "Ready")
        a = cups.Connection().getPrinterAttributes(name, requested_attributes=["printer-error-policy",
                                                                               "printer-is-shared"])
        self.assertEqual((a["printer-error-policy"], a["printer-is-shared"]), ("retry-job", False))
        self.assertEqual((p.model, len(asked())), ("Acme Jet 100", 1))      # one password
        self.assertTrue(cups.Connection().getPPD(name))

    def test_the_paper_that_is_loaded_is_the_default(self):
        # as a Brother DCP-T510W: A4 is its default, whatever is in the tray
        subprocess.run(["ipptool", "--ippserver", path("tmp/said"), JET, "get-printer-attributes.test"], check=True,
                       stdout=subprocess.DEVNULL)
        with open(path("tmp/said")) as f:
            said = f.read()
        said = re.sub(r"(ATTR keyword media-default ).*", r'\1"iso_a4_210x297mm"', said)
        said = re.sub(r"(ATTR keyword media-ready ).*", r'\1"iso_a5_148x210mm"', said)
        write("tmp/said", said)
        port = closed_port()
        os.makedirs(path("printer2"), exist_ok=True)
        with open(path("out/printer2"), "w") as log:
            p = subprocess.Popen([lp._tool("ippeveprinter"), "-r", "off", "-n", "localhost", "-p", str(port), "-k", "-vv",
                                  "-d", path("printer2"), "-a", path("tmp/said"), "Acme Jet 200"],
                                 stdin=subprocess.DEVNULL, stdout=log, stderr=log)
        self.addCleanup(p.wait)
        self.addCleanup(p.terminate)
        uri = "ipp://localhost:%d/ipp/print" % port
        until(lambda: lp._ask(uri))
        name = lp.add(self.found(uri))
        self.assertEqual({o.key: o.current for o in lp.options(name)}["PageSize"], "A5")
        number = lp.test_page(name)
        until(lambda: self.job(number) is None, 40)
        printed, = os.listdir(path("printer2"))
        with open(path("printer2/" + printed), "rb") as f:
            head = f.read(44)
        self.assertEqual(head[:8], b"UNIRAST\0")
        wide, high, dots = struct.unpack(">3I", head[24:36])
        self.assertEqual([round(n / dots * 25.4) for n in (wide, high)], [148, 210])       # A5, in mm

    def test_who_leaves_is_not_asked_for_the_password(self):
        with self.assertRaises(lp.Cancelled):
            lp.add(self.found(), wanted=lambda: False)
        with self.assertRaises(lp.Cancelled):       # nor told that it did not answer
            lp.add(self.found("ipp://127.0.0.1:%d/ipp/print" % closed_port()), wanted=lambda: False)
        self.assertEqual((asked(), lp.printers()), ([], []))

    def test_with_a_driver(self):
        chosen = dict((label, i) for i, label in lp.drivers("generic postscript"))["Generic PostScript Printer"]
        name = lp.add(self.found("socket://127.0.0.1:%d" % closed_port(), "Laser", False), "In the office", chosen)
        p = self.printer(name)
        self.assertEqual((name, p.label, p.model), ("In_the_office", "In the office", "Generic PostScript Printer"))
        self.assertTrue(p.accepting)

    def test_two_of_the_same_model_are_two_queues(self):
        first = lp.add(self.found())
        lp.set_options(first, {"PageSize": "A5"})
        other = Listener(self)
        second = self.old("ACME jet 100", other.port)
        self.assertEqual((first, second), ("Acme_Jet_100", "ACME_jet_100_2"))
        self.assertEqual(self.printer(first).uri, JET)
        self.assertEqual(self.printer(second).uri, "socket://127.0.0.1:%d" % other.port)
        self.assertEqual([p.name for p in lp.printers() if p.default], [first])     # the second does not take its place

    def test_names_that_are_not_nice(self):
        for label, name, shown in (
                ('<b>"Jet"</b> & \'co\'', "b_Jet_b_co", '<b>"Jet"</b> & \'co\''),
                ("-x evil\n-E", "x_evil_E", "-x evil -E"), ("--", "Printer", "--"),
                ("Impresión de Ñuñoa", "Impresion_de_Nunoa", "Impresión de Ñuñoa"),
                ("打印机", "Printer_2", "打印机"),
                ("$(touch x);`id`", "touch_x_id", "$(touch x);`id`"), ("a\u202eb\x1b[31m", "a_b_31m", "a b [31m"),
                ("L" * 300, "L" * 60, "L" * 119 + "…")):
            with self.subTest(label[:20]):
                got = self.old(label)
                self.assertEqual(got, name)
                self.assertEqual(self.printer(got).label, shown)
        self.assertEqual(len(lp.printers()), 8)

    def test_a_printer_that_does_not_answer(self):
        start = time.monotonic()
        self.says("does not answer", lp.add, self.found("ipp://127.0.0.1:%d/ipp/print" % closed_port()))
        mute = Listener(self)
        with mock.patch.object(lp, "ASK_LIMIT", 2):
            self.says("does not answer", lp.add, self.found("ipp://127.0.0.1:%d/ipp/print" % mute.port))
        self.assertLess(time.monotonic() - start, 6)
        self.assertEqual((asked(), lp.printers()), ([], []))    # no password for nothing

    def test_a_printer_that_stops_answering(self):
        half = Listener(self, int(JET.split(":")[2].split("/")[0]))
        with mock.patch.object(lp, "DESCRIBE_LIMIT", 2):
            start = time.monotonic()
            self.says("does not answer", lp.add, self.found("ipp://127.0.0.1:%d/ipp/print" % half.port))
            self.assertLess(time.monotonic() - start, 5)
        self.assertGreater(half.calls, 1)
        self.assertEqual((asked(), cups.Connection().getPrinters()), ([], {}))

    def test_a_description_with_a_command_in_it(self):
        real = lp._run

        def run(args, *rest):
            if args[0] != "driverless":
                return real(args, *rest)
            return 0, '*PPD-Adobe: "4.3"\n*FoomaticRIPCommandLine: "touch /tmp/x"\n', ""
        with mock.patch.object(lp, "_run", run):
            self.says("needs a driver", lp.add, self.found())
            with self.assertRaises(lp.NeedsDriver):
                lp.add(self.found())
        self.assertEqual(asked(), [])

    def test_the_password_dialog(self):
        write("pkexec.mode", "closed")
        with self.assertRaises(lp.Cancelled):
            lp.add(self.found())
        self.assertEqual(lp.printers(), [])
        self.assertEqual(len(asked()), 1)               # and it is not asked for again to clean
        write("pkexec.mode", "denied")
        self.says("not allowed", lp.add, self.found())
        write("pkexec.mode", "")
        name = lp.add(self.found())
        write("pkexec.mode", "closed")
        for call in (lp.remove, lp.resume_printer):
            with self.assertRaises(lp.Cancelled):
                call(name)
        with self.assertRaises(lp.Cancelled):
            lp.discover_all()
        self.assertEqual(len(lp.printers()), 1)

    def test_without_pkexec(self):
        real = lp._tool
        with mock.patch.object(lp, "_tool", lambda n: None if n == "pkexec" else real(n)):
            self.says("pkexec is missing", lp.add, self.found())

    def test_addresses_and_drivers_that_are_not(self):
        for uri in ("file:///etc/passwd", "-E", "beh:/1/2", "ipp://a b/", "ipp://a/\n-x", "socket", "", "ipp:"):
            self.says("not the address", lp.add, self.found(uri), driver=GENERIC)
        for driver in ("-E", "", "a\nb"):
            self.says("no such driver", lp.add, self.found(), driver=driver)
        self.says("needs a driver", lp.add, self.found("socket://127.0.0.1:%d" % closed_port()))
        self.assertEqual(asked(), [])
        self.says("did not work", lp.add, self.found(), driver="nothing.ppd")
        self.assertEqual(lp.printers(), [])

    def test_removing(self):
        name, other = lp.add(self.found()), self.old()
        lp.set_options(name, {"PageSize": "A5"})
        lp.remove(name)
        self.assertEqual([(p.name, p.default) for p in lp.printers()], [(other, False)])
        self.assertEqual(lp._own_choices(), (None, {}))      # the next one of this name starts anew
        for wrong in (name, "-E", "", "a b", "../x", None):
            self.says("no such printer", lp.remove, wrong)
            self.says("no such printer", lp.resume_printer, wrong)
        self.assertEqual(len(lp.printers()), 1)              # resuming has not made one

    def test_resuming(self):
        name = self.old()
        admin("cupsdisable", name)
        admin("cupsreject", name)
        p = self.printer(name)
        self.assertEqual((p.state, p.accepting, lp.state_text(p)), ("stopped", False, "Stopped"))
        self.says("does not accept", lp.test_page, name)
        lp.resume_printer(name)
        p = self.printer(name)
        self.assertEqual((p.state, p.accepting), ("idle", True))


class Finding(Case):
    def network(self, *services, status=0):
        """What ippfind finds: a stand-in that runs what it is told for each, as the real one does."""
        write("services", json.dumps(services))
        write("bin/ippfind", """#!/usr/bin/python3 -I
import json, re, subprocess, sys
args = sys.argv[sys.argv.index("-x") + 1:-1]
for one in json.load(open(%r)):
    subprocess.run([re.sub("{(.*?)}", lambda m: one.get(m[1], ""), a) for a in args])
sys.exit(%d)
""" % (path("services"), status))
        os.chmod(path("bin/ippfind"), 0o755)
        self.addCleanup(lambda: os.path.exists(path("bin/ippfind")) and os.unlink(path("bin/ippfind")))

    @staticmethod
    def service(name, host="jet.local", scheme="ipp", port=631, **txt):
        txt = {"ty": "Acme Jet 100", "rp": "ipp/print", "pdl": "image/urf,image/jpeg", **txt}
        # CUPS 2.4 has the "=" there
        return {"service_name": name, "service_scheme": "=" + scheme, "service_domain": "local", "service_hostname": host,
                "service_port": str(port), "service_uri": "%s://%s:%d/%s" % (scheme, host, port, txt["rp"]),
                **{"txt_" + k: v for k, v in txt.items()}}

    def test_what_is_on_the_network(self):
        s, here = self.service, socket.gethostname()
        self.network(s("Acme Jet 100", scheme="ipps"), s("Acme Jet 100"), s("Acme Jet 100 (2)", "jet2.local"),
                     s("Only safe", "safe.local", "ipps"), s("Old", "old.local", pdl="application/postscript", ty=""),
                     s("HP USB", "localhost", port=60000), s("Mine", here + ".local", rp="printers/mine"),
                     s("Theirs", "pc.local", rp="printers/theirs", ty="", usb_mfg="HP", usb_mdl="Desk 1"))
        self.assertEqual(lp.discover(1), [
            lp.Found("Acme Jet 100", "ipp://Acme%20Jet%20100._ipp._tcp.local/", "network", "Acme Jet 100", True),
            lp.Found("Acme Jet 100 (2)", "ipp://Acme%20Jet%20100%20%282%29._ipp._tcp.local/", "network", "Acme Jet 100",
                     True),
            lp.Found("HP USB", "ipp://HP%20USB._ipp._tcp.local/", "usb", "Acme Jet 100", True),
            lp.Found("Old", "ipp://Old._ipp._tcp.local/", "network", "", False),
            lp.Found("Only safe", "ipps://Only%20safe._ipps._tcp.local/", "network", "Acme Jet 100", True),
            lp.Found("Theirs", "ipp://Theirs._ipp._tcp.local/", "network", "HP Desk 1", True)])
        self.assertEqual(asked(), [])

    def test_hostile_names_are_text(self):
        names = ["<b>x</b>\n\"'", "-E", "{txt_rp}", "a/../?b#c%41", "Ñandú " + "é" * 25, "\u202egnp"]
        self.network(*(self.service(n, "h%d.local" % i) for i, n in enumerate(names)))
        got = lp.discover(1)
        self.assertEqual(len(got), len(names))
        for f in got:
            self.assertRegex(f.uri, r"^ipp://[A-Za-z0-9%._~-]+\._ipp\._tcp\.local/$")
            self.assertNotRegex(f.label, r"[\n\u202e]")
        self.assertEqual({lp._service(f.uri) for f in got}, {n.lower() for n in names})

    def test_not_those_already_set_up(self):
        def there():
            return [f.label for f in lp.discover(1)]
        host, port = "localhost", int(JET.split(":")[2].split("/")[0])
        self.network(self.service("By address", host, port=port), self.service("By name", "b.local"),
                     self.service("By uuid", "c.local", uuid="e3248000-80ce-11db-8000-b05216232346"))
        self.assertEqual(there(), ["By address", "By name", "By uuid"])
        lp.add(self.found())
        self.assertEqual(there(), ["By name", "By uuid"])
        for uri in ("ipp://By%20name._ipp._tcp.local/",
                    "ipp://Other._ipp._tcp.local/?uuid=e3248000-80ce-11db-8000-b05216232346"):
            lp.add(self.found(uri), driver=GENERIC)
        self.assertEqual(there(), [])
        self.assertTrue(lp._keys("dnssd://By%20name._ipp._tcp.local/") & lp._keys("ipp://By%20name._ipp._tcp.local/"))

    def test_one_added_by_its_address_is_known_by_another(self):
        port = int(JET.split(":")[2].split("/")[0])
        uuid = cups.Connection("localhost", port).getPrinterAttributes(uri=JET)["printer-uuid"].removeprefix("urn:uuid:")
        self.network(self.service("Acme Jet 100", "jet.local", uuid=uuid), self.service("Other", "o.local"))
        host = JET.split("/")[2]
        by_ip = "ipp://127.0.0.1:%d/ipp/print" % port
        self.assertIsNone(lp.probe(host)[0].queue)
        name = lp.add(self.found(by_ip))
        self.assertEqual([f.label for f in lp.discover(1)], ["Other"])
        write("devices", "Device: uri = dnssd://Acme%%20Jet%%20100._ipp._tcp.local/?uuid=%s\n        class = network\n"
              "        info = Acme Jet 100\n" % uuid)
        self.assertEqual(lp.discover_all(), [])
        self.assertEqual([lp.probe(a)[0].queue for a in (host, by_ip)], [name, name])
        lp.remove(name)
        # and one set up from the network, when its address is typed
        name = lp.add(self.found("ipp://Acme%20Jet%20100._ipp._tcp.local/"), driver=GENERIC)
        ask = lp._ask           # this printer does not say its name there, as others do
        with mock.patch.object(lp, "_ask", lambda *a: {**ask(*a), "printer-dns-sd-name": "Acme Jet 100"}):
            self.assertEqual(lp.probe(host)[0].queue, name)

    def test_a_queue_made_for_a_while_is_not_one_set_up(self):
        lp.add(self.found())
        with mock.patch.object(lp, "_connect") as connect:
            connect.return_value = mock.Mock(getPrinters=cups.Connection().getPrinters, getDefault=lambda: None,
                                             getPrinterAttributes=lambda *a, **k: {"printer-is-temporary": True})
            self.assertEqual(lp.printers(), [])

    def test_nothing_and_no_avahi(self):
        self.network(status=1)
        self.assertEqual(lp.discover(1), [])
        self.network(status=2)
        self.says("could not be searched", lp.discover, 1)

    def test_the_deep_search(self):
        def device(uri, cls="network", info="", model="Unknown", ident=""):
            return ("Device: uri = %s\n        class = %s\n        info = %s\n        make-and-model = %s\n"
                    "        device-id = %s\n        location = \n" % (uri, cls, info, model, ident))
        lp.add(self.found("socket://10.0.0.9:9100"), driver=GENERIC)
        write("devices", device("usb://Acme/Old%20Laser?serial=1", "direct", "Acme Old <b>Laser</b>",
                                ident="MFG:Acme;CMD:PS;MDL:Old Laser;") +
              device("dnssd://Jet._ipps._tcp.local/?uuid=e3248000-80ce-11db-8000-b05216232346", info="Jet") +
              device("dnssd://Jet._ipp._tcp.local/?uuid=e3248000-80ce-11db-8000-b05216232346", info="Jet",
                     model="Acme Jet - IPP Everywhere") +
              device("dnssd://Older._pdl-datastream._tcp.local/", info="Older", model="Acme 1") +
              device("file:///etc/passwd", "direct", "Bad") + device("lpd") + device("socket://10.0.0.9:9100") +
              device("serial:/dev/ttyS0?baud=115200", "serial", "Serial Port #1"))
        self.assertEqual(lp.discover_all(), [
            lp.Found("Jet", "ipp://Jet._ipp._tcp.local/", "network", "Acme Jet", True),
            lp.Found("Acme Old <b>Laser</b>", "usb://Acme/Old%20Laser?serial=1", "usb", "Acme Old Laser", False),
            lp.Found("Older", "dnssd://Older._pdl-datastream._tcp.local/", "network", "Acme 1", False),
            lp.Found("Serial Port #1", "serial:/dev/ttyS0?baud=115200", "other", "", False)])
        self.assertRegex(asked()[-1], r"^\S*/lpinfo -h \S+ --timeout \d+ -l -v$")

    def test_what_answers_at_an_address(self):
        host = JET.split("/")[2]
        jet = lp.Found("Acme Jet 100", JET, "network", "Acme Jet 100", True)
        for address in (JET, host, " %s " % host, "ipp://" + host):
            self.assertEqual(lp.probe(address), [jet], address)
        port = Listener(self).port
        self.assertEqual(lp.probe("socket://127.0.0.1:%d" % port),
                         [lp.Found("127.0.0.1", "socket://127.0.0.1:%d" % port, "network", "", False)])
        self.assertEqual(lp.probe("127.0.0.1:%d" % closed_port()), [])
        mute, start = Listener(self), time.monotonic()
        with mock.patch.object(lp, "ASK_LIMIT", 2):
            self.assertEqual(lp.probe("127.0.0.1:%d" % mute.port), [])
        self.assertLess(time.monotonic() - start, 5)
        self.says("There is no", lp.probe, "nobody.invalid")

    def test_a_text_with_its_language(self):
        # as a real Brother says its model
        said = {"printer-make-and-model": {"language": "en", "string": "Brother T"},
                "document-format-supported": "image/urf"}
        answer = plistlib.dumps({"Tests": [{"StatusCode": "successful-ok", "ResponseAttributes": [said],
                                            "RequestAttributes": [{"printer-uri": "ipp://x/"}]}]}).decode()
        with mock.patch.object(lp, "_run", lambda *a: (0, answer, "")), \
                mock.patch.object(lp, "_open_ports", lambda host, ports: [631]):
            self.assertEqual(lp.probe("10.1.2.3"),
                             [lp.Found("Brother T", "ipp://10.1.2.3/ipp/print", "network", "Brother T", True)])

    def test_a_host_with_only_an_old_port(self):
        with mock.patch.object(lp, "_open_ports", lambda host, ports: [9100, 515]):
            self.assertEqual([f.uri for f in lp.probe("10.1.2.3")], ["socket://10.1.2.3:9100"])
            self.assertEqual([f.uri for f in lp.probe("http://10.1.2.3/page")], ["socket://10.1.2.3:9100"])
        with mock.patch.object(lp, "_open_ports", lambda host, ports: [515]):
            self.assertEqual([f.uri for f in lp.probe("fe80::1")], ["lpd://[fe80::1]/"])

    def test_what_is_no_address(self):
        for wrong in ("", " ", "-h", "a b", "file:///etc/passwd", "usb://x/y", "ipp://user:word@host/", "a;b", "$(id)",
                      "host:port", "ipp://", "x" * 600, "a\nb"):
            with self.subTest(wrong[:20]):
                self.says("not an address", lp.probe, wrong)

    def test_how_a_printer_is_by_asking_it(self):
        p = IDLE._replace(uri=JET)
        self.assertEqual(lp.health(p), [])
        self.assertEqual(lp.health(p._replace(uri=JET.replace("/ipp/print", "/nothing"))), [])      # it answers, all the same
        self.assertEqual(lp.health(p._replace(uri="ipp://127.0.0.1:%d/ipp/print" % closed_port())), ["offline"])
        with mock.patch.object(lp, "_run") as run:      # one that prints is left alone, and the rest cannot be asked
            for other in (p._replace(state="printing"), p._replace(state="stopped"), p._replace(accepting=False),
                          p._replace(uri="socket://127.0.0.1:9100"), p._replace(uri="usb://Acme/Jet"),
                          p._replace(uri="ipp://a b/")):
                self.assertIsNone(lp.health(other), other)
            run.assert_not_called()
        said = dict(StatusCode="successful-ok", RequestAttributes=[{"printer-uri": JET}], ResponseAttributes=[
            {"printer-state-reasons": ["media-empty-error", "marker-supply-low\nwarning"]}])
        with mock.patch.object(lp, "_run", return_value=(0, plistlib.dumps({"Tests": [said]}).decode(), "")) as run:
            self.assertEqual(lp.health(p._replace(uri="dnssd://Jet._ipp._tcp.local/?uuid=1")),
                             ["media-empty-error", "marker-supply-low warning"])
            self.assertIn("ipp://Jet._ipp._tcp.local/", run.call_args[0][0])
        with mock.patch.object(lp, "_tool", return_value=None):
            self.assertIsNone(lp.health(p))

    def test_a_silent_one_does_not_keep_it_waiting(self):
        with socket.create_server(("127.0.0.1", 0)) as mute, mock.patch.object(lp, "HEALTH_LIMIT", 1):
            begun = time.monotonic()
            self.assertEqual(lp.health(IDLE._replace(uri="ipp://127.0.0.1:%d/" % mute.getsockname()[1])), ["offline"])
            self.assertLess(time.monotonic() - begun, 3)

    def test_who_leaves_stops_the_question(self):
        with socket.create_server(("127.0.0.1", 0)) as mute:
            stop, said = lp.Stop(), []
            p = IDLE._replace(uri="ipp://127.0.0.1:%d/ipp/print" % mute.getsockname()[1])
            t = threading.Thread(target=lambda: said.append(lp.health(p, stop)))
            t.start()
            mute.settimeout(5)
            asking, _who = mute.accept()
            with asking:
                begun = time.monotonic()
                stop.now()
                asking.settimeout(3)
                while asking.recv(65536):       # until it hangs up, whatever it had said
                    pass
                t.join(3)
                self.assertFalse(t.is_alive())
                self.assertLess(time.monotonic() - begun, 2)
            mute.settimeout(.5)
            self.assertRaises(TimeoutError, mute.accept)        # nor does it ask in another way
            self.assertIsNone(lp.health(p, stop))

    def test_drivers(self):
        got = lp.drivers("  GENERIC pcl ")
        self.assertTrue(got)
        self.assertTrue(all("generic" in label.lower() and "pcl" in label.lower() for _id, label in got))
        self.assertEqual(lp.drivers("no such maker"), [])
        self.assertGreater(len(lp.drivers("")), len(got))


class Choosing(Case):
    def test_the_default_is_the_users(self):
        first, second = lp.add(self.found()), self.old()
        self.assertTrue(self.printer(first).default)
        before = len(asked())
        lp.set_default(second)
        self.assertEqual([p.name for p in lp.printers() if p.default], [second])
        self.assertEqual(len(asked()), before)
        self.assertIsNone(cups.Connection().getDefault())       # the server's has not changed
        out = subprocess.run(["lpstat", "-d"], capture_output=True, text=True, env=dict(os.environ, LC_ALL="C")).stdout
        self.assertIn(second, out)
        self.says("no such printer", lp.set_default, "nobody")

    def test_the_options_of_a_driverless_printer(self):
        name = lp.add(self.found())
        got = collections.OrderedDict((o.key, o) for o in lp.options(name))
        self.assertEqual(list(got), ["PageSize", "ColorModel", "Duplex", "cupsPrintQuality", "MediaType"])
        self.assertEqual(got["ColorModel"][1:], ("Color", [("RGB", "Color"), ("Gray", "Black and white")], "RGB"))
        self.assertEqual([v for v, _l in got["Duplex"].choices], ["None", "DuplexNoTumble", "DuplexTumble"])
        self.assertIn(("Env10", "Envelope No. 10"), got["PageSize"].choices)
        self.assertIn(("4x6.Borderless", "4 × 6 in, no margins"), got["PageSize"].choices)
        self.assertIn(("Stationery", "Plain paper"), got["MediaType"].choices)
        before = len(asked())
        lp.set_options(name, {"ColorModel": "Gray", "Duplex": "DuplexNoTumble"})
        lp.set_options(name, {"PageSize": "A5"})
        now = {o.key: o.current for o in lp.options(name)}
        self.assertEqual((now["ColorModel"], now["Duplex"], now["PageSize"]), ("Gray", "DuplexNoTumble", "A5"))
        self.assertEqual(len(asked()), before)                  # no password
        for wrong in ({"ColorModel": "Pink"}, {"-E": "x"}, {"PageSize": "A4 -o x=y"}):
            self.says("does not offer", lp.set_options, name, wrong)

    def test_only_what_the_printer_offers(self):
        name = self.old()
        keys = [o.key for o in lp.options(name)]
        self.assertIn("PageSize", keys)
        self.assertNotIn("MediaType", keys)
        admin("lpadmin", "-p", "raw", "-v", "socket://127.0.0.1:9", "-E")
        self.assertEqual(lp.options("raw"), [])

    def test_reading_what_lpoptions_wrote(self):
        self.old("One")
        subprocess.run(["lpoptions", "-p", "One", "-o", "a='b c'", "-o", r"d='e\"f'", "-o", "PageSize=A4"], check=True,
                       stdout=subprocess.DEVNULL)
        subprocess.run(["lpoptions", "-p", "One/draft", "-o", "PageSize=A5"], check=True, stdout=subprocess.DEVNULL)
        subprocess.run(["lpoptions", "-d", "One"], check=True, stdout=subprocess.DEVNULL)
        default, chosen = lp._own_choices()
        self.assertEqual(default, "One")
        self.assertEqual(chosen["one"], {"a": "b c", "d": 'e"f', "PageSize": "A4"})


class Printing(Case):
    def test_the_test_page_arrives_as_chosen(self):
        name = lp.add(self.found())
        lp.set_options(name, {"ColorModel": "Gray", "Duplex": "DuplexNoTumble", "PageSize": "A5"})
        start = time.time()
        number = lp.test_page(name)
        job = self.job(number)
        self.assertEqual((job.title, job.printer), ("Test page", name))
        self.assertGreater(job.size, 0)
        self.assertLess(abs(job.created - start), 5)
        until(lambda: self.job(number) is None, 40)
        self.assertEqual(cups.Connection().getJobAttributes(number)["job-state"], cups.IPP_JOB_COMPLETED)
        with open(path("out/printer"), errors="replace") as f:
            log = f.read()
        for sent in ("print-color-mode (keyword) monochrome", "sides (keyword) two-sided-long-edge",
                     "media-col (collection) {media-size={x-dimension=14800 y-dimension=21000}"):
            self.assertIn(sent, log)
        printed = os.listdir(path("printer"))
        self.assertEqual(len(printed), 1, printed)
        with open(path("printer/" + printed[0]), "rb") as f:
            head = f.read(16)
        self.assertEqual((head[:8], head[12], head[14]), (b"UNIRAST\0", 8, 3))     # 8 bits of grey, the long edge

    def test_a_job_held_resumed_and_cancelled(self):
        laser = Listener(self)
        name = self.old(port=laser.port)
        admin("cupsdisable", name)
        number = lp.test_page(name)
        self.assertEqual(self.job(number).state, "pending")
        self.assertEqual(lp.job_text(self.job(number)), "Waiting: the printer is stopped")
        lp.hold(number)
        self.assertEqual((self.job(number).state, lp.job_text(self.job(number))), ("held", "On hold"))
        lp.resume_printer(name)
        time.sleep(1)
        self.assertEqual((self.job(number).state, laser.got), ("held", b""))
        lp.release(number)
        until(lambda: self.job(number) is None, 30)
        self.assertTrue(laser.got.startswith(b"%!PS") or b"%!PS" in laser.got, laser.got[:40])
        lp.retry(number)                                # again, one that has finished
        size = len(laser.got)
        until(lambda: len(laser.got) > size and self.job(number) is None, 30)
        other = lp.test_page(name)
        lp.hold(other)
        lp.cancel(other)
        until(lambda: self.job(other) is None)
        self.says("cannot be done now", lp.cancel, other)
        for call in (lp.hold, lp.release, lp.cancel, lp.retry):
            self.says("not there any more", call, 99999)

    def test_a_printer_that_is_off(self):
        port = closed_port()
        name = lp.add(self.found("ipp://127.0.0.1:%d/ipp/print" % port), driver=GENERIC)
        for language in ("C", "es_CL.UTF-8"):
            with self.subTest(language), mock.patch.dict(os.environ, LC_ALL=language, LANG=language):
                lp._silent.cache_clear()
                self.addCleanup(lp._silent.cache_clear)
                # a program of its own: libcups keeps the language it had at first
                out = subprocess.run(["lp", "-d", name, "/usr/share/cups/data/testprint"], capture_output=True, text=True,
                                     check=True).stdout
                number = int(re.search(r"-(\d+)\b", out)[1])
                p = until(lambda: self.printer(name).message and self.printer(name), 20)
                self.assertEqual((p.state, lp.state_text(p)), ("printing", "Off or not answering"), p)
                lp.retry(number)
                until(lambda: self.job(number).state == "printing", 20)
                lp.cancel(number)
                until(lambda: self.job(number) is None and self.printer(name).state == "idle", 20)

    def test_only_this_users_jobs(self):
        name = self.old()
        admin("cupsdisable", name)
        mine = lp.test_page(name)
        subprocess.run(["lp", "-d", name, "/usr/share/cups/data/testprint"], check=True, capture_output=True,
                       env=dict(os.environ, CUPS_USER="somebody"))
        self.assertEqual(len(cups.Connection().getJobs(which_jobs="not-completed")), 2)
        self.assertEqual([j.id for j in lp.jobs()], [mine])


class Server(Case):
    def test_it_stops_and_comes_back(self):
        name = lp.add(self.found())
        self.assertEqual(lp.server_state(), "running")
        self.addCleanup(subprocess.run, [path("server"), "start"])
        subprocess.run([path("server"), "stop"], check=True)
        self.assertEqual(lp.server_state(), "stopped")
        for call in (lp.printers, lp.jobs, lambda: lp.options(name), lambda: lp.test_page(name), lambda: lp.cancel(1),
                     lambda: lp.add(self.found())):
            self.says("is not running", call)
        real = lp._tool
        with mock.patch.object(lp, "_tool", lambda n: None if n == "cupsd" else real(n)):
            self.assertEqual(lp.server_state(), "missing")
        ran = []

        def started(args):
            ran.append(args)
            subprocess.run([path("server"), "start"], check=True)
        with mock.patch.object(lp, "_admin", started):
            lp.start_server()
        self.assertEqual(ran, [["systemctl", "enable", "--now", "cups.service"]])
        self.assertEqual([p.name for p in lp.printers()], [name])

    def test_installing(self):
        for family, first in (("debian", "env"), ("fedora", "dnf"), ("suse", "zypper"), ("arch", "pacman")):
            with mock.patch.object(lp.lumen_distro, "family", lambda f=family: f), \
                    mock.patch.object(lp, "_admin") as admin_:
                lp.install_server()
                (command,), _kw = admin_.call_args
                self.assertEqual(command[0], first)
                self.assertIn("cups", command)
                self.assertFalse(any("pycups" in c or c == "python3-cups" for c in command))
        with mock.patch.object(lp.lumen_distro, "family", lambda: None):
            self.says("Install the package cups", lp.install_server)


class Words(unittest.TestCase):
    def test_states(self):
        for state, reasons, message, accepting, text in (
                ("idle", [], "", True, "Ready"), ("printing", [], "", True, "Printing"),
                ("printing", ["cups-waiting-for-job-completed", "com.acme-thing"], "Printing.", True, "Printing"),
                ("idle", ["media-empty-error", "marker-supply-low-warning"], "", True, "Out of paper"),
                ("printing", ["toner-low-warning"], "", True, "Printing. Little toner left"),
                ("stopped", ["paused"], "", True, "Stopped"),
                ("stopped", ["media-jam", "cover-open"], "", True, "Stopped. Paper jam"),
                ("idle", ["offline-report"], "", True, "Off or not answering"),
                ("printing", [], "The printer is not responding.", True, "Off or not answering"),
                ("idle", [], "The printer is not responding.", True, "Ready"),
                ("idle", [], "", False, "It does not accept jobs")):
            p = IDLE._replace(state=state, reasons=reasons, message=message, accepting=accepting)
            self.assertEqual(lp.state_text(p), text, p)

    def test_the_condition_goes_with_the_words(self):
        for state, reasons, message, accepting, word in (
                ("idle", [], "", True, "ready"), ("printing", [], "", True, "printing"),
                ("idle", ["marker-supply-low-warning"], "", True, "ready"),
                ("idle", ["media-empty-error"], "", True, "paper"), ("printing", ["media-jam"], "", True, "attention"),
                ("idle", ["output-area-full"], "", True, "attention"),
                ("idle", ["input-tray-missing"], "", True, "attention"),
                ("idle", ["marker-waste-full"], "", True, "attention"),
                ("idle", ["media-needed"], "", True, "paper"),
                ("printing", ["marker-supply-empty"], "", True, "ink"), ("idle", ["door-open"], "", True, "cover"),
                ("idle", ["offline"], "", True, "off"),
                ("printing", [], "The printer is not responding.", True, "off"),
                ("printing", ["connecting-to-device"], "", True, "printing"),
                ("idle", ["connecting-to-device"], "", True, "ready"),
                ("printing", ["cups-missing-filter"], "", True, "fault"),
                ("stopped", ["media-empty"], "", True, "fault"), ("idle", [], "", False, "fault")):
            p = IDLE._replace(state=state, reasons=reasons, message=message, accepting=accepting)
            self.assertEqual(lp.condition(p), word, p)

    def test_how_it_is_reached(self):
        for uri, model, how in (("ipp://Brother%20DCP-T510W._ipp._tcp.local/", "Brother DCP-T510W", "wifi"),
                                ("ipp://10.0.0.9/ipp/print", "HP LaserJet MFP M479fdw", "wifi"),
                                ("socket://10.0.0.9", "HP LaserJet 1020", "network"),
                                ("ipp://10.0.0.9/", "Kyocera TASKalfa 3252ci", "network"),
                                ("usb://Brother/DCP-T510W", "Brother DCP-T510W", "usb"),
                                ("ipp://Brother%20DCP-T510W%20%28USB%29._ipp._tcp.local/", "Brother DCP-T510W", "usb"),
                                ("ipp://localhost:60000/ipp/print", "HP DeskJet 2700w", "usb"),
                                ("serial:/dev/ttyS0", "Old", None)):
            self.assertEqual(lp.link(IDLE._replace(uri=uri, model=model)), how, uri)

    def test_the_common_papers_come_first(self):
        names = ["215x345mm", "A4", "A4.Borderless", "Env10", "Env10.Borderless", "Letter", "Letter.Borderless", "4x6"]
        self.assertEqual(sorted(names, key=lp._paper_place), [
            "Letter", "A4", "215x345mm", "4x6", "Env10", "Letter.Borderless", "A4.Borderless", "Env10.Borderless"])

    def test_jobs(self):
        for state, reasons, text in (("pending", [], "Waiting"), ("held", ["job-hold-until-specified"], "On hold"),
                                     ("printing", ["job-printing"], "Printing"), ("stopped", [], "It stopped"),
                                     ("stopped", ["resources-are-not-ready"], "It failed. It will be tried again"),
                                     ("held", ["cups-held-for-authentication"], "Waiting for a password")):
            self.assertEqual(lp.job_text(WAITING._replace(state=state, reasons=reasons)), text)

    def test_the_paper_that_is_loaded(self):
        ppd = "".join("*Default%s: A4\n" % k for k in ("PageSize", "PageRegion", "ImageableArea", "PaperDimension")) + \
            '*DefaultDuplex: None\n*PaperDimension A4: "595.27 841.88"\n' \
            '*PaperDimension Letter.Borderless/L: "612 792"\n*PaperDimension Letter/US Letter: "612 792"\n'
        letter = ppd.replace(": A4\n", ": Letter\n")
        for ready, want in ((["na_letter_8.5x11in"], letter), (["na_legal_8.5x14in", "na_letter_8.5x11in"], letter),
                            (["na_letter_8.5x11in", "iso_a4_210x297mm"], ppd), ([], ppd), (["odd", "x_0x0mm"], ppd)):
            self.assertEqual(lp._with_loaded_paper(ppd, ready), want, ready)
        self.assertEqual(lp._with_loaded_paper("odd", ["na_letter_8.5x11in"]), "odd")

    def test_the_two_edges_are_told_apart_in_few_letters(self):
        whole = {v: lp._choice_label("Two sides", v, "") for v in ("None", "DuplexNoTumble", "DuplexTumble")}
        self.assertEqual([lp.brief(v, label) for v, label in whole.items()], ["One side", "Long edge", "Short edge"])
        self.assertEqual(lp.brief("Letter.Borderless", "Letter, no margins"), "Letter, no margins")

    def test_what_a_printer_calls_its_choices(self):
        # as cups-filters describes a Brother DCP-T510W; its UTF-8 comes read as Latin-1
        for option, value, text, label in (
                ("Paper", "3.5x5.Borderless", "3.5 x 5\u00e2\u0080\u00b3 (Borderless)", "3.5 × 5 in, no margins"),
                ("Paper", "3.5x5", "", "3.5 × 5 in"),
                ("Paper", "Odd", "5\u00e2\u0080\u00b3 card", "5″ card"),
                ("Paper", "Odd", "Größe", "Größe"),
                ("Paper type", "Com.brother.bp71", "Com.brother.bp71", "Brother BP71"),
                ("Paper type", "ThickPaper", "", "Thick Paper")):
            self.assertEqual(lp._choice_label(option, value, text), label)


if __name__ == "__main__":
    unittest.main()
