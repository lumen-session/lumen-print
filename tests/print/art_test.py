"""The drawings and the colours of lumen_print_art, without a window: art_test.py [CLASS...]. It needs PYTHONPATH."""
import glob, re, unittest

import cairo
import lumen_print_art as art

THEMES = {      # Lumen's own: background, text, accent, text on it
    "Amber": ("#21252b", "#e7e9e8", "#f59e42", "#1b1410"), "Forest": ("#272e33", "#d3c6aa", "#a7c080", "#1e2326"),
    "Mocha": ("#1e1e2e", "#cdd6f4", "#cba6f7", "#181825"), "Nord": ("#2e3440", "#e5e9f0", "#88c0d0", "#20262f"),
    "Paper": ("#f5f3ee", "#2b2d31", "#c8502a", "#ffffff"), "Tokyo": ("#1a1b26", "#c0caf5", "#7aa2f7", "#12131c")}
WORDS = ("menu.items.bg.color", "menu.items.text.color", "menu.items.active.bg.color", "menu.items.active.text.color")
CONDITIONS = ("none", "ready", "printing", "paper", "ink", "cover", "attention", "off", "fault")


def installed():
    """Those of the themes of this computer, Lumen's or not, that say all four."""
    for path in glob.glob("/usr/share/themes/*/openbox-3/themerc"):
        with open(path, errors="replace") as f:
            text = f.read()
        got = [re.findall(r"^\s*%s:\s*(#[0-9a-fA-F]{6})\b" % re.escape(w), text, re.M) for w in WORDS]
        if all(got):
            yield path.split("/")[4], tuple(g[-1] for g in got)


def palette(colours):
    return art.palette(dict(zip(("bg", "fg", "accent", "on"), colours)))


def drawn(condition, phase=None, theme="Mocha", scale=1, size=art.SIZE):
    image = cairo.ImageSurface(cairo.FORMAT_ARGB32, size[0] * scale, size[1] * scale)
    cr = cairo.Context(image)
    cr.scale(scale, scale)
    art.draw_printer(cr, *size, palette(THEMES[theme]), condition, phase)
    image.flush()
    return bytes(image.get_data())


class Colours(unittest.TestCase):
    def test_they_read_on_every_theme(self):
        for name, colours in {**dict(installed()), **THEMES}.items():
            p = palette(colours)
            if art.contrast(p["fg"], p["bg"]) < 7:
                continue            # the theme's own words hardly read
            with self.subTest(name):
                for on in ("bg", "card", "raised", "tint"):
                    self.assertGreaterEqual(art.contrast(p["fg"], p[on]), 4.5, on)
                for on in ("bg", "card", "raised", "tint"):
                    self.assertGreaterEqual(art.contrast(p["soft"], p[on]), 4.5, on)
                for on in ("bg", "card", "raised"):
                    for state in ("green", "amber", "red", "mark", "busy"):
                        self.assertGreaterEqual(art.contrast(p[state], p[on]), 2.9, (state, on))

    def test_no_state_is_taken_for_another(self):
        self.assertAlmostEqual(art.apart((1, 1, 1), (0, 0, 0)), 100, delta=.5)
        for name, colours in {**dict(installed()), **THEMES}.items():
            p = palette(colours)
            printing = art.colour_of("printing", p)
            for other in ("ready", "paper", "fault"):
                with self.subTest(name, other=other):
                    self.assertGreaterEqual(art.apart(printing, art.colour_of(other, p)), art.APART)
        for name in ("Mocha", "Nord", "Tokyo"):     # where the theme's own can be told, it is that
            p = palette(THEMES[name])
            self.assertEqual(p["busy"], p["mark"])

    def test_only_as_far_as_needed(self):
        self.assertEqual(art.readable((1, 1, 1), (0, 0, 0)), (1, 1, 1))
        self.assertGreaterEqual(art.contrast(art.readable((.5, .5, .5), (.5, .5, .5)), (.5, .5, .5)), 4.5)

    def test_each_condition_has_its_own(self):
        p = palette(THEMES["Mocha"])
        for condition, name in (("ready", "green"), ("printing", "busy"), ("paper", "amber"), ("ink", "amber"),
                                ("attention", "amber"),
                                ("cover", "amber"), ("fault", "red"), ("off", "soft")):
            self.assertEqual(art.colour_of(condition, p), p[name])


class Drawings(unittest.TestCase):
    def test_each_condition_is_drawn_otherwise(self):
        for theme in ("Mocha", "Paper"):
            self.assertEqual(len({drawn(c, theme=theme) for c in CONDITIONS}), len(CONDITIONS))
            # a small one has no room for what is in its mark: the ink's is as any other's
            small = [c for c in CONDITIONS if c != "ink"]
            self.assertEqual(len({drawn(c, theme=theme, size=(62, 46)) for c in small}), len(small))

    def test_a_jam_is_not_drawn_as_a_missing_sheet(self):
        """Behind, where the paper waits: as in one that is ready, and otherwise when there is none."""
        def behind(condition):
            data, row = drawn(condition), art.SIZE[0] * 4
            return b"".join(data[y * row + 110 * 4:y * row + 170 * 4] for y in range(24, 50))
        # the light around it is of the state's colour, but does not go over the sheet
        self.assertEqual(behind("attention"), behind("ready"))
        self.assertNotEqual(behind("paper"), behind("ready"))

    def test_the_sheet_comes_out(self):
        self.assertEqual(len({drawn("printing", p) for p in (0, .2, .4, .6, .95)}), 5)
        self.assertEqual(drawn("ready", .2), drawn("ready", .6))
        far = [art.out(i / 100)[0] for i in range(100)]
        self.assertEqual((far, far[0], far[-1]), (sorted(far), 0, 1))
        self.assertTrue(all(0 <= seen <= 1 for _far, seen in map(art.out, (i / 100 for i in range(100)))))

    def test_at_twice_the_size_it_has_more_detail(self):
        once, twice = drawn("ready"), drawn("ready", scale=2)
        self.assertGreater(len(set(zip(*[iter(twice)] * 4))), len(set(zip(*[iter(once)] * 4))))

    def test_every_icon_draws_something_inside_its_square(self):
        for name in art.ICONS:
            image = cairo.ImageSurface(cairo.FORMAT_A8, 32, 32)
            cr = cairo.Context(image)
            cr.translate(8, 8)
            art.draw_icon(cr, name, 16)
            image.flush()
            data, step = bytes(image.get_data()), image.get_stride()
            ink = [(x, y) for y in range(32) for x in range(32) if data[y * step + x]]
            self.assertGreater(len(ink), 10, name)
            self.assertTrue(all(8 <= x < 24 and 8 <= y < 24 for x, y in ink), name)


if __name__ == "__main__":
    unittest.main()
