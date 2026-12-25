"""The window itself, on the fake module of fake/: run on Xvfb, with the program's path as argument."""
import os, subprocess, sys, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "fake"))
os.environ.pop("FAKE_PRINT", None)
import lumen_printers as fake          # the program then finds this one already loaded
from unittest import mock
from helpers import button, inside, load, run_for, seen, until

program = load(sys.argv.pop(1))
GLib, Gtk = program.GLib, program.Gtk
_ = program._
Found, Job, Option = fake.Found, fake.Job, fake.Option
NEAR = Found("EPSON ET-2850", "ipp://epson.local/ipp/print", "network", "EPSON ET-2850", True)
OLD = Found("Samsung ML-1660", "usb://Samsung/ML-1660", "usb", "Samsung ML-1660", False)


class Case(unittest.TestCase):
    def setUp(self):
        fake.reset()
        self.addCleanup(fake.reset)

    def open(self):
        self.window = program.Printers()
        self.addCleanup(self.window.destroy)
        self.assertTrue(until(lambda: self.window.server is not None and not self.window.nearby.busy))
        return self.window

    def notice(self):
        return self.window.notice_text.get_text() if self.window.notice_bar.get_visible() else ""

    def idle(self):
        self.assertTrue(until(lambda: not self.window.busy and not self.window.state.busy
                              and not self.window.nearby.busy))

    def press(self, widget, text):
        button(widget, text).clicked()

    def pointer(self, widget, *what):
        """The real pointer on widget, with xdotool; it lets the window live meanwhile."""
        run_for(100)
        _ok, x, y = widget.get_window().get_origin()
        a = widget.get_allocation()
        if widget.get_has_window():
            a.x = a.y = 0
        p = subprocess.Popen(["xdotool", "mousemove", str(x + a.x + a.width // 2), str(y + a.y + a.height // 2),
                              *map(str, what)])
        self.assertTrue(until(lambda: p.poll() is not None))
        run_for(100)
        self.idle()

    def sheet(self):
        self.assertTrue(until(lambda: self.window.sheets and self.window.sheets[-1].get_mapped()))
        return self.window.sheets[-1]


class Shown(Case):
    def test_a_printer_with_its_state_and_the_default_mark(self):
        fake.printer_list += [fake.printer("a", "Kitchen", default=True), fake.printer("b", "Office", "stopped")]
        w = self.open()
        a, b = w.printer_lines.lines["a"], w.printer_lines.lines["b"]
        self.assertIn(_("Default"), seen(a))
        self.assertNotIn(_("Default"), seen(b))
        self.assertNotIn(_("Make default"), seen(a))
        self.assertNotIn(_("Resume"), seen(a))
        self.assertIn(_("Resume"), seen(b))
        self.assertIn(fake.state_text(fake.printer_list[1]), seen(b))

    def test_names_are_text_in_one_line(self):
        bad = '<b>"x"</b> &amp;\nsecond\u202e line' + "y" * 300
        fake.printer_list.append(fake.printer("a", bad))
        fake.near.append(NEAR._replace(label=bad))
        fake.job_list.append(Job(1, bad, "a", "pending", [], 10, 0))
        w = self.open()
        for lines in (w.printer_lines, w.found_lines, w.job_lines):
            line, = lines.lines.values()
            text = line.title.get_text()
            self.assertTrue(text.startswith('<b>"x"</b> &amp; second line'), text)
            self.assertEqual(line.title.get_layout().get_line_count(), 1)
        self.assertLessEqual(w.get_allocated_width(), 760)

    def test_two_of_the_same_model_are_told_apart(self):
        fake.printer_list += [fake.printer("one", "Brother"), fake.printer("two", "Brother")]
        fake.near += [NEAR, NEAR._replace(uri="ipp://other.local/ipp/print")]
        w = self.open()
        for name in ("one", "two"):
            self.assertIn(name, w.printer_lines.lines[name].detail.get_text())
        for uri in (f.uri for f in fake.near):
            self.assertIn(uri, w.found_lines.lines[uri].detail.get_text())
        for uri in (f.uri for f in fake.near):
            w.found_lines.lines[uri].button.clicked()
            self.idle()
        self.assertEqual([a[0].uri for a in fake.asked("add")], [f.uri for f in fake.near])
        self.assertEqual(len(w.printer_lines.lines), 4)

    def test_what_to_do_when_there_is_nothing(self):
        w = self.open()
        for card in (w.no_printers, w.nothing_found, w.no_jobs):
            self.assertTrue(card.get_mapped())
        fake.printer_list.append(fake.printer("a"))
        w.refresh()
        self.idle()
        self.assertFalse(w.no_printers.get_visible())

    def test_looking_again_keeps_the_lines_the_keyboard_and_the_scroll(self):
        fake.printer_list += [fake.printer("p%d" % i) for i in range(12)]
        w = self.open()
        line = w.printer_lines.lines["p5"]
        line.options.grab_focus()
        run_for(100)
        place = w.scroll.get_vadjustment()
        place.set_value(300)
        fake.printer_list[5] = fake.printer("p5", state="stopped")
        fake.printer_list.append(fake.printer("new"))
        w.refresh()
        self.idle()
        run_for(100)
        self.assertIs(w.printer_lines.lines["p5"], line)
        self.assertTrue(line.resume.get_mapped())
        self.assertIs(w.get_focus(), line.options)
        self.assertEqual(place.get_value(), 300)

    def test_tab_brings_what_it_reaches_into_view(self):
        fake.printer_list += [fake.printer("p%d" % i) for i in range(12)]
        w = self.open()
        run_for(100)
        w.printer_lines.lines["p11"].options.grab_focus()
        self.assertTrue(until(lambda: w.scroll.get_vadjustment().get_value() > 0))

    def test_it_looks_again_by_itself(self):
        w = self.open()
        fake.printer_list.append(fake.printer("a"))
        self.assertTrue(until(lambda: "a" in w.printer_lines.lines, 6000))


class Waiting(Case):
    def test_the_window_lives_while_cups_does_not_answer(self):
        gate = fake.hold_back("printers")
        self.window = program.Printers()
        self.addCleanup(self.window.destroy)
        beats = []
        timer = GLib.timeout_add(20, lambda: beats.append(1) or True)
        run_for(500)
        GLib.source_remove(timer)
        self.assertGreater(len(beats), 10)
        self.assertEqual(self.window.stack.get_visible_child_name(), "waiting")
        gate.set()
        self.assertTrue(until(lambda: self.window.stack.get_visible_child_name() == "main"))

    def test_an_answer_from_before_an_action_is_dropped(self):
        fake.printer_list.append(fake.printer("a"))
        w = self.open()
        self.idle()
        gate = fake.hold_back("printers")
        looks = len(fake.asked("printers"))
        w.refresh()
        self.assertTrue(until(lambda: len(fake.asked("printers")) > looks))        # it has the old list
        shown = []
        fill = w.printer_lines.fill
        w.printer_lines.fill = lambda things: shown.append([key for key, _args in things]) or fill(things)
        w.act(("x",), lambda: fake._remove("a"))
        self.assertTrue(until(lambda: not w.busy))
        gate.set()
        self.idle()
        self.assertEqual(shown, [[]])

    def test_only_the_last_question_is_answered(self):
        answers, gate = [], program.threading.Event()
        look = program.Look(lambda answer, error: answers.append(answer))
        look.ask(lambda: gate.wait(5) and "old")
        look.ask(lambda: "older than the next")
        look.ask(lambda: "last")
        gate.set()
        self.assertTrue(until(lambda: answers))
        run_for(100)
        self.assertEqual(answers, ["last"])

    def test_closing_while_looking(self):
        gate = fake.hold_back("printers")
        w = self.window = program.Printers()
        run_for(100)
        w.close()
        self.assertTrue(until(lambda: w.state.closed))
        gate.set()
        run_for(200)

    def test_closing_during_an_action_finishes_it_out_of_sight(self):
        fake.near.append(NEAR)
        w = self.open()
        gate = fake.hold_back("add")
        w.found_lines.lines[NEAR.uri].button.clicked()
        run_for(100)
        w.close()
        self.assertTrue(until(lambda: not w.get_visible()))
        self.assertFalse(w.state.closed)
        gate.set()
        self.assertTrue(until(lambda: w.state.closed))
        self.assertEqual(len(fake.asked("add")), 1)


    def test_leaving_while_the_printer_is_asked_brings_no_password(self):
        fake.near.append(NEAR)
        fake.answers["10.0.0.9"] = [NEAR]
        w = self.open()
        gate = fake.hold_back("describe")
        self.press(w, _("Add by address"))
        sheet = self.sheet()
        sheet.entry.set_text("10.0.0.9")
        sheet.entry.activate()
        self.assertTrue(until(lambda: sheet.lines.lines))
        self.press(sheet.lines, _("Add"))
        sheet.destroy()
        gate.set()
        self.idle()
        self.assertEqual((fake.asked("add"), self.notice()), ([], ""))
        gate = fake.hold_back("describe")
        w.found_lines.lines[NEAR.uri].button.clicked()
        run_for(50)
        w.close()
        self.assertTrue(until(lambda: not w.get_visible()))
        gate.set()
        self.assertTrue(until(lambda: w.state.closed))
        self.assertEqual(fake.asked("add"), [])

    def test_it_comes_back_to_say_what_went_wrong(self):
        fake.near.append(NEAR)
        w = self.open()
        gate = fake.hold_back("add")
        fake.errors["add"] = fake.PrintError("It went off")
        w.found_lines.lines[NEAR.uri].button.clicked()
        run_for(100)
        w.close()
        self.assertTrue(until(lambda: not w.get_visible()))
        gate.set()
        self.assertTrue(until(lambda: w.get_visible() and self.notice() == "It went off"))
        self.idle()
        self.assertTrue(w.found_lines.lines[NEAR.uri].button.get_sensitive())
        w.close()
        self.assertTrue(until(lambda: w.state.closed))

    def test_cups_does_not_answer_any_more(self):
        fake.printer_list.append(fake.printer("a"))
        w = self.open()
        self.idle()
        with mock.patch.object(program, "LATE", 1, create=True):
            gate = fake.hold_back("printers")
            self.assertTrue(until(lambda: "does not answer" in self.notice() or "no responde" in self.notice(), 12000))
            w.notice("")
            run_for(4500)
            self.assertEqual(self.notice(), "")     # said once
            w.fail(w.trouble)
            gate.set()
            self.assertTrue(until(lambda: self.notice() == ""))


class Presses(Case):
    """Clicks and keys as the X server gives them."""

    def jobs(self, *states):
        fake.job_list[:] = [Job(i, "job", "a", s, [], 10, 0) for i, s in enumerate(states)]

    def test_a_double_click_is_one(self):
        fake.printer_list.append(fake.printer("a"))
        self.jobs("pending", "pending", "pending", "pending")
        w = self.open()
        lines = w.job_lines.lines
        for delay in (80, 200, 300):
            with self.subTest(delay):
                double = ("click", "--repeat", 2, "--delay", delay, 1)
                fake.calls.clear()
                self.jobs("pending", "pending", "pending", "pending")
                w.refresh()
                self.idle()
                self.pointer(lines[0].buttons["cancel"], *double)
                self.assertEqual(fake.asked("cancel"), [(0,)])
                self.assertEqual(list(lines), [1, 2, 3])
                run_for(400)
                self.pointer(lines[1].buttons["hold"], *double)
                self.assertEqual((fake.asked("hold"), fake.asked("release")), ([(1,)], []))
                run_for(400)
                self.pointer(w.printer_lines.lines["a"].test, *double)
                self.assertEqual(fake.asked("test_page"), [("a",)])
                run_for(400)

    def test_two_clicks_in_two_places_are_two(self):
        self.jobs("pending", "pending")
        w = self.open()
        a, b = (w.job_lines.lines[i].buttons["hold"] for i in (0, 1))
        self.pointer(a, "click", 1, "mousemove_relative", 0, b.get_allocation().y - a.get_allocation().y, "click", 1)
        self.assertEqual(sorted(fake.asked("hold")), [(0,), (1,)])

    def test_a_key_kept_down_or_pressed_twice_is_one(self):
        self.jobs("pending", "pending", "pending")
        w = self.open()
        w.get_window().focus(0)
        w.job_lines.lines[0].buttons["cancel"].grab_focus()
        self.pointer(w.scroll, "key", "--delay", 150, "Return", "Return", "Return")
        run_for(500)
        self.assertEqual((fake.asked("cancel"), fake.asked("hold")), ([(0,)], []))
        w.job_lines.lines[1].buttons["cancel"].grab_focus()
        self.pointer(w.scroll, "keydown", "Return", "sleep", 1.5, "keyup", "Return")
        run_for(500)
        self.assertEqual((fake.asked("cancel"), fake.asked("hold")), ([(0,), (1,)], []))
        self.pointer(w.scroll, "key", "Return")     # and a new one counts
        run_for(500)
        self.assertEqual(fake.asked("hold"), [(2,)])


class Actions(Case):
    def test_one_that_takes_no_jobs_can_be_put_right(self):
        fake.printer_list.append(fake.printer("a")._replace(accepting=False))
        w = self.open()
        self.press(w.printer_lines.lines["a"], _("Resume"))
        self.idle()
        self.assertEqual(fake.asked("resume_printer"), [("a",)])

    def test_the_dialogs_say_which_of_two_of_the_same_name(self):
        fake.printer_list += [fake.printer("one", "Brother"), fake.printer("two", "Brother"), fake.printer("x", "HP")]
        w = self.open()
        for name, shown in (("one", "Brother (one)"), ("two", "Brother (two)"), ("x", "HP")):
            line = w.printer_lines.lines[name]
            line.remove_.clicked()
            self.assertIn(_("Remove “%s”?") % shown, seen(self.sheet()))
            self.sheet().destroy()
            line.options.clicked()
            self.assertEqual(self.sheet().get_title(), _("Options of “%s”") % shown)
            self.sheet().destroy()

    def test_add_a_driverless_one(self):
        fake.near.append(NEAR)
        w = self.open()
        gate = fake.hold_back("add")
        line = w.found_lines.lines[NEAR.uri]
        line.button.clicked()
        self.assertFalse(line.button.get_sensitive())
        line.button.clicked()
        run_for(50)
        gate.set()
        self.idle()
        self.assertEqual(fake.asked("add"), [(NEAR, None, None)])
        self.assertEqual(list(w.found_lines.lines), [])
        self.assertEqual(len(w.printer_lines.lines), 1)
        self.assertIn(NEAR.label, self.notice())

    def test_the_password_dialog_closed_says_nothing(self):
        fake.near.append(NEAR)
        w = self.open()
        fake.errors["add"] = fake.Cancelled("cancelled")
        line = w.found_lines.lines[NEAR.uri]
        line.button.clicked()
        self.idle()
        self.assertEqual(self.notice(), "")
        self.assertEqual(w.sheets, [])
        self.assertTrue(line.button.get_mapped() and line.button.get_sensitive())

    def test_what_goes_wrong_is_said_and_the_button_comes_back(self):
        fake.printer_list.append(fake.printer("a"))
        w = self.open()
        line = w.printer_lines.lines["a"]
        for error in (fake.PrintError("It is <off>"), ValueError("odd")):
            fake.errors["test_page"] = error
            line.test.clicked()
            self.assertFalse(line.options.get_sensitive())
            self.idle()
            self.assertIn(str(error), self.notice())
            self.assertTrue(line.test.get_sensitive())
        del fake.errors["test_page"]
        line.test.clicked()
        self.idle()
        self.assertEqual(self.notice(), _("A test page was sent to “%s”.") % "a")

    def test_nothing_is_printed_unasked(self):
        fake.scene("full")
        self.open()
        self.idle()
        self.assertEqual({c[0] for c in fake.calls}, {"server_state", "printers", "jobs", "discover"})

    def test_one_question_for_the_password_at_a_time(self):
        fake.printer_list += [fake.printer("a", state="stopped"), fake.printer("b")]
        fake.near.append(NEAR)
        w = self.open()
        gate = fake.hold_back("resume_printer")
        w.printer_lines.lines["a"].resume.clicked()
        self.assertFalse(w.found_lines.lines[NEAR.uri].button.get_sensitive())
        self.assertFalse(w.printer_lines.lines["b"].remove_.get_sensitive())
        self.assertTrue(w.printer_lines.lines["b"].test.get_sensitive())
        gate.set()
        self.idle()
        self.assertTrue(w.found_lines.lines[NEAR.uri].button.get_sensitive())

    def test_the_keyboard_keeps_its_place(self):
        fake.printer_list += [fake.printer("a", default=True), fake.printer("b")]
        w = self.open()
        line = w.printer_lines.lines["b"]
        line.test.grab_focus()
        line.test.clicked()
        self.idle()
        self.assertIs(w.get_focus(), line.test)
        line.default.grab_focus()
        line.default.clicked()          # it goes away: another of the same line has the keyboard
        self.idle()
        self.assertEqual(fake.asked("set_default"), [("b",)])
        self.assertTrue(line.badge.get_mapped())
        self.assertTrue(w.get_focus() and w.get_focus().is_ancestor(line))

    def test_remove_asks_first(self):
        fake.printer_list.append(fake.printer("a"))
        w = self.open()
        w.printer_lines.lines["a"].remove_.clicked()
        sheet = self.sheet()
        self.assertEqual(sheet.get_focus().get_label(), _("Cancel"))
        self.press(sheet, _("Cancel"))
        run_for(100)
        self.assertEqual(fake.asked("remove"), [])
        w.printer_lines.lines["a"].remove_.clicked()
        self.press(self.sheet(), _("Remove"))
        self.idle()
        self.assertEqual(fake.asked("remove"), [("a",)])
        self.assertEqual((w.sheets, list(w.printer_lines.lines)), ([], []))

    def test_the_queue(self):
        fake.job_list += [Job(i, "job", "a", s, [], 10, 0) for i, s in
                          enumerate(("pending", "held", "printing", "stopped"))]
        w = self.open()
        have = {i: [b.get_label() for b in inside(line, Gtk.Button) if b.get_mapped()]
                for i, line in w.job_lines.lines.items()}
        self.assertEqual(have, {0: [_("Hold"), _("Cancel")], 1: [_("Resume"), _("Cancel")], 2: [_("Cancel")],
                                3: [_("Retry"), _("Cancel")]})
        for i, text in ((0, "Hold"), (1, "Resume"), (3, "Retry"), (2, "Cancel")):
            self.press(w.job_lines.lines[i], _(text))
            self.idle()
        self.assertEqual([fake.asked(n) for n in ("hold", "release", "retry", "cancel")], [[(0,)], [(1,)], [(3,)], [(2,)]])
        self.assertEqual(sorted(w.job_lines.lines), [0, 1, 3])


class Finding(Case):
    def test_the_deeper_search_adds_to_what_was_found(self):
        fake.near.append(NEAR)
        fake.deep += [OLD, NEAR._replace(uri="dnssd://same")]
        w = self.open()
        self.press(w, _("Search deeper"))
        self.idle()
        self.assertEqual(list(w.found_lines.lines), [NEAR.uri, OLD.uri])
        w.search()
        self.idle()
        self.assertEqual(list(w.found_lines.lines), [NEAR.uri, OLD.uri])

    def test_a_deeper_search_with_nothing_new_says_so(self):
        fake.near.append(NEAR)
        w = self.open()
        self.press(w, _("Search deeper"))
        self.idle()
        self.assertEqual(self.notice(), _("The deeper search found no other printer."))

    def test_one_that_needs_a_driver_after_all(self):
        fake.answers["10.0.0.9"] = [NEAR]
        fake.driver_list.append(("drv:1", "EPSON ET"))
        w = self.open()
        self.press(w, _("Add by address"))
        sheet = self.sheet()
        sheet.entry.set_text("10.0.0.9")
        sheet.entry.activate()
        self.assertTrue(until(lambda: sheet.lines.lines))
        fake.errors["add"] = fake.NeedsDriver("choose its maker")
        self.press(sheet.lines, _("Add"))
        self.idle()
        self.assertTrue(sheet.gone)
        sheet = self.sheet()
        self.assertIsInstance(sheet, program.DriverSheet)
        self.assertTrue(until(lambda: sheet.driver() == "drv:1"))
        sheet.button.clicked()
        self.idle()
        self.assertEqual((sheet.gone, sheet.message.get_text()), (False, "choose its maker"))      # no circle
        del fake.errors["add"]
        sheet.button.clicked()
        self.idle()
        self.assertEqual(fake.asked("add")[-1], (NEAR, None, "drv:1"))

    def test_by_address_one_already_set_up_says_so(self):
        fake.answers["10.0.0.9"] = [NEAR._replace(queue="Kitchen")]
        w = self.open()
        self.press(w, _("Add by address"))
        sheet = self.sheet()
        sheet.entry.set_text("10.0.0.9")
        sheet.entry.activate()
        self.assertTrue(until(lambda: sheet.lines.lines))
        self.assertIn(_("already set up as “%s”") % "Kitchen", sheet.lines.lines[NEAR.uri].detail.get_text())

    def test_added_by_address_it_is_not_left_from_the_deeper_search(self):
        fake.deep.append(NEAR._replace(uri="ipp://same._ipp._tcp.local/"))
        w = self.open()
        self.press(w, _("Search deeper"))
        self.idle()
        w.add_printer(NEAR, None, None)
        self.idle()
        self.assertEqual(w.found_lines.lines, {})

    def test_an_error_searching_is_said_in_its_place(self):
        fake.errors["discover"] = fake.PrintError("No ippfind")
        w = self.open()
        self.assertEqual(w.found_text.get_text(), "No ippfind")
        self.assertEqual(self.notice(), "")
        del fake.errors["discover"]
        fake.near.append(NEAR)
        self.press(w, _("Search again"))
        self.idle()
        self.assertFalse(w.nothing_found.get_visible())

    def test_by_address(self):
        fake.answers["10.0.0.9"] = [NEAR]
        w = self.open()
        self.press(w, _("Add by address"))
        sheet = self.sheet()
        sheet.entry.set_text("10.0.0.1")
        sheet.entry.activate()
        self.assertTrue(until(lambda: "10.0.0.1" in sheet.message.get_text()))
        sheet.entry.set_text(" 10.0.0.9 ")
        sheet.find.clicked()
        self.assertTrue(until(lambda: sheet.lines.lines))
        self.assertFalse(sheet.message.get_visible())
        fake.errors["add"] = fake.PrintError("It went off")
        self.press(sheet.lines, _("Add"))
        self.idle()
        self.assertEqual((sheet.gone, sheet.message.get_text()), (False, "It went off"))
        del fake.errors["add"]
        self.press(sheet.lines, _("Add"))
        self.idle()
        self.assertTrue(sheet.gone)
        self.assertEqual(fake.asked("add")[-1], (NEAR, None, None))

    def test_an_old_one_asks_for_its_driver(self):
        fake.near.append(OLD)
        fake.driver_list += [("drv:1", "Samsung ML-1640"), ("drv:2", "Samsung ML-2010"), ("drv:3", "HP 5")]
        w = self.open()
        w.found_lines.lines[OLD.uri].button.clicked()
        sheet = self.sheet()
        # nothing for the whole model: the maker's are offered
        self.assertTrue(until(lambda: len(sheet.store) == 2))
        self.assertEqual(fake.asked("add"), [])
        self.assertFalse(sheet.button.get_sensitive())
        sheet.entry.set_text("samsung 2010")
        self.assertTrue(until(lambda: len(sheet.store) == 1))
        self.assertTrue(sheet.button.get_sensitive())       # the only one is already chosen
        fake.errors["add"] = fake.Cancelled()
        sheet.button.clicked()
        self.idle()
        self.assertEqual((sheet.gone, sheet.driver()), (False, "drv:2"))
        del fake.errors["add"]
        sheet.button.clicked()
        self.idle()
        self.assertEqual(fake.asked("add")[-1], (OLD, None, "drv:2"))
        self.assertTrue(sheet.gone)

    def test_a_dialog_closed_while_it_waits(self):
        fake.printer_list.append(fake.printer("a"))
        gate = fake.hold_back("options")
        w = self.open()
        w.printer_lines.lines["a"].options.clicked()
        self.sheet().response(Gtk.ResponseType.DELETE_EVENT)
        gate.set()
        run_for(200)
        self.assertEqual((w.sheets, self.notice()), ([], ""))


class Options(Case):
    def test_only_what_changed_is_written(self):
        fake.printer_list.append(fake.printer("a"))
        fake.option_list += [Option("PageSize", "Paper", [("A4", "A4"), ("Letter", "Letter")], "A4"),
                             Option("Duplex", "Two <sides>", [("None", "No"), ("Long", "Yes")], "None"),
                             Option("Odd", "Odd", [("x", "x")], "not offered")]
        w = self.open()
        w.printer_lines.lines["a"].options.clicked()
        sheet = self.sheet()
        self.assertTrue(until(lambda: len(sheet.combos) == 3))
        sheet.combos["Duplex"][0].set_active_id("Long")
        fake.errors["set_options"] = fake.PrintError("Read-only")
        sheet.save.clicked()
        self.idle()
        self.assertEqual((sheet.gone, sheet.message.get_text()), (False, "Read-only"))
        del fake.errors["set_options"]
        sheet.save.clicked()
        self.idle()
        self.assertEqual(fake.asked("set_options")[-1], ("a", {"Duplex": "Long"}))
        self.assertTrue(sheet.gone)

    def test_a_printer_that_does_not_answer(self):
        fake.printer_list.append(fake.printer("a"))
        fake.errors["options"] = fake.PrintError("It does not answer")
        w = self.open()
        w.printer_lines.lines["a"].options.clicked()
        sheet = self.sheet()
        self.assertTrue(until(lambda: sheet.message.get_text() == "It does not answer"))
        self.assertFalse(sheet.save.get_sensitive())


class Server(Case):
    def test_it_stops_and_comes_back(self):
        fake.printer_list.append(fake.printer("a"))
        w = self.open()
        w.printer_lines.lines["a"].remove_.clicked()
        self.sheet()
        fake.server = "stopped"
        fake.errors["printers"] = fake.PrintError("gone")
        self.assertTrue(until(lambda: w.stack.get_visible_child_name() == "server", 6000))
        self.assertEqual((w.sheets, self.notice()), ([], ""))
        fake.server = "running"
        fake.errors.clear()
        searches = len(fake.asked("discover"))
        self.assertTrue(until(lambda: w.stack.get_visible_child_name() == "main", 6000))
        self.assertGreater(len(fake.asked("discover")), searches)

    def test_it_stops_between_two_questions(self):
        w = self.open()
        states = iter(("running", "stopped"))
        self.addCleanup(setattr, fake, "server_state", fake.server_state)
        fake.server_state = lambda: next(states)
        fake.errors["printers"] = fake.PrintError("gone")
        self.assertEqual(w._state(), ("stopped", [], []))

    def test_one_button_puts_it_right(self):
        for state, call in (("stopped", "start_server"), ("missing", "install_server")):
            fake.server = state
            w = self.open()
            self.assertEqual(w.stack.get_visible_child_name(), "server")
            self.assertEqual(len([b for b in inside(w, Gtk.Button) if b.get_mapped()]), 1)
            fake.errors[call] = fake.Cancelled()
            w.server_button.clicked()
            self.idle()
            self.assertEqual((self.notice(), w.stack.get_visible_child_name()), ("", "server"))
            del fake.errors[call]
            w.server_button.clicked()
            self.assertFalse(w.server_button.get_sensitive())
            self.assertTrue(until(lambda: w.stack.get_visible_child_name() == "main"))
            w.destroy()

    def test_an_error_at_the_start_is_not_an_empty_list(self):
        fake.printer_list.append(fake.printer("a"))
        fake.errors["printers"] = fake.PrintError("Odd answer")
        w = self.open()
        self.assertEqual(self.notice(), "Odd answer")
        said = " ".join(seen(w))
        for text in (_("No printer is set up yet. Add one of those found nearby, below."),
                     _("Nothing is waiting to be printed. What you print from any program shows here.")):
            self.assertNotIn(text, said)
        fake.errors.clear()
        w.refresh()
        self.idle()
        self.assertEqual(list(w.printer_lines.lines), ["a"])
        self.assertIn(_("Nothing is waiting to be printed. What you print from any program shows here."), seen(w))

    def test_trouble_is_said_once_and_forgotten_when_it_ends(self):
        w = self.open()
        fake.errors["printers"] = fake.PrintError("Odd answer")
        w.refresh()
        self.idle()
        self.assertEqual(self.notice(), "Odd answer")
        w.notice("")
        w.refresh()
        self.idle()
        self.assertEqual(self.notice(), "")
        w.fail("Odd answer")
        fake.errors.clear()
        w.refresh()
        self.idle()
        self.assertEqual(self.notice(), "")


if __name__ == "__main__":
    unittest.main()
