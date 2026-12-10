"""Cross-edition regression checks. The optional Edge tests exercise a real static build."""
import base64
from functools import partial
import hashlib
from http.server import ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import threading
import unittest
from zipfile import ZipFile

from tools.build_web_studio import build, PreviewHandler, SOURCE
from studio_model import project_digest, project_signature, required_bindings, validate_project
from studio_templates import templates
from tests.studio_test_rasters import compare_resources


def projects():
    examples = list(templates().values())
    # Signature is shared with the panel. Include Unicode, defaults, and all three page slots.
    examples.append({"version": 1, "name": "Player 🎮 / 時刻", "pages": [
        {"name": "Accueil", "id": "home", "widgets": [
            {"id": "a", "label": "Café", "type": "button", "w": 180, "h": 50, "x": 10, "y": 30,
             "action": {"type": "page", "target": "score"}},
            {"id": "b", "type": "button", "w": 150, "h": 90, "x": 50, "y": 45,
             "action": {"type": "event", "target": " new round "}},
            {"id": "web", "type": "button", "x": 80, "y": 247, "w": 80, "h": 70,
             "action": {"type": "url", "target": "https://example.com?email=me@example.com"}}]},
        {"name": "Score", "id": "score", "widgets": [
            {"type": "value", "id": "hp", "x": 20, "y": 90, "w": 100, "h": 80,
             "source": {"type": "json", "target": "Game", "key": "player.hp"}, "textAlign": "center"},
            {"type": "button", "id": "focus", "x": 12, "y": 190, "w": 130, "h": 50, "textAlign": "center",
             "action": {"type": "focus", "target": " Scoreboard "}},
            {"type": "button", "id": "launch", "x": 160, "y": 190, "w": 130, "h": 50,
             "action": {"type": "app", "target": "Scoreboard"}}]},
        {"name": "Clock", "id": "clock", "background": "#AACCEE", "widgets": []}]})
    return examples


class PortableProjectTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node is needed for JavaScript parity tests")
    def test_signature_matches_desktop(self):
        inputs = projects()
        program = """
          import fs from 'node:fs';
          import {validateProject, projectDigest, requiredBindings} from './web_studio/model.js';
          const cases = JSON.parse(fs.readFileSync(0, 'utf8'));
          console.log(JSON.stringify(await Promise.all(cases.map(async p => {
            const validated = validateProject(p);
            return [validated, await projectDigest(p), requiredBindings(validated)];
          }))));
        """
        run = subprocess.run(["node", "--input-type=module", "-e", program], cwd=SOURCE, check=True,
                             input=json.dumps(inputs).encode(), capture_output=True)
        expected = []
        for project in inputs:
            validated = validate_project(project)
            expected.append([validated, project_digest(project), required_bindings(validated)])
        self.assertEqual(json.loads(run.stdout), expected)


class QuietHandler(PreviewHandler):
    def log_message(self, format, *args):
        pass


@unittest.skipUnless(os.environ.get("L99_STUDIO_TEST_BROWSER"), "set L99_STUDIO_TEST_BROWSER to a Chromium executable")
class BrowserStudioTest(unittest.TestCase):
    def test_codex_status_tile_centers_and_opens_a_thread_page(self):
        from playwright.sync_api import expect
        from build_layout import records
        from studio_compiler import _page_records
        from studio_model import value_address

        design = templates()["blank"]
        summary = templates()["codex"]["pages"][0]["widgets"][1]
        design["pages"][0]["widgets"].append(summary)
        page = self.page
        page.locator("#import-file").set_input_files({
            "name": "status.l99.json", "mimeType": "application/json", "buffer": json.dumps(design).encode()})
        page.locator("#layers").get_by_role("button", name="Thread activity", exact=True).click()
        page.get_by_role("checkbox", name="Center text").check()
        tile = page.locator('#lcd [data-id="summary"]')
        expect(tile.locator(".value-line")).to_have_css("text-align", "center")
        page.get_by_role("button", name="Add Codex threads page").click()
        expect(page.locator("#inspector-content")).to_contain_text("Opens Threads.")
        page.locator("#play-mode").click()
        tile.click()
        lcd = page.locator("#lcd")
        expect(lcd).to_contain_text("Awaiting input")
        lcd.locator('[data-id="name-0"]').click()
        expect(page.locator("#preview-status")).to_contain_text("Focus Review the new layout")
        lcd.get_by_role("button", name="Next", exact=True).click()
        expect(lcd).to_contain_text("Stalled")
        lcd.get_by_role("button", name="Back", exact=True).click()
        expect(tile).to_be_visible()
        page.locator("#edit-mode").click()
        page.locator("#project-menu").click()
        with page.expect_download() as download:
            page.get_by_role("button", name="Export project", exact=False).click()
        normalized = validate_project(json.loads(download.value.path().read_bytes()))
        home, threads = normalized["pages"]
        signature = project_signature(normalized)
        mapping = {home["id"]: 1, threads["id"]: 24}
        display, _ = _page_records(0, home, mapping, signature)
        record = next(pos for pos, (kind, _, _) in records(display, 0, len(display), "<HHB") if kind == 1)
        self.assertEqual(struct.unpack_from("<6H5B", display, record+5),
                         (value_address(0, 0), 20, 20, 80, 299, 101, 20, 20, 3, 0, 1))
        actual = page.evaluate("""async ([home, mapping, signature]) => {
          const {pageRecords} = await import('./compiler/records.js');
          return Array.from(pageRecords(0, home, new Map(Object.entries(mapping)), signature).display);
        }""", [home, mapping, signature])
        self.assertEqual(bytes(actual), display)

    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        cls.tmp = cls.enterClassContext(tempfile.TemporaryDirectory())
        build(Path(cls.tmp) / "review")
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietHandler, directory=cls.tmp))
        cls.addClassCleanup(cls.server.server_close)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.server.shutdown)
        cls.url = f"http://127.0.0.1:{cls.server.server_port}/review/"
        pw = cls.enterClassContext(sync_playwright())
        cls.browser = pw.chromium.launch(executable_path=os.environ["L99_STUDIO_TEST_BROWSER"])
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        from playwright.sync_api import expect
        context = self.browser.new_context(accept_downloads=True)
        self.addCleanup(context.close)
        self.page = context.new_page()
        self.errors = []
        self.requests = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.on("request", lambda req: self.requests.append(req.url))
        self.page.goto(self.url)
        expect(self.page.locator("#project-title")).to_have_text("Desk setup")

    def test_edit_preview_save_import_export_and_setup_at_subpath(self):
        from playwright.sync_api import expect
        page = self.page
        page.locator("#play-mode").click()
        page.locator("#lcd").get_by_text("Keyboard tools").click()
        self.assertEqual(page.locator("#stage-label").inner_text(), "Keyboard tools")
        page.locator("#edit-mode").click()
        p = projects()[-1]
        page.locator("#import-file").set_input_files({
            "name": "example.l99.json", "mimeType": "application/json", "buffer": json.dumps(p).encode()})
        expect(page.locator("#project-title")).to_have_text(p["name"])
        page.locator("#save-project").click()
        expect(page.locator("#save-state")).to_have_text("Saved locally")
        page.reload()
        expect(page.locator("#project-title")).to_have_text(p["name"])
        page.locator("#project-menu").click()
        with page.expect_download() as result:
            page.get_by_role("button", name="Export project").click()
        self.assertEqual(json.loads(result.value.path().read_text(encoding="utf-8")), validate_project(p))
        page.locator("#hardware").click()
        self.assertTrue(page.locator("#dialog").is_visible())
        self.assertIn("Connect", page.locator("#dialog-body").inner_text())
        self.assertFalse(self.errors, self.errors)
        self.assertTrue(all(url.startswith(self.url) or url.startswith("blob:") for url in self.requests), self.requests)
        self.assertFalse(any("/api/" in url for url in self.requests))

    def simulate_lcd(self, project):
        page = self.page
        page.evaluate("""async signature => {
          const {frame} = await import('./device/protocol.js');
          const words = (...values) => values.flatMap(n => [n >>> 8, n & 255]);
          const fields = new Map();
          window.simulatedCommand = 0;
          const device = {
            getInfo: () => ({usbVendorId: 0xeeef, usbProductId: 0x268a}),
            async open() {
              let input;
              this.readable = new ReadableStream({start(c) {input = c;}});
              this.writable = new WritableStream({write(bytes) {
                const body = bytes.slice(3, -2), addr = body[1] * 256 + body[2];
                if (body[0] === 16) {
                  if (addr === 0x600) window.simulatedCommand = 0;
                  else {
                    fields.set(addr, body.slice(3));
                    let reading = document.getElementById('sim-' + addr);
                    if (!reading) {
                      reading = document.createElement('output');
                      reading.hidden = true; reading.id = 'sim-' + addr; document.body.append(reading);
                    }
                    reading.textContent = new TextDecoder('gbk').decode(body.slice(3)).split(String.fromCharCode(0))[0];
                  }
                  return;
                }
                const data = addr === 0x7000 ? words(1) : addr === 0x600 ?
                  words(window.simulatedCommand, window.simulatedCommand ? 0x5354 : 0, ...signature) :
                  fields.get(addr) || new Uint8Array(40);
                input.enqueue(frame([...body, ...data]));
              }});
            },
            setSignals: async () => {}, close: async () => {},
          };
          const mock = new EventTarget();
          mock.requestPort = async () => {
            window.chooserSawClick = navigator.userActivation.isActive;
            return device;
          };
          Object.defineProperty(navigator, 'serial', {configurable: true, value: mock});
        }""", project_signature(project))

    def test_live_connection_simulated_touch_appears_as_a_user_opened_link(self):
        from playwright.sync_api import expect
        page = self.page
        self.simulate_lcd(templates()["starter"])
        page.locator("#device-card").click()
        page.get_by_role("button", name="Connect keyboard", exact=True).click()
        expect(page.locator("#web-session-status")).to_contain_text("Connected · Home")
        self.assertTrue(page.evaluate("window.chooserSawClick"))
        page.evaluate("window.simulatedCommand = 0x5101")  # Desk setup's Discord tile
        page.get_by_role("button", name="Activity", exact=True).click()
        expect(page.locator(".web-events")).to_contain_text("Discord", timeout=12000)
        self.assertEqual(page.locator(".web-events a").get_attribute("href"), "https://discord.com/channels/@me")
        self.assertEqual(len(page.context.pages), 1)
        page.get_by_role("button", name="Connect", exact=True).click()
        page.get_by_role("button", name="Disconnect keyboard").click()
        expect(page.get_by_role("button", name="Connect keyboard", exact=True)).to_be_enabled()
        self.assertFalse(self.errors, self.errors)

    def test_codex_paging_writes_confirmed_taps_and_live_data_to_simulated_lcd(self):
        from playwright.sync_api import expect
        from studio_model import command_id, value_address
        project = templates()["codex"]
        page = self.page
        self.simulate_lcd(project)
        page.locator("#import-file").set_input_files({"name": "codex.l99.json", "mimeType": "application/json",
                                                    "buffer": json.dumps(project).encode()})
        expect(page.locator("#project-title")).to_have_text("Codex Companion")
        page.evaluate("""() => {
          window.showOpenFilePicker = async () => [{getFile: async () => new File([JSON.stringify({
            version:1, updatedAt: Date.now()/1000, online:true,
            threads:Array.from({length:8}, (_, i) => ({name:'Task ' + (i+1), status: i===7?'Awaiting input':'Working'}))
          })], 'Codex status.json', {type:'application/json'})}];
        }""")
        page.get_by_role("button", name="Connect Codex feed").click()
        page.get_by_role("button", name="Choose file").click()
        expect(page.locator("#dialog-body")).to_contain_text("Live file")
        page.locator("#dialog-close").click()
        page.locator("#device-card").click()
        page.get_by_role("button", name="Connect keyboard", exact=True).click()
        widgets = project["pages"][0]["widgets"]
        slots = {w["id"]: i for i, w in enumerate(widgets)}
        first = page.locator(f"#sim-{value_address(0, slots['name-0'])}")
        summary = page.locator(f"#sim-{value_address(0, slots['summary'])}")
        expect(first).to_have_text("Task 1")
        expect(summary).to_contain_text("1 needs attention")
        for button, title in [("next", "Task 4"), ("next", "Task 7"), ("prev", "Task 4")]:
            page.evaluate("n => { window.simulatedCommand = n; }", command_id(0, slots[button]))
            expect(first).to_have_text(title, timeout=15000)
        page.get_by_role("button", name="Disconnect keyboard").click()
        self.assertFalse(self.errors, self.errors)

    def test_codex_template_pages_samples_and_a_chosen_live_feed(self):
        from playwright.sync_api import expect
        page = self.page
        page.locator("#project-menu").click()
        page.get_by_role("button", name="New project").click()
        page.get_by_role("button", name="Codex Companion").click()
        expect(page.locator("#project-title")).to_have_text("Codex Companion")
        page.locator("#play-mode").click()
        expect(page.locator("#mode-label")).to_contain_text("Sample threads")
        lcd = page.locator("#lcd")
        expect(lcd).to_contain_text("Awaiting input")
        lcd.get_by_text("Next", exact=True).click()
        expect(lcd).to_contain_text("2/2")
        expect(lcd).to_contain_text("Stalled")
        lcd.get_by_text("Previous", exact=True).click()
        expect(lcd).to_contain_text("1/2")
        page.locator("#edit-mode").click()
        page.get_by_role("button", name="Connect Codex feed").click()
        self.assertEqual(page.get_by_role("link", name="Download Codex Feed for Windows").get_attribute("href"),
                         "./downloads/L99-Codex-Feed-Windows.zip")
        page.evaluate("""() => {
          window.feed = {version:1, online:true, updatedAt:Date.now()/1000, threads:
            ['Paint palette','Clock layout','Photo grid','Match tracker'].map((name,i)=>({name,status:i ? 'Done':'Thinking'}))};
          window.feedReads = [];
          window.showOpenFilePicker = async () => [{getFile: async () => {
            window.feedReads.push(Date.now());
            return new File([JSON.stringify(window.feed)], 'Codex status.json', {type:'application/json'});
          }}];
        }""")
        page.get_by_role("button", name="Choose file").click()
        expect(page.locator("#dialog-body")).to_contain_text("Live file · Codex status.json")
        page.locator("#dialog-close").click()
        page.evaluate("window.feedReads.length = 0")
        page.locator("#play-mode").click()
        expect(page.locator("#mode-label")).not_to_contain_text("Sample threads")
        expect(lcd).to_contain_text("Paint palette")
        self.assertEqual(page.evaluate("feedReads.filter(t => t - feedReads[0] < 500).length"), 1)
        lcd.get_by_text("Next", exact=True).click()
        expect(lcd).to_contain_text("Match tracker")
        expect(lcd).not_to_contain_text("Paint palette")
        page.evaluate("window.feed.online = false")
        expect(lcd).to_contain_text("Codex offline", timeout=9000)
        expect(lcd).not_to_contain_text("Match tracker")
        self.assertFalse(self.errors, self.errors)

    def test_large_image_project_can_be_imported_and_reduced_for_export(self):
        import zlib
        # Real PNG with a large ancillary text chunk. It decodes to one tiny pixel.
        def chunk(kind, payload):
            return (struct.pack(">I", len(payload)) + kind + payload +
                    struct.pack(">I", zlib.crc32(kind + payload) & 0xffffffff))
        png = (bytes.fromhex("89504e470d0a1a0a") +
               chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)) +
               chunk(b"tEXt", b"Note\0" + b"x" * 1_420_000) +
               chunk(b"IDAT", zlib.compress(bytes([0, 20, 70, 90]))) + chunk(b"IEND", b""))
        data_url = "data:image/png;base64," + base64.b64encode(png).decode()
        widgets = [{"id": f"pic{i}", "type": "image", "label": f"Photo {i}", "x": 2, "y": i * 24,
                    "w": 26, "h": 20, "image": data_url} for i in range(13)]
        sample = {"version": 1, "name": "Photo wall", "pages": [{"id": "home", "name": "Home", "widgets": widgets}]}
        src = Path(self.tmp) / "photo-wall.l99.json"
        src.write_text(json.dumps(sample), encoding="utf-8")
        self.assertGreater(src.stat().st_size, 23 * 1024**2)
        page = self.page
        page.locator("#import-file").set_input_files(src)
        page.get_by_text("Photo wall", exact=True).wait_for()
        page.locator("#project-menu").click()
        page.get_by_role("button", name="Export project").click()
        self.assertIn("23 MiB", page.locator(".dialog-error").inner_text())
        page.locator("#dialog-close").click()
        page.locator("#layers").get_by_role("button", name="Photo 0", exact=True).click()
        page.get_by_role("button", name="Delete", exact=True).click()
        page.locator("#layers").get_by_role("button", name="Photo 1", exact=True).click()
        page.get_by_role("button", name="Duplicate", exact=True).click()
        self.assertIn("23 MiB", page.locator("#toast").inner_text())
        self.assertEqual(page.locator("#layer-count").inner_text(), "12")
        page.locator("#project-menu").click()
        with page.expect_download() as result:
            page.get_by_role("button", name="Export project").click()
        self.assertLessEqual(result.value.path().stat().st_size, 23 * 1024**2)
        self.assertFalse(self.errors, self.errors)

    def test_browser_file_scope_and_opt_in_usb(self):
        page = self.page
        page.evaluate(r"""() => {
          navigator.serial.requestPort = async () => {
            window.portRequests = (window.portRequests || 0) + 1;
            throw new DOMException('Cancelled', 'NotFoundError');
          };
          window.showOpenFilePicker = async ({types}) => [{
            getFile: async () => types[0].description === 'JSON data'
              ? new File(['\uFEFF{"player":{"health":[73]},"description":"' + 'x'.repeat(70000) + '"}'], 'score.json')
              : new File(['Old match\n' + 'x'.repeat(100000) + '\n Match won! \n\n'], 'match.log')
          }];
        }""")
        project = {"version": 1, "name": "Game status", "pages": [{"id": "home", "name": "Home", "widgets": [
            {"id": "score", "type": "value", "label": "Game score", "x": 0, "y": 20, "w": 160, "h": 64,
             "source": {"type": "json", "target": "Score", "key": "player.health.0"}},
            {"id": "match", "type": "value", "label": "Game log", "x": 0, "y": 120, "w": 160, "h": 64,
             "source": {"type": "text", "target": "Match log"}}]}]}
        file = {"name": "game.l99.json", "mimeType": "application/json", "buffer": json.dumps(project).encode()}
        page.locator("#import-file").set_input_files(file)
        layer = page.locator("#layers").get_by_role("button", name="Game score")
        layer.click()
        page.get_by_role("button", name="Choose file").click()
        page.get_by_text("Live file · score.json").wait_for()
        page.locator("#layers").get_by_role("button", name="Game log").click()
        page.get_by_role("button", name="Choose file").click()
        page.get_by_text("Live file · match.log").wait_for()
        page.locator("#play-mode").click()
        page.locator("#lcd").get_by_text("73", exact=True).wait_for()
        page.locator("#lcd").get_by_text("Match won!", exact=True).wait_for()
        page.locator("#edit-mode").click()
        self.assertEqual(page.evaluate("window.portRequests || 0"), 0)
        page.locator("#device-card").click()
        page.get_by_role("button", name="Connect keyboard").click()
        page.get_by_text("No L99 display was selected.").wait_for()
        self.assertEqual(page.evaluate("window.portRequests"), 1)
        page.locator("#dialog-close").click()
        page.locator("#import-file").set_input_files({**file, "name": "another-game.l99.json"})
        page.get_by_text("Page properties", exact=True).wait_for()
        layer.click()
        self.assertTrue(page.get_by_role("button", name="Choose file").is_visible())
        self.assertEqual(page.get_by_text("Live file · score.json").count(), 0)
        self.assertFalse(self.errors, self.errors)

    def test_centered_button_raster_geometry_in_both_compilers(self):
        from studio_compiler import render_page

        def button(widget_id, x, y, w, h, *, label="HH", icon=False, center=True):
            return {"id": widget_id, "type": "button", "label": label, "size": 22,
                    "color": "#000000", "textColor": "#ffffff", "x": x, "y": y, "w": w, "h": h,
                    "action": {"type": "none", "target": ""}, **({"icon": "clock"} if icon else {}),
                    **({"textAlign": "center"} if center else {})}

        wide = button("wide", 0, 0, 160, 88)
        with_icon = button("wide-icon", 160, 0, 160, 88, icon=True)
        narrow = button("narrow", 0, 100, 54, 56)
        no_room = button("no-room", 80, 100, 54, 56, icon=True)
        icon_only = button("icon-only", 160, 100, 18, 56, label="", icon=True)
        auto = button("auto", 0, 200, 160, 88, icon=True, center=False)
        project = validate_project({"version": 1, "name": "Label placement", "pages": [
            {"id": "home", "name": "Home", "background": "#000000",
             "widgets": [wide, with_icon, narrow, no_room, icon_only, auto]}]})

        web = self.page.evaluate("""async page => {
          const {renderPage} = await import('./compiler/artwork.js');
          const pixels = await renderPage(page);
          const ink = [];
          for (let i=0; i<pixels.length; i+=2) if ((pixels[i+1] & 15) >= 8) ink.push(i/2);
          return ink;
        }""", project["pages"][0])
        native = render_page(project, "home").convert("L").tobytes()
        for edition, ink in (("browser", web), ("desktop", [i for i, g in enumerate(native) if g >= 128])):
            points = [(i % 320, i // 320) for i in ink]

            def crop(widget):
                x, y = widget["x"], widget["y"]
                return {(px-x, py-y) for px, py in points
                        if x <= px < x + widget["w"] and y <= py < y + widget["h"]}

            def assert_center(mask, x, y, tolerance):
                xs, ys = zip(*mask)
                self.assertAlmostEqual((min(xs) + max(xs) + 1) / 2, x, delta=tolerance)
                self.assertAlmostEqual((min(ys) + max(ys) + 1) / 2, y, delta=tolerance)

            with self.subTest(edition=edition):
                letters = crop(wide)
                assert_center(letters, 80, 44, 3)
                self.assertEqual({p for p in crop(with_icon) if p[0] >= 32}, letters)
                assert_center(crop(with_icon) - letters, 16, 44, 2)
                self.assertEqual(crop(narrow), crop(no_room))
                assert_center(crop(narrow), 27, 28, 3)
                assert_center(crop(icon_only), 9, 28, 2)
                self.assertNotEqual(crop(auto), crop(with_icon))
        self.assertFalse(self.errors, self.errors)

    @unittest.skipUnless(os.environ.get("L99_STUDIO_TEST_FACTORY", "").lower().endswith(".zip"),
                         "set L99_STUDIO_TEST_FACTORY to the original AULA ZIP")
    def test_browser_kit_matches_desktop_except_raster_artwork(self):
        from PIL import Image
        from build_layout import STOCK_HASH
        from studio_compiler import compile_project
        from studio_desktop import IMAGE, vendor_manifest
        project = projects()[-1]
        sample = io.BytesIO()
        Image.new("RGB", (7, 12), (250, 0, 120)).save(sample, "PNG")
        project["pages"][2]["widgets"].append({
            "id": "art", "type": "image", "x": 50, "y": 80, "w": 70, "h": 120,
            "image": "data:image/png;base64," + base64.b64encode(sample.getvalue()).decode()})
        source = Path(os.environ["L99_STUDIO_TEST_FACTORY"])
        native = Path(self.tmp) / "desktop"
        compile_project(project, source, native)
        page = self.page
        page.evaluate("() => { const i = document.createElement('input'); i.type = 'file'; i.id = 'factory-test'; document.body.append(i); }")
        page.locator("#factory-test").set_input_files(str(source))
        with page.expect_download(timeout=180000) as kit:
            page.evaluate("""async project => {
              const file = document.querySelector('#factory-test').files[0];
              const {buildInstallKit} = await import('./kit.js');
              const blob = await buildInstallKit(project, file);
              const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = 'kit.zip'; a.click();
            }""", project)
        with ZipFile(kit.value.path()) as bundle:
            manifest = vendor_manifest()
            self.assertEqual(sorted(bundle.namelist()), sorted([*manifest, IMAGE]))
            for name, info in manifest.items():
                self.assertEqual(hashlib.sha256(bundle.read(name)).hexdigest(), info["sha256"])
            web = bundle.read(IMAGE)
        desktop = (native / IMAGE).read_bytes()
        compare_resources(desktop, web, project, [
            (0, 319, 479, "#10161f"), (1, 25, 130, "#26333f"),
            (2, 85, 120, "#fa0078"), (2, 319, 479, "#aaccee")])
        restored = page.evaluate("""async () => {
          const {restoreResources} = await import('./compiler/index.js');
          return (await restoreResources(document.querySelector('#factory-test').files[0])).sha256;
        }""")
        self.assertEqual(restored, STOCK_HASH)
        self.assertFalse(self.errors, self.errors)


if __name__ == "__main__":
    unittest.main()
