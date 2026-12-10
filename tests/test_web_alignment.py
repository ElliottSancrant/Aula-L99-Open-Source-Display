"""Opt-in pointer integration tests for Studio's layout alignment guides."""
from functools import partial
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

from tools.build_web_studio import build
from tests.test_web_studio import QuietHandler


def tile(name, x, y, w=54, h=42):
    return {"id":name, "type":"label", "label":name, "x":x, "y":y, "w":w, "h":h}


@unittest.skipUnless(os.getenv("L99_STUDIO_TEST_BROWSER"), "set L99_STUDIO_TEST_BROWSER to a Chromium executable")
class AlignmentBrowserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        cls.temp = Path(cls.enterClassContext(TemporaryDirectory()))
        build(cls.temp / "editor")
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietHandler, directory=cls.temp))
        cls.addClassCleanup(server.server_close)
        Thread(target=server.serve_forever, daemon=True).start()
        cls.addClassCleanup(server.shutdown)
        cls.url = f"http://127.0.0.1:{server.server_port}/editor/"
        pw = cls.enterClassContext(sync_playwright())
        cls.browser = pw.chromium.launch(executable_path=os.environ["L99_STUDIO_TEST_BROWSER"])
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        context = self.browser.new_context(viewport={"width":1440, "height":900})
        self.addCleanup(context.close)
        self.page = context.new_page()

    def open_layout(self, widgets, url=None):
        from playwright.sync_api import expect
        page = self.page
        layout = {"version":1, "name":"Alignment fixture", "pages":[
            {"id":"home", "name":"Home", "widgets":widgets}]}
        page.goto(url or self.url)
        expect(page.locator("#project-title")).to_have_text("Desk setup")
        page.locator("#import-file").set_input_files({
            "name":"snap.json", "mimeType":"application/json", "buffer":json.dumps(layout).encode()})
        expect(page.locator("#project-title")).to_have_text(layout["name"])
        self.lcd = page.locator("#lcd")
        self.mover = self.lcd.locator('.widget[data-id="mover"]')

    def box(self):
        return self.mover.evaluate("""el => ['left','top','width','height'].map(
            key => parseInt(el.style[key],10))""")

    def start_drag(self, target_x, target_y, corner=None):
        """Move the real pointer to an unsnapped proposal in LCD coordinates."""
        mouse = self.page.mouse
        x, y, width, height = self.box()
        element = self.mover
        if corner:
            self.mover.click()
            element = self.mover.locator(f'[data-corner="{corner}"]')
            if "e" in corner:
                x += width
            if "s" in corner:
                y += height
        rect = element.bounding_box()
        px, py = rect["x"] + rect["width"]/2, rect["y"] + rect["height"]/2
        self.scale = self.lcd.bounding_box()["width"] / 320
        mouse.move(px, py)
        mouse.down()
        self.origin = (px, py, x, y)
        self.move_to(target_x, target_y)

    def move_to(self, x, y):
        px, py, initial_x, initial_y = self.origin
        self.page.mouse.move(px + (x - initial_x)*self.scale, py + (y - initial_y)*self.scale)

    def assert_guide(self, axis, position):
        from playwright.sync_api import expect
        guide = self.lcd.locator(f'.alignment-guide[data-axis="{axis}"][data-position="{position}"]')
        expect(guide).to_be_visible()
        bounds = guide.bounding_box()
        lcd = self.lcd.bounding_box()
        # Allow the device edge to draw its stroke just inside the clipped LCD.
        self.assertAlmostEqual(bounds[axis], lcd[axis] + self.scale*position, delta=1 + self.scale)
        self.assertEqual(guide.evaluate("el => getComputedStyle(el).pointerEvents"), "none")

    def assert_clear(self):
        from playwright.sync_api import expect
        expect(self.lcd.locator(".alignment-guide, .spacing-guide")).to_have_count(0)

    def test_screen_center_at_reduced_zoom_persists_only_widget_geometry(self):
        from playwright.sync_api import expect
        self.open_layout([tile("mover", 29, 73)])
        while self.lcd.bounding_box()["width"] / 320 > 0.65:
            self.page.locator("#zoom-out").click()
        # Seven LCD pixels are within five pointer pixels at this zoom.
        self.start_drag(140, 212)
        self.assertLess(self.scale * 7, 5)
        self.assert_guide("x", 160)
        self.assert_guide("y", 240)
        self.assertEqual(self.box(), [133, 219, 54, 42])
        self.page.mouse.up()
        self.assert_clear()
        self.page.locator("#undo").click()
        self.assertEqual(self.box(), [29, 73, 54, 42])
        self.page.locator("#redo").click()
        self.page.locator("#save-project").click()
        expect(self.page.locator("#save-state")).to_have_text("Saved locally")
        self.page.reload()
        expect(self.page.locator("#project-title")).to_have_text("Alignment fixture")
        self.assertEqual(self.box(), [133, 219, 54, 42])
        self.assert_clear()

    def test_screen_edges_and_guides_clear_while_moving(self):
        self.open_layout([tile("mover", 29, 73)])
        self.start_drag(2, 2)
        self.assert_guide("x", 0)
        self.assert_guide("y", 0)
        self.assertEqual(self.box()[:2], [0, 0])
        self.move_to(81, 110)
        self.assert_clear()
        self.assertEqual(self.box()[:2], [81, 110])
        self.move_to(264, 436)
        self.assert_guide("x", 320)
        self.assert_guide("y", 480)
        self.assertEqual(self.box()[:2], [266, 438])
        self.page.mouse.up()
        self.assert_clear()

    def test_neighbor_edges_centers_and_alt_bypass(self):
        self.open_layout([tile("mover", 29, 175), tile("neighbor", 182, 76, 64, 78)])
        self.start_drag(130, 155)
        self.assert_guide("x", 182)
        self.assert_guide("y", 154)
        self.assertEqual(self.box()[:2], [128, 154])
        self.move_to(188, 95)
        self.assert_guide("x", 214)
        self.assert_guide("y", 115)
        self.assertEqual(self.box()[:2], [187, 94])
        self.page.keyboard.down("Alt")
        try:
            self.move_to(189, 96)
            self.assert_clear()
            self.assertEqual(self.box()[:2], [189, 96])
            self.page.mouse.up()
        finally:
            self.page.keyboard.up("Alt")
        self.assert_clear()

    def test_two_equal_gaps(self):
        from playwright.sync_api import expect
        self.open_layout([tile("left", 30, 100, 44, 60), tile("right", 204, 100, 22, 60),
                          tile("mover", 29, 210)])
        self.start_drag(114, 110)
        guides = self.lcd.locator('.spacing-guide[data-axis="x"][data-gap="38"]')
        expect(guides).to_have_count(2)
        for guide in guides.all():
            expect(guide).to_be_visible()
        x, _, width, _ = self.box()
        self.assertEqual(x - 74, 204 - (x + width))
        self.assertEqual(x, 112)
        self.page.mouse.up()
        self.assert_clear()

    def test_escape_cancels_drag_without_undo_step(self):
        from playwright.sync_api import expect
        self.open_layout([tile("mover", 29, 73)])
        was_disabled = self.page.locator("#undo").is_disabled()
        self.start_drag(132, 219)
        self.assert_guide("x", 160)
        self.page.keyboard.press("Escape")
        self.page.mouse.up()
        self.assert_clear()
        self.assertEqual(self.box(), [29, 73, 54, 42])
        if was_disabled:
            expect(self.page.locator("#undo")).to_be_disabled()
        else:
            self.page.locator("#undo").click()
            expect(self.page.locator("#project-title")).to_have_text("Desk setup")

    def test_resize_snaps_corner_and_preserves_opposite_corner(self):
        self.open_layout([tile("mover", 32, 37), tile("neighbor", 182, 138, 64, 78)])
        self.start_drag(184, 140, "se")
        self.assert_guide("x", 182)
        self.assert_guide("y", 138)
        self.assertEqual(self.box(), [32, 37, 150, 101])
        self.page.mouse.up()
        self.assert_clear()

    def test_desktop_editor_uses_same_snap_with_isolated_storage(self):
        from l99_studio import Handler, Studio
        from playwright.sync_api import expect
        home = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch("l99_studio.devices", return_value={"connected":False, "label":"Offline"}))
        server = self.enterContext(ThreadingHTTPServer(("127.0.0.1", 0), Handler))
        server.studio = Studio(home)
        server.token = secrets.token_urlsafe(32)
        server.address = f"127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        self.open_layout([tile("mover", 29, 73)], f"http://{server.address}/?launch={server.token}")
        self.start_drag(131, 221)
        self.assert_guide("x", 160)
        self.assert_guide("y", 240)
        self.page.mouse.up()
        self.assert_clear()
        self.page.locator("#save-project").click()
        expect(self.page.locator("#save-state")).to_have_text("Saved locally")
        widget = json.loads((home / "project.json").read_text(encoding="utf-8"))["pages"][0]["widgets"][0]
        self.assertEqual([widget[k] for k in ("x", "y", "w", "h")], [133, 219, 54, 42])


if __name__ == "__main__":
    unittest.main()
