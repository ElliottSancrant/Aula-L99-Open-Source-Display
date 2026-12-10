"""Open the released editor ZIP from disk in Chromium with its default file security."""
import hashlib
import json
import os
from pathlib import Path
import re
import struct
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from tools.build_web_studio import build
from studio_model import validate_project
from studio_templates import templates
from tests.studio_test_rasters import compare_resources


@unittest.skipUnless(os.getenv("L99_STUDIO_TEST_BROWSER"), "set L99_STUDIO_TEST_BROWSER to the Edge executable")
class FileStudioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        cls.work = Path(cls.enterClassContext(TemporaryDirectory(prefix="L99 local file QA ")))
        released = os.getenv("L99_STUDIO_TEST_WEB_RELEASE")
        if released:
            archive = Path(released)
        else:
            archive = cls.work / "Studio.zip"
            build(cls.work / "build", archive=archive)
        cls.extracted = cls.work / "Extracted Studio files"
        with ZipFile(archive) as package:
            package.extractall(cls.extracted)
        cls.entry = (cls.extracted / "index.html").as_uri()
        player = cls.enterClassContext(sync_playwright())
        # No file-access switches, HTTP server, fixture routes for assets or persistent profile.
        cls.browser = player.chromium.launch(executable_path=os.environ["L99_STUDIO_TEST_BROWSER"])
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        from playwright.sync_api import expect
        context = self.browser.new_context(accept_downloads=True, viewport={"width":1440, "height":900})
        self.addCleanup(context.close)
        self.network = []
        self.errors = []
        def reject_network(route):
            self.network.append(route.request.url)
            route.abort()
        context.route(re.compile(r"^https?://"), reject_network)
        context.add_init_script("""(() => {
          const serial = navigator.serial;
          window.l99SerialCapability = {
            secure:isSecureContext, api:typeof serial?.requestPort === 'function',
            allowed:document.featurePolicy?.allowsFeature('serial')
          };
          window.l99PortCalls = 0;
          if (serial) for (const name of ['getPorts','requestPort']) {
            serial[name] = async () => { window.l99PortCalls++; throw Error('Unexpected USB access in file test'); };
          }
        })()""")
        self.page = context.new_page()
        self.page.on("pageerror", lambda err: self.errors.append(str(err)))
        self.page.goto(self.entry)
        self.assertTrue(self.page.url.startswith("file:///"))
        expect(self.page.locator("#project-title")).to_have_text("Desk setup", timeout=8000)

    def tearDown(self):
        self.assertEqual(self.page.evaluate("window.l99PortCalls"), 0)
        self.assertEqual(self.network, [])
        self.assertEqual(self.errors, [])

    def test_icons_templates_preview_edits_persistence_and_project_exchange(self):
        from playwright.sync_api import expect
        p = self.page
        # The Discord chat glyph belongs to the bundled icon data, separate from the editor's own controls.
        glyph = p.locator('#lcd [data-id="discord"] .glyph').first
        ink = glyph.evaluate(r"""async el => {
          const encoded = getComputedStyle(el).maskImage.match(/data:image\/png;base64,[A-Za-z0-9+/=]+/);
          if (!encoded) return false;
          const img = new Image(); img.src = encoded[0]; await img.decode();
          const ctx = document.createElement('canvas').getContext('2d');
          ctx.drawImage(img, 0, 0);
          return ctx.getImageData(0,0,img.width,img.height).data.some((n,i) => i%4===3 && n>0);
        }""")
        self.assertTrue(ink)
        p.locator("#project-menu").click()
        p.get_by_role("button", name="New project").click()
        for name in ("Desk setup", "Codex Companion", "Game desk", "Factory tools", "Blank canvas"):
            expect(p.locator("#dialog-body").get_by_role("button", name=name)).to_be_visible()
        p.get_by_role("button", name="Codex Companion").click()
        expect(p.locator("#project-title")).to_have_text("Codex Companion")
        p.locator("#play-mode").click()
        lcd = p.locator("#lcd")
        expect(lcd).to_contain_text("Awaiting input")
        lcd.get_by_text("Next", exact=True).click()
        expect(lcd).to_contain_text("2/2")
        expect(lcd).to_contain_text("Stalled")
        lcd.get_by_text("Previous", exact=True).click()
        expect(lcd).to_contain_text("1/2")
        p.locator("#edit-mode").click()
        p.get_by_role("button", name="Connect Codex feed").click()
        expect(p.locator("#dialog-body")).to_contain_text("Enable Codex Feed at sign-in.cmd")
        feed_link = p.get_by_role("link", name="Download Codex Feed for Windows")
        with p.expect_download() as received:
            feed_link.click()
        self.assertEqual(received.value.suggested_filename, "L99-Codex-Feed-Windows.zip")
        with ZipFile(received.value.path()) as feed:
            for action in ("Start Codex Feed.cmd", "Enable Codex Feed at sign-in.cmd",
                           "Disable Codex Feed at sign-in.cmd", "codex_feed_startup.py"):
                self.assertIn(action, feed.namelist())
        p.locator("#dialog-close").click()
        # Open a desktop-normalized design, add one label, and send it back through JSON.
        original = templates()["game"]
        p.locator("#import-file").set_input_files({
            "name":"from-desktop.l99.json", "mimeType":"application/json",
            "buffer":json.dumps(original, ensure_ascii=False).encode()})
        expect(p.locator("#project-title")).to_have_text(original["name"])
        p.locator('#library-grid [data-add="label"]').click()
        expected_count = len(original["pages"][0]["widgets"]) + 1
        expect(p.locator("#layer-count")).to_have_text(str(expected_count))
        p.locator("#save-project").click()
        expect(p.locator("#save-state")).to_have_text("Saved locally")
        p.reload()
        expect(p.locator("#project-title")).to_have_text(original["name"])
        expect(p.locator("#layer-count")).to_have_text(str(expected_count))
        p.locator("#project-menu").click()
        with p.expect_download() as received:
            p.get_by_role("button", name="Export project").click()
        exported = validate_project(json.loads(received.value.path().read_text(encoding="utf-8")))
        widgets = exported["pages"][0]["widgets"]
        self.assertEqual(widgets[:-1], original["pages"][0]["widgets"])
        self.assertEqual(widgets[-1]["type"], "label")

    def test_serial_capability_and_connection_button_without_accessing_ports(self):
        p = self.page
        capability = p.evaluate("window.l99SerialCapability")
        p.locator("#device-card").click()
        connect = p.get_by_role("button", name="Connect keyboard", exact=True)
        self.assertTrue(connect.is_visible())
        if capability["secure"] and capability["api"] and capability["allowed"] is not False:
            self.assertTrue(connect.is_enabled())
        else:
            self.assertTrue(connect.is_disabled())

    def build_download(self, fixture, format_name, build_label, download_label):
        from playwright.sync_api import expect
        page = self.page
        page.locator("#dialog-body input[type=file]").set_input_files(fixture)
        page.get_by_label("Build format").select_option(format_name)
        page.get_by_role("button", name=build_label, exact=True).click()
        link = page.get_by_role("link", name=download_label, exact=True)
        expect(link).to_be_visible(timeout=180_000)
        with page.expect_download(timeout=120_000) as result:
            link.click()
        return result.value

    @unittest.skipUnless(os.getenv("L99_STUDIO_TEST_FACTORY", "").lower().endswith(".zip"),
                         "set L99_STUDIO_TEST_FACTORY to the supported AULA ZIP for local compiler checks")
    def test_focus_action_exports_to_windows_and_compiles_as_a_host_command(self):
        from playwright.sync_api import expect
        from studio_compiler import compile_project
        from studio_desktop import IMAGE
        from studio_model import project_signature

        widgets = [
            {"id": widget_id, "type": "button", "label": label, "x": x, "y": 0, "w": 160, "h": 480,
             "action": {"type": "app", "target": "Image editor"}}
            for widget_id, label, x in [("launch", "Launch", 0), ("switch", "Switch", 160)]
        ]
        project = {"version": 1, "name": "Window switcher",
                   "pages": [{"id": "home", "name": "Home", "widgets": widgets}]}
        p = self.page
        p.locator("#import-file").set_input_files({
            "name": "design.l99.json", "mimeType": "application/json", "buffer": json.dumps(project).encode()})
        p.locator("#layers").get_by_role("button", name="Switch", exact=True).click()
        p.get_by_label("On tap").select_option(label="Focus a running app")
        connection = p.get_by_label("Connection name")
        expect(connection).to_have_value("Image editor")
        connection.fill("Photo editor")
        connection.press("Tab")
        with p.expect_download() as transfer:
            p.get_by_role("button", name="Export for Windows Studio…", exact=True).click()
        self.assertEqual(transfer.value.suggested_filename, "Window switcher.l99.json")
        exported = json.loads(transfer.value.path().read_text(encoding="utf-8"))
        widgets[1]["action"] = {"type": "focus", "target": "Photo editor"}
        self.assertEqual(exported, validate_project(project))

        p.locator("#play-mode").click()
        p.locator("#lcd").get_by_text("Switch", exact=True).click()
        expect(p.locator("#preview-status")).to_contain_text("Bring Photo editor to the front if it is running")
        p.locator("#edit-mode").click()
        p.locator("#hardware").click()
        source = Path(os.environ["L99_STUDIO_TEST_FACTORY"]).resolve()
        kit = self.build_download(source, "kit", "Build install kit", "Download install kit")
        native = self.work / "Windows focus reference"
        compile_project(exported, source, native)

        def home_touch_records(image):
            image.seek(0x21dd0 + 12 + 6)
            address, size = struct.unpack("<IH", image.read(6))
            image.seek(address)
            return image.read(size)

        sig0, sig1 = project_signature(exported)
        expected = b"".join(
            struct.pack("<HB23H", 0x800b, 46, x, 0, x + 159, 479, slot, slot+1, 0xffff,
                        0x0600, command, 0x0601, 0x5354, 0x0602, sig0, 0x0603, sig1, *([0xffff] * 8))
            for x, command, slot in [(0, 0x5100, 365), (160, 0x5101, 367)])
        with ZipFile(kit.path()) as package, package.open(IMAGE) as web, (native / IMAGE).open("rb") as desktop:
            self.assertEqual(home_touch_records(web), expected)
            self.assertEqual(home_touch_records(desktop), expected)

    @unittest.skipUnless(os.getenv("L99_STUDIO_TEST_FACTORY", "").lower().endswith(".zip"),
                         "set L99_STUDIO_TEST_FACTORY to the supported AULA ZIP for local compiler checks")
    def test_factory_bin_and_windows_install_kit_through_the_ui(self):
        from studio_compiler import compile_project, read_factory_image
        from studio_desktop import IMAGE, vendor_manifest
        source = Path(os.environ["L99_STUDIO_TEST_FACTORY"]).resolve()
        stock = self.work / "Factory original.bin"
        stock.write_bytes(read_factory_image(source))
        project = templates()["starter"]
        native = self.work / "Native reference"
        reference = compile_project(project, stock, native)
        self.page.locator("#hardware").click()
        screen = self.build_download(stock, "image", "Build screen image", "Download screen image")
        self.assertEqual(screen.suggested_filename, IMAGE)
        web = screen.path().read_bytes()
        self.assertEqual(len(web), reference["size"])
        assembled_hash = hashlib.sha256(web).digest()
        compare_resources((native / IMAGE).read_bytes(), web, project, [
            (0, 319, 479, "#211e30"), (0, 20, 109, "#7757c4"), (0, 24, 349, "#383347"),
            (1, 319, 479, "#211e30"), (1, 18, 90, "#39334b"), (1, 24, 444, "#574978")])
        del web
        kit = self.build_download(source, "kit", "Build install kit", "Download install kit")
        with ZipFile(kit.path()) as package:
            manifest = vendor_manifest()
            self.assertEqual(sorted(package.namelist()), sorted([IMAGE, *manifest]))
            for name, details in manifest.items():
                self.assertEqual(hashlib.sha256(package.read(name)).hexdigest(), details["sha256"])
            self.assertEqual(hashlib.sha256(package.read(IMAGE)).digest(), assembled_hash)


if __name__ == "__main__":
    unittest.main()
