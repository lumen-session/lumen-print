"""The window itself, on the fake module of fake/: run on Xvfb, with the program's path as argument."""
import os, subprocess, sys, unittest

import cairo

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

    def big(self, name):
        """The header, with that printer in it."""
        self.window.choose(name)
        self.assertEqual(self.window.header.printer.name, name)
        return self.window.header

    def names(self):
        """The printers shown: the big one and the others."""
        big = self.window.header.printer
        return ([big.name] if big else []) + list(self.window.others.lines)

    def sheet(self):
        self.assertTrue(until(lambda: self.window.sheets and self.window.sheets[-1].get_mapped()))
        return self.window.sheets[-1]


class Shown(Case):
    def test_a_printer_with_its_state_and_the_default_mark(self):
        fake.printer_list += [fake.printer("a", "Kitchen", default=True), fake.printer("b", "Office", "stopped")]
        w = self.open()
        h = w.header
        self.assertEqual((h.title.get_text(), list(w.others.lines)), ("Kitchen", ["b"]))      # the default is the big one
        self.assertIn(_("Default"), h.detail.get_text())
        self.assertFalse(h.default.get_visible() or h.resume.get_visible())
        self.assertIn(fake.state_text(fake.printer_list[1]), seen(w.others.lines["b"]))
        w.others.lines["b"].clicked()
        self.assertEqual((h.title.get_text(), list(w.others.lines)), ("Office", ["a"]))
        self.assertIn(_("Default"), " ".join(seen(w.others.lines["a"])))
        self.assertNotIn(_("Default"), h.detail.get_text())
        self.assertTrue(h.default.get_visible() and h.resume.get_mapped())
        self.assertEqual(h.state.get_text(), fake.state_text(fake.printer_list[1]))
        w.refresh()
        self.idle()
        self.assertEqual(h.title.get_text(), "Office")          # it stays the big one
        fake._remove("b")
        w.refresh()
        self.idle()
        self.assertEqual(h.title.get_text(), "Kitchen")

    def test_names_are_text_in_one_line(self):
        bad = '<b>"x"</b> &amp;\nsecond\u202e line' + "y" * 300
        fake.printer_list += [fake.printer("a", bad), fake.printer("b", bad, model=bad)]
        fake.near.append(NEAR._replace(label=bad))
        fake.job_list.append(Job(1, bad, "a", "pending", [], 10, 0))
        w = self.open()
        w.show_adding(True)
        for line in (w.header, *w.others.lines.values(), *w.found_lines.lines.values(), *w.job_lines.lines.values()):
            text = line.title.get_text()
            self.assertTrue(text.startswith('<b>"x"</b> &amp; second line'), text)
            self.assertEqual(line.title.get_layout().get_line_count(), 1)
        self.assertLessEqual(w.get_allocated_width(), 760)

    def test_two_of_the_same_model_are_told_apart(self):
        fake.printer_list += [fake.printer("one", "Brother"), fake.printer("two", "Brother")]
        fake.near += [NEAR, NEAR._replace(uri="ipp://other.local/ipp/print")]
        w = self.open()
        self.assertIn("one", w.header.detail.get_text())
        self.assertIn("two", w.others.lines["two"].state.get_text())
        for uri in (f.uri for f in fake.near):
            self.assertIn(uri, w.found_lines.lines[uri].detail.get_text())
        for uri in (f.uri for f in fake.near):
            w.found_lines.lines[uri].button.clicked()
            self.idle()
        self.assertEqual([a[0].uri for a in fake.asked("add")], [f.uri for f in fake.near])
        self.assertEqual(len(self.names()), 4)

    def test_what_to_do_when_there_is_nothing(self):
        w = self.open()
        self.assertEqual(w.header.title.get_text(), _("No printer is set up yet"))
        self.assertTrue(w.nothing_found.get_mapped())
        button(w, _("Add by address"))
        for absent in (w.job_lines, w.choices, w.header.corner, w.adding_bar):
            self.assertFalse(absent.get_mapped())
        fake.printer_list.append(fake.printer("a"))
        w.refresh()
        self.idle()
        self.assertEqual(w.header.title.get_text(), "a")
        self.assertTrue(w.header.corner.get_mapped())
        self.assertFalse(w.finder.get_visible())

    def test_looking_again_keeps_the_lines_the_keyboard_and_the_scroll(self):
        fake.printer_list += [fake.printer("p%d" % i) for i in range(30)]
        w = self.open()
        line = w.others.lines["p5"]
        line.grab_focus()
        run_for(100)
        place = w.scroll.get_vadjustment()
        place.set_value(300)
        fake.printer_list[5] = fake.printer("p5", state="stopped")
        fake.printer_list.append(fake.printer("new"))
        w.refresh()
        self.idle()
        run_for(100)
        self.assertIs(w.others.lines["p5"], line)
        self.assertIn(fake.state_text(fake.printer_list[5]), seen(line))
        self.assertIs(w.get_focus(), line)
        self.assertEqual(place.get_value(), 300)

    def test_tab_brings_what_it_reaches_into_view(self):
        fake.printer_list += [fake.printer("p%d" % i) for i in range(30)]
        w = self.open()
        run_for(100)
        w.others.lines["p29"].grab_focus()
        self.assertTrue(until(lambda: w.scroll.get_vadjustment().get_value() > 0))

    def test_it_looks_again_by_itself(self):
        w = self.open()
        fake.printer_list.append(fake.printer("a"))
        self.assertTrue(until(lambda: self.names() == ["a"], 6000))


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
        show = w.show_printers
        w.show_printers = lambda: shown.append([p.name for p in w.raw]) or show()
        w.act(("x",), lambda: fake._remove("a"))
        self.assertTrue(until(lambda: not w.busy))
        gate.set()
        self.idle()
        self.assertEqual((shown, self.names()), ([[]], []))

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
                self.pointer(w.header.more, "click", 1)
                run_for(400)
                self.pointer(w.header.test, *double)
                self.assertEqual(fake.asked("test_page"), [("a",)])
                run_for(400)

    def test_two_clicks_in_two_places_are_two(self):
        self.jobs("pending", "pending")
        w = self.open()
        a, b = (w.job_lines.lines[i].buttons["hold"] for i in (0, 1))
        _x, down = b.translate_coordinates(a, 0, 0)
        self.pointer(a, "click", 1, "mousemove_relative", 0, down, "click", 1)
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


    def test_everything_by_keyboard(self):
        fake.scene("three")
        fake.job_list.append(Job(1, "job", "Laser", "held", [], 10, 0))
        w = self.open()
        self.assertTrue(until(lambda: w.choices.pills))
        w.get_window().focus(0)
        w.header.plus.grab_focus()
        reached = []
        while len(reached) < 30:
            reached.append(w.get_focus())
            self.pointer(w.scroll, "key", "Tab")
            if w.get_focus() is reached[0]:
                break
        buttons = w.job_lines.lines[1].buttons
        self.assertEqual(reached, [w.header.plus, w.header.more, *w.choices.pills.values(), *w.others.lines.values(),
                                   buttons["release"], buttons["cancel"]])
        w.header.more.grab_focus()
        self.pointer(w.scroll, "key", "Return")
        self.assertTrue(until(lambda: w.get_focus() is w.header.test))
        run_for(400)
        self.pointer(w.scroll, "key", "Return")
        self.assertEqual(fake.asked("test_page"), [("Brother_DCP_T510W",)])
        run_for(400)
        self.assertIs(w.get_focus(), w.header.more)
        w.choices.pills["ColorModel"].grab_focus()
        self.pointer(w.scroll, "key", "Return")
        run_for(500)
        self.pointer(w.scroll, "key", "Right", "Return")
        self.assertEqual(fake.asked("set_options"), [("Brother_DCP_T510W", {"ColorModel": "Gray"})])
        self.assertIs(w.get_focus(), w.choices.pills["ColorModel"])


class Actions(Case):
    def test_one_that_takes_no_jobs_can_be_put_right(self):
        fake.printer_list.append(fake.printer("a")._replace(accepting=False))
        w = self.open()
        self.press(w.header, _("Resume"))
        self.idle()
        self.assertEqual(fake.asked("resume_printer"), [("a",)])

    def test_the_dialogs_say_which_of_two_of_the_same_name(self):
        fake.printer_list += [fake.printer("one", "Brother"), fake.printer("two", "Brother"), fake.printer("x", "HP")]
        w = self.open()
        for name, shown in (("one", "Brother (one)"), ("two", "Brother (two)"), ("x", "HP")):
            self.big(name).remove_.clicked()
            self.assertIn(_("Remove “%s”?") % shown, seen(self.sheet()))
            self.sheet().destroy()
            w.header.test.clicked()
            self.idle()
            self.assertEqual(self.notice(), _("A test page was sent to “%s”.") % shown)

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
        self.assertEqual(w.header.title.get_text(), NEAR.label)       # and it is shown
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
        line = w.header
        for error in (fake.PrintError("It is <off>"), ValueError("odd")):
            fake.errors["test_page"] = error
            line.test.clicked()
            self.assertFalse(line.test.get_sensitive())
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
        self.assertEqual({c[0] for c in fake.calls}, {"server_state", "printers", "jobs", "discover", "options", "health"})

    def test_one_question_for_the_password_at_a_time(self):
        fake.printer_list += [fake.printer("a", state="stopped", default=True), fake.printer("b")]
        fake.near.append(NEAR)
        w = self.open()
        gate = fake.hold_back("resume_printer")
        w.header.resume.clicked()
        self.assertFalse(w.found_lines.lines[NEAR.uri].button.get_sensitive())
        self.assertFalse(w.header.test.get_sensitive())
        self.assertFalse(self.big("b").remove_.get_sensitive())     # another printer's too
        self.assertTrue(w.header.test.get_sensitive())
        gate.set()
        self.idle()
        self.assertTrue(w.found_lines.lines[NEAR.uri].button.get_sensitive())

    def test_the_keyboard_keeps_its_place(self):
        fake.printer_list += [fake.printer("a", default=True), fake.printer("b")]
        w = self.open()
        h = self.big("b")
        for item in (h.test, h.default):        # from the menu it goes back to its button
            h.more.grab_focus()
            h.more.clicked()
            self.assertTrue(until(item.get_mapped))
            item.grab_focus()
            item.clicked()
            self.idle()
            self.assertTrue(until(lambda: w.get_focus() is h.more))
        self.assertEqual(fake.asked("set_default"), [("b",)])
        self.assertIn(_("Default"), h.detail.get_text())
        fake.job_list.append(Job(1, "job", "a", "pending", [], 10, 0))
        w.refresh()
        self.idle()
        line = w.job_lines.lines[1]
        line.buttons["hold"].grab_focus()
        line.buttons["hold"].clicked()          # it goes away: another of the same line has the keyboard
        self.idle()
        self.assertTrue(w.get_focus() and w.get_focus().is_ancestor(line))

    def test_an_open_menu_is_of_the_printer_it_was_opened_on(self):
        fake.printer_list += [fake.printer("a", default=True), fake.printer("b")]
        w = self.open()
        h = w.header

        def opened():
            h.more.clicked()
            self.assertTrue(until(h.test.get_mapped))
            run_for(300)
            w.refresh()
            self.idle()
            self.assertTrue(h.menu.get_visible())           # looking again does not close it
        opened()
        fake._set_default("b")
        w.refresh()
        self.idle()
        self.assertEqual((h.printer.name, h.menu.get_visible(), h.test.get_mapped()), ("b", False, False))
        opened()
        fake._remove("b")
        w.refresh()
        self.idle()
        self.assertEqual((h.printer.name, h.menu.get_visible()), ("a", False))
        opened()
        fake._remove("a")
        w.refresh()
        self.idle()
        self.assertFalse(h.menu.get_visible())
        self.assertEqual(fake.asked("test_page"), [])

    def test_remove_asks_first(self):
        fake.printer_list.append(fake.printer("a"))
        w = self.open()
        w.header.remove_.clicked()
        sheet = self.sheet()
        self.assertEqual(sheet.get_focus().get_label(), _("Cancel"))
        self.press(sheet, _("Cancel"))
        run_for(100)
        self.assertEqual(fake.asked("remove"), [])
        w.header.remove_.clicked()
        self.press(self.sheet(), _("Remove"))
        self.idle()
        self.assertEqual(fake.asked("remove"), [("a",)])
        self.assertEqual((w.sheets, self.names()), ([], []))

    def test_the_queue(self):
        fake.job_list += [Job(i, "job", "a", s, [], 10, 0) for i, s in
                          enumerate(("pending", "held", "printing", "stopped"))]
        w = self.open()
        have = {i: [b.get_tooltip_text() for b in inside(line, Gtk.Button) if b.get_mapped()]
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
        gate = fake.hold_back("probe")
        w = self.open()
        self.press(w, _("Add by address"))
        sheet = self.sheet()
        sheet.entry.set_text("10.0.0.9")
        sheet.entry.activate()
        run_for(50)
        sheet.response(Gtk.ResponseType.DELETE_EVENT)
        gate.set()
        run_for(200)
        self.assertEqual((w.sheets, self.notice()), ([], ""))

    def test_the_plus_shows_how_to_add_one_and_goes_back(self):
        fake.printer_list.append(fake.printer("a"))
        fake.near.append(NEAR)
        w = self.open()
        self.assertFalse(w.finder.get_visible())
        self.press(w, _("Add a printer"))
        self.idle()
        self.assertTrue(w.found_lines.lines[NEAR.uri].button.get_mapped())
        self.assertFalse(w.header.get_mapped())
        self.assertIs(w.get_focus(), w.back)
        self.press(w, _("Back"))
        self.assertTrue(w.header.get_mapped())
        self.assertIs(w.get_focus(), w.header.plus)
        w.header.plus.clicked()
        self.press(w.found_lines, _("Add"))
        self.idle()
        self.assertEqual((w.header.title.get_text(), w.header.get_mapped()), (NEAR.label, True))

    def test_escape_goes_back_one_step(self):
        fake.printer_list.append(fake.printer("a"))
        fake.option_list.extend(fake.brother())
        w = self.open()
        self.assertTrue(until(lambda: w.choices.pills))
        w.get_window().focus(0)
        w.choices.unfold("PageSize")
        self.pointer(w.scroll, "key", "Escape")
        self.assertIsNone(w.choices.open)
        w.show_adding(True)
        self.pointer(w.scroll, "key", "Escape")
        self.assertTrue(w.header.get_mapped() and not w.state.closed)


class Options(Case):
    def options(self, *printers):
        fake.printer_list += printers or [fake.printer("a")]
        fake.option_list += [Option("PageSize", "Paper", [("A4", "A4"), ("Letter", "Letter")], "A4"),
                             Option("Duplex", "Two <sides>", [("None", "No"), ("Long", "Yes")], "None"),
                             Option("Odd", "Odd", [("x", "x")], "not offered")]
        w = self.open()
        self.assertTrue(until(lambda: len(w.choices.pills) == 3))
        return w

    def shown(self):
        return [pill.value.get_text() for pill in self.window.choices.pills.values()]

    def pick(self, pill, text):
        self.window.choices.pills[pill].clicked()
        self.assertTrue(until(self.window.choices.grid.get_mapped))
        self.press(self.window.choices.grid, text)

    def test_one_press_keeps_only_what_changed(self):
        w = self.options()
        self.assertEqual(self.shown(), ["A4", "No", ""])
        self.assertIn("Two <sides>", seen(w.choices))
        w.choices.pills["Duplex"].clicked()
        self.assertTrue(until(w.choices.drawer.get_child_revealed))
        self.assertEqual(w.get_focus().get_accessible().get_name(), "No")       # the keyboard is at what is chosen
        fake.errors["set_options"] = fake.PrintError("Read-only")
        self.press(w.choices.grid, "Yes")
        self.assertEqual(self.shown(), ["A4", "Yes", ""])
        self.idle()
        self.assertEqual((self.notice(), self.shown()), ("Read-only", ["A4", "No", ""]))
        self.assertIs(w.get_focus(), w.choices.pills["Duplex"])
        del fake.errors["set_options"]
        self.pick("Duplex", "Yes")
        self.idle()
        self.assertEqual(fake.asked("set_options")[-1], ("a", {"Duplex": "Long"}))
        self.assertEqual((self.shown(), w.choices.open), (["A4", "Yes", ""], None))
        times = len(fake.asked("set_options"))
        self.pick("Duplex", "Yes")              # what it was already: nothing to write
        self.assertEqual(len(fake.asked("set_options")), times)

    def test_one_drawer_at_a_time(self):
        w = self.options()
        pills = w.choices.pills
        pills["PageSize"].clicked()
        pills["Duplex"].clicked()
        self.assertEqual([k for k, p in pills.items() if p.get_style_context().has_class("open")], ["Duplex"])
        self.assertTrue(until(lambda: sorted(seen(w.choices.grid)) == ["No", "Yes"]))
        pills["Duplex"].clicked()
        self.assertTrue(until(lambda: not w.choices.drawer.get_child_revealed()))
        self.assertEqual(fake.asked("set_options"), [])

    def test_the_options_are_those_of_the_big_one(self):
        w = self.options(fake.printer("a", default=True), fake.printer("b"))
        gate = fake.hold_back("options")
        fake.option_list[0] = fake.option_list[0]._replace(current="Letter")
        self.big("b")
        self.assertEqual(w.choices.pills, {})           # not the ones of the other meanwhile
        self.big("a")
        fake.option_list[0] = fake.option_list[0]._replace(current="A4")
        gate.set()
        self.assertTrue(until(lambda: w.choices.pills and not w.choices.look.busy))
        self.assertEqual((fake.asked("options")[-1], self.shown()[0]), (("a",), "A4"))

    def test_one_that_fails_after_another_printer_is_shown(self):
        w = self.options(fake.printer("a", default=True), fake.printer("b"))
        gate = fake.hold_back("set_options")
        fake.errors["set_options"] = fake.PrintError("Read-only")
        self.pick("PageSize", "Letter")
        self.assertFalse(w.choices.pills["PageSize"].get_sensitive())
        self.big("b")
        self.assertTrue(until(lambda: w.choices.pills))
        self.assertTrue(w.choices.pills["PageSize"].get_sensitive())
        gate.set()
        self.idle()
        self.assertEqual((self.notice(), self.shown()[0]), ("Read-only", "A4"))

    def test_options_that_cannot_be_known(self):
        fake.printer_list.append(fake.printer("a"))
        fake.errors["options"] = fake.PrintError("It does not answer")
        w = self.open()
        self.assertTrue(until(lambda: "It does not answer" in seen(w.choices)))
        self.assertEqual(self.notice(), "")
        del fake.errors["options"]
        fake.option_list.append(Option("PageSize", "Paper", [("A4", "A4"), ("Letter", "Letter")], "A4"))
        w.refresh()
        self.assertTrue(until(lambda: w.choices.pills))         # it asks again by itself
        self.assertNotIn("It does not answer", seen(w.choices))

    def test_a_printer_with_nothing_to_choose(self):
        fake.printer_list.append(fake.printer("a"))
        w = self.open()
        self.assertTrue(until(lambda: seen(w.choices) == [_("This printer has nothing to choose.")]), seen(w.choices))
        self.assertFalse(w.choices.row.get_visible())

    def test_one_changed_elsewhere_is_seen(self):
        w = self.options()
        fake.option_list[0] = fake.option_list[0]._replace(current="Letter")
        w.refresh()
        self.assertTrue(until(lambda: self.shown()[0] == "Letter", 3000), self.shown())
        # and at once when its pill is opened, so pressing what it says is never a mistake
        fake.option_list[0] = fake.option_list[0]._replace(current="A4")
        w.choices.pills["PageSize"].clicked()
        self.assertTrue(until(lambda: self.shown()[0] == "A4", 1000), self.shown())
        chosen = [b.get_accessible().get_name() for b in inside(w.choices.grid, Gtk.Button)
                  if b.get_style_context().has_class("chosen")]
        self.assertEqual((chosen, w.get_focus().get_accessible().get_name()), (["A4"], "A4"))
        self.press(w.choices.grid, "Letter")
        self.idle()
        self.assertEqual(fake.asked("set_options"), [("a", {"PageSize": "Letter"})])

    def test_coming_back_while_a_change_is_kept(self):
        w = self.options(fake.printer("a", default=True), fake.printer("b"))
        gate = fake.hold_back("set_options")
        keep = fake._set_options
        self.addCleanup(setattr, fake, "_set_options", keep)
        fake._set_options = lambda *args: gate.wait(20) and keep(*args)     # CUPS has the old one until then
        self.pick("PageSize", "Letter")
        self.big("b")
        self.assertTrue(until(lambda: w.choices.pills and not w.choices.look.busy))
        self.assertEqual(self.shown()[0], "A4")
        self.big("a")
        self.assertTrue(until(lambda: w.choices.pills and not w.choices.look.busy))
        self.assertEqual(self.shown()[0], "Letter")
        gate.set()
        self.idle()
        self.assertTrue(until(lambda: not w.choices.look.busy))
        self.assertEqual((self.shown()[0], fake.option_list[0].current), ("Letter", "Letter"))

    def test_an_error_reading_them_again_leaves_them(self):
        w = self.options()
        fake.errors["options"] = fake.PrintError("busy")
        times = len(fake.asked("options"))
        w.refresh()
        self.assertTrue(until(lambda: len(fake.asked("options")) > times and not w.choices.look.busy))
        self.assertEqual((self.shown(), "busy" in seen(w.choices)), (["A4", "No", ""], False))

    def test_the_pill_of_two_sides_says_the_edge(self):
        fake.printer_list.append(fake.printer("a"))
        fake.option_list += fake.brother() + [Option("Duplex", "Two sides", [
            ("None", "One side"), ("DuplexNoTumble", "Both sides, turned on the long edge"),
            ("DuplexTumble", "Both sides, turned on the short edge")], "DuplexTumble")]
        w = self.open()
        self.assertTrue(until(lambda: w.choices.pills))
        run_for(200)
        pill = w.choices.pills["Duplex"]
        self.assertEqual(pill.value.get_text(), fake.brief("DuplexTumble", ""))
        self.assertFalse(pill.value.get_layout().is_ellipsized())
        self.assertEqual(pill.value.get_tooltip_text(), "Both sides, turned on the short edge")
        self.assertIn("Both sides, turned on the short edge", pill.get_accessible().get_name())

    def test_closing_while_they_are_asked(self):
        fake.printer_list.append(fake.printer("a"))
        gate = fake.hold_back("options")
        w = self.open()
        w.close()
        self.assertTrue(until(lambda: w.state.closed))
        gate.set()
        run_for(200)


class Health(Case):
    def test_one_that_is_off_is_said_and_drawn(self):
        fake.printer_list.append(fake.printer("a"))
        fake.said["a"] = ["offline"]
        w = self.open()
        self.assertTrue(until(lambda: w.header.art.condition == "off"))
        self.assertEqual(w.header.state.get_text(), fake.state_text(w.header.printer))
        w.refresh()
        self.idle()
        self.assertEqual(w.header.art.condition, "off")         # CUPS, that does not know, does not undo it
        fake.said["a"] = []
        with mock.patch.object(program, "HEALTH", 0):
            w.refresh()
            self.assertTrue(until(lambda: w.header.art.condition == "ready"))

    def test_it_is_not_asked_all_the_time_nor_while_it_prints(self):
        fake.printer_list += [fake.printer("a", state="printing", default=True), fake.printer("b")]
        w = self.open()
        self.assertTrue(until(lambda: fake.asked("health") and not w.doctor.busy))
        for _time in range(3):
            w.refresh()
            self.idle()
        self.assertEqual([p.name for p, in fake.asked("health")], ["b"])

    def test_what_it_said_before_printing_is_forgotten(self):
        fake.printer_list.append(fake.printer("a"))
        fake.said["a"] = ["offline"]
        w = self.open()
        self.assertTrue(until(lambda: w.header.art.condition == "off"))
        fake.printer_list[0] = fake.printer("a", state="printing", reasons=["cups-waiting-for-job-completed"])
        w.refresh()
        self.idle()
        self.assertEqual((w.header.art.condition, w.health), ("printing", {}))

    def test_one_known_to_be_off_does_not_seem_to_print(self):
        fake.printer_list.append(fake.printer("a"))
        fake.said["a"] = ["offline"]
        w = self.open()
        self.assertTrue(until(lambda: w.header.art.condition == "off"))
        fake.job_list.append(Job(1, "job", "a", "printing", [], 10, 0))
        with mock.patch.object(program, "UNSURE", 1, create=True):
            for reasons in ([], ["connecting-to-device"]):
                fake.printer_list[0] = fake.printer("a", state="printing", reasons=reasons)
                w.refresh()
                self.idle()
                self.assertEqual((w.header.art.condition, w.header.art.moving), ("off", False), reasons)
                self.assertFalse(w.job_lines.lines[1].bar.get_visible())
            run_for(1100)
            fake.printer_list[0] = fake.printer("a", state="printing")
            w.refresh()
            self.idle()
            self.assertEqual(w.header.art.condition, "printing")        # not for ever: CUPS says nothing is wrong

    def test_the_question_ends_with_the_window(self):
        fake.printer_list.append(fake.printer("a"))
        gate, asked = fake.hold_back("health"), []
        ask = fake.health
        self.addCleanup(setattr, fake, "health", ask)
        fake.health = lambda p, stop=None: asked.append(stop) or ask(p)
        w = self.open()
        self.assertTrue(until(lambda: asked))
        self.assertFalse(asked[0].stopped)
        w.close()
        self.assertTrue(until(lambda: w.state.closed))
        self.assertTrue(asked[0].stopped)
        gate.set()

    def test_a_slow_one_holds_nothing_back(self):
        fake.printer_list.append(fake.printer("a"))
        gate = fake.hold_back("health")
        w = self.open()
        self.assertEqual(w.header.art.condition, "ready")
        fake.printer_list[0] = fake.printer("a", state="stopped")
        w.refresh()
        self.idle()
        gate.set()
        self.assertTrue(until(lambda: not w.doctor.busy))
        self.assertEqual((w.header.art.condition, w.health), ("fault", {}))
        w.close()

    def test_a_document_that_waits_for_paper_has_no_moving_bar(self):
        fake.job_list.append(Job(1, "job", "a", "printing", [], 10, 0))
        fake.printer_list.append(fake.printer("a", state="printing"))
        w = self.open()
        line = w.job_lines.lines[1]
        self.assertTrue(line.bar.get_mapped())
        fake.printer_list[0] = fake.printer("a", state="printing", reasons=["media-empty"])
        w.refresh()
        self.idle()
        self.assertFalse(line.bar.get_visible())
        self.assertIn(fake.state_text(fake.printer_list[0]), line.detail.get_text())
        self.assertEqual(w.header.art.condition, "paper")


class Look(Case):
    """Sizes, movement and colours."""

    def moving(self, on):
        settings = Gtk.Settings.get_default()
        self.addCleanup(settings.set_property, "gtk-enable-animations", settings.get_property("gtk-enable-animations"))
        settings.set_property("gtk-enable-animations", on)

    def test_it_is_as_tall_as_what_it_shows(self):
        fake.printer_list.append(fake.printer("a"))
        w = self.open()
        run_for(300)
        width, short = w.get_size()
        fake.job_list += [Job(i, "job", "a", "pending", [], 10, 0) for i in range(3)]
        w.refresh()
        self.idle()
        self.assertTrue(until(lambda: w.get_size()[1] > short + 150))
        fake.job_list.clear()
        w.refresh()
        self.idle()
        self.assertTrue(until(lambda: w.get_size() == (width, short)), w.get_size())
        fake.job_list += [Job(i, "job", "a", "pending", [], 10, 0) for i in range(40)]
        w.refresh()
        self.idle()
        run_for(400)
        self.assertLess(w.get_size()[1], 900)           # and never more than the screen

    def test_what_is_opened_is_seen_whole(self):
        """Also when the window cannot be taller, and with the page scrolled away."""
        fake.printer_list.append(fake.printer("a"))
        fake.option_list.extend(fake.brother())
        room = program.Printers._room()
        for jobs, moves, tall, start in ((4, True, room, 1), (4, False, room, 1), (12, True, room, 1),
                                         (2, True, 510, 0), (2, False, 510, 0), (0, True, 400, 0)):
            with self.subTest(jobs=jobs, moves=moves, tall=tall), \
                    mock.patch.object(program.Printers, "_room", staticmethod(lambda tall=tall: tall)):
                self.moving(moves)
                fake.job_list[:] = [Job(i, "job", "a", "pending", [], 10, 0) for i in range(jobs)]
                w = self.open()
                self.assertTrue(until(lambda: w.choices.pills))
                run_for(400)
                c, place = w.choices, w.scroll.get_vadjustment()
                place.set_value(place.get_upper() * start)
                c.pills["PageSize"].clicked()
                self.assertTrue(until(c.drawer.get_child_revealed))
                run_for(200)
                self.assertEqual(c.drawer.get_allocated_height(), c.drawer.get_preferred_height()[1])
                for part in (c.pills["PageSize"], w.get_focus(), c.drawer):
                    _x, top = part.translate_coordinates(w.scroll, 0, 0)
                    self.assertGreaterEqual(top, 0)
                    self.assertLessEqual(top + part.get_allocated_height(), w.scroll.get_allocated_height())
                self.assertEqual(w.get_focus().get_accessible().get_name(), fake.brother()[0].choices[0][1])
                w.destroy()

    def test_large_letters_have_the_room_they_need(self):
        settings = Gtk.Settings.get_default()
        self.addCleanup(settings.set_property, "gtk-font-name", settings.get_property("gtk-font-name"))
        fake.scene("ready")
        widths = []
        for font in ("Sans 9", "Sans 10", "Sans 14"):
            settings.set_property("gtk-font-name", font)
            w = self.open()
            self.assertTrue(until(lambda: w.choices.pills))
            run_for(300)
            widths.append(w.get_size()[0])
            for pill in w.choices.pills.values():
                for text in inside(pill, Gtk.Label):
                    self.assertFalse(text.get_layout().is_ellipsized(), (font, text.get_text()))
            w.show_adding(True)
            run_for(300)
            for text in inside(w.finder, Gtk.Label):
                if text.get_mapped():
                    self.assertFalse(text.get_layout().is_ellipsized(), (font, text.get_text()))
            w.destroy()
        self.assertEqual(widths[:2], [600, 600])
        self.assertLessEqual(widths[2], 1000)           # the screen's

    def test_a_long_name_leaves_a_job_its_size_and_hour(self):
        fake.printer_list += [fake.printer("a", "HP Color LaserJet Pro MFP M479fdw of the office on the second floor"),
                              fake.printer("b", "HP")]
        fake.job_list += [Job(1, "job", "a", "stopped", [], 1200000, 1700000000), Job(2, "job", "b", "held", [], 900, 1700000000)]
        w = self.open()
        run_for(300)
        self.assertEqual(w.get_size()[0], 600)
        for ident, cut in ((1, True), (2, False)):
            words = [t for t in inside(w.job_lines.lines[ident], Gtk.Label) if t.get_mapped()]
            size = next(t for t in words if GLib.format_size(fake.job_list[ident - 1].size) in t.get_text())
            self.assertIn(program.when(1700000000), size.get_text())
            self.assertFalse(size.get_layout().is_ellipsized(), size.get_text())
            self.assertEqual(any(t.get_layout().is_ellipsized() for t in words), cut)

    def test_jobs_come_and_go_gently(self):
        self.moving(True)
        fake.printer_list.append(fake.printer("a"))
        fake.job_list += [Job(i, "job", "a", "pending", [], 10, 0) for i in range(3)]
        w = self.open()
        run_for(300)
        line, card = w.job_lines.lines[1], w.job_lines.card
        line.buttons["cancel"].clicked()
        self.idle()
        self.assertEqual(list(w.job_lines.lines), [0, 2])
        self.assertEqual(len(card.get_children()), 3)           # it is still going
        self.assertFalse(line.buttons["cancel"].is_sensitive())
        fake.job_list.append(Job(3, "job", "a", "pending", [], 10, 0))
        w.refresh()
        self.idle()
        self.assertTrue(until(lambda: len(card.get_children()) == 3))
        self.assertEqual([r.get_child() for r in card.get_children()], list(w.job_lines.lines.values()))
        fake.job_list.clear()
        w.refresh()
        self.idle()
        self.assertTrue(until(lambda: not w.job_lines.get_visible()))

    def test_nothing_moves_without_animations(self):
        fake.printer_list.append(fake.printer("a", state="printing"))
        fake.job_list.append(Job(1, "job", "a", "printing", [], 10, 0))
        w = self.open()
        bar = w.job_lines.lines[1].bar
        self.moving(True)
        self.assertTrue(w.header.art.tick and bar.tick)
        self.moving(False)
        self.assertFalse(w.header.art.tick or bar.tick)
        fake.job_list.clear()
        w.refresh()
        self.idle()
        self.assertFalse(w.job_lines.get_visible())             # at once
        self.moving(True)
        self.assertTrue(w.header.art.tick)
        fake.printer_list[0] = fake.printer("a")
        w.refresh()
        self.idle()
        self.assertFalse(w.header.art.tick)                     # one that rests costs nothing

    def test_what_has_no_words_says_them(self):
        fake.scene("three")
        fake.job_list.append(Job(1, "job", "Laser", "held", [], 10, 0))
        w = self.open()
        self.assertTrue(until(lambda: w.choices.pills))
        w.header.more.clicked()
        run_for(300)
        for b in inside(w, Gtk.Button) + inside(w.header.menu, Gtk.Button):
            if b.get_mapped():
                self.assertTrue(b.get_accessible().get_name(), b)
        self.assertEqual(w.header.art.get_accessible().get_name(), w.header.state.get_text())
        for b in (w.header.plus, w.header.more, w.job_lines.lines[1].buttons["release"]):
            self.assertTrue(b.get_tooltip_text())


class Server(Case):
    def test_it_stops_and_comes_back(self):
        fake.printer_list.append(fake.printer("a"))
        w = self.open()
        w.header.remove_.clicked()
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
        self.assertNotIn(_("No printer is set up yet"), said)
        self.assertIn(_("It is not known: CUPS could not say."), said)
        fake.errors.clear()
        w.refresh()
        self.idle()
        self.assertEqual(self.names(), ["a"])
        self.assertNotIn(_("It is not known: CUPS could not say."), " ".join(seen(w)))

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


class Buttons(unittest.TestCase):
    def look(self, button, state):
        """The colour near its left end then."""
        button.set_state_flags(state, True)
        while Gtk.events_pending():
            Gtk.main_iteration()
        a = button.get_allocation()
        surface = cairo.ImageSurface(cairo.FORMAT_RGB24, a.width, a.height)
        cr = cairo.Context(surface)
        cr.set_source_rgb(*program.colours()["bg"])
        cr.paint()
        button.draw(cr)
        surface.flush()
        at = a.height // 2 * surface.get_stride() + 4 * 12
        return tuple(surface.get_data()[at:at + 3])

    def test_they_look_pressed_over_any_colour(self):
        program.dress()
        over, down = Gtk.StateFlags.PRELIGHT, Gtk.StateFlags.PRELIGHT | Gtk.StateFlags.ACTIVE
        settings = Gtk.Settings.get_default()
        moves = settings.get_property("gtk-enable-animations")
        settings.set_property("gtk-enable-animations", False)
        self.addCleanup(settings.set_property, "gtk-enable-animations", moves)
        for kind in ("plain", "suggested", "danger", "flat", "pill", "pill open", "choice", "choice chosen", "tile", "way"):
            window, b = Gtk.OffscreenWindow(), Gtk.Button(width_request=120)
            b.add(Gtk.Label(label="Open"))
            window.get_style_context().add_class("print")
            for name in kind.split():
                b.get_style_context().add_class(name)
            window.add(b)
            window.show_all()
            with self.subTest(kind):
                a, c = self.look(b, over), self.look(b, down)
                self.assertGreater(max(abs(x - y) for x, y in zip(a, c)), 15, (a, c))
            window.destroy()


if __name__ == "__main__":
    unittest.main()
