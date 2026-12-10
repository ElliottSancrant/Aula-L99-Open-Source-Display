"""Opt-in browser compiler check against private, user-supplied stock fixtures.

Run with the verified BIN and official ZIP as positional arguments. Requires
the desktop compiler dependencies, Playwright and Microsoft Edge on this PC.
"""
import argparse
import base64
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlsplit

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1] / "studio"
sys.path.insert(0, str(ROOT))
from build_layout import STOCK_HASH
from studio_compiler import compile_project
from studio_model import project_signature
from studio_test_rasters import BACKGROUND_TABLE, PAGE_TABLE, PIXELS, compare_resources, decode_background


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urlsplit(self.path).path
        resources = {"/model.js": ROOT / "web_studio/model.js",
                     "/assets.js": ROOT / "web_studio/assets.js",
                     "/device/protocol.js": ROOT / "web_studio/device/protocol.js",
                     "/data/icons.json": ROOT / "studio_web/icons.json"}
        for name in ("index", "factory", "factory-menu", "artwork", "records", "background"):
            resources[f"/compiler/{name}.js"] = ROOT / f"web_studio/compiler/{name}.js"
        if path == "/":
            body, mime = b"<input id='input' type='file'>", "text/html"
        elif path in resources:
            body = resources[path].read_bytes()
            mime = "application/json" if path.endswith("json") else "text/javascript"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def projects():
    blank = {"version": 1, "name": "Blank", "pages": [
        {"id": "home", "name": "Home", "background": "#3A709B", "widgets": []}]}
    png = io.BytesIO()
    Image.new("RGB", (4, 4), "red").save(png, "PNG")
    data = "data:image/png;base64," + base64.b64encode(png.getvalue()).decode()

    def button(i, x, y, kind, target, **extra):
        return {"id": i, "type": "button", "x": x, "y": y, "w": 80, "h": 72, "label": i,
                "action": {"type": kind, "target": target}, **extra}

    multi = {"version": 1, "name": "Migration", "pages": [
        {"id": "home", "name": "Home", "widgets": [
            button("more", 0, 0, "page", "tools", icon="arrow"),
            button("notes", 40, 40, "app", "notes", icon="note"),
            {"id": "counter", "type": "value", "x": 8, "y": 160, "w": 80, "h": 44,
             "label": "Visits", "source": {"type": "counter", "target": "count"}},
            button("picnic", 50, 50, "none", ""),
            {"id": "heading", "type": "label", "x": 0, "y": 210, "w": 190, "h": 62,
             "label": "Keyboard dashboard"}]},
        {"id": "tools", "name": "Tools", "widgets": [
            button("calc", 40, 80, "native", "calculator"), button("album", 100, 110, "native", "gif"),
            {"id": "image", "type": "image", "x": 9, "y": 7, "w": 30, "h": 40, "image": data}]},
        {"id": "last", "name": "Last", "widgets": [button("back", 4, 4, "page", "home")]}]}
    menu = {"version": 1, "name": "Factory menu", "pages": [
        {"id": "home", "name": "Home", "background": "#223344", "widgets": [
            button("factory", 80, 20, "native", "factory-menu"), button("more", 80, 125, "page", "tools")]},
        {"id": "tools", "name": "Tools", "background": "#442233", "widgets": [
            button("factory", 20, 60, "native", "factory-menu")]}]}
    return blank, multi, menu


def check_factory_menu(image, original, project):
    with original.open("rb") as stock:
        stock.seek(PAGE_TABLE + 12)
        d, dn, t, tn = struct.unpack("<IHIH", stock.read(12))
        stock.seek(d)
        factory_draw = bytearray(stock.read(dn))
        assert struct.unpack_from("<H", factory_draw, 25)[0] == 0
        struct.pack_into("<H", factory_draw, 25, 454)
        stock.seek(t)
        factory_touches = stock.read(tn)
    d, dn, t, tn = struct.unpack_from("<IHIH", image, PAGE_TABLE + 29 * 12)
    overlay = struct.pack("<HHB7H", 3, 0xffff, 14, 7, 24, 354, 453, 0xffff, 0, 0)
    assert image[d:d+dn] == factory_draw + overlay
    # The menu retains the original native controls and can return to either originating page.
    signature = project_signature(project)
    returns = b""
    for x, target in [(24, 1), (164, 24)]:
        controls = [x, 354, x+131, 381, 0xffff, 0xffff, target, 0x0600, 0, 0x0601, 0,
                    0x0602, signature[0], 0x0603, signature[1]] + [0xffff] * 8
        returns += struct.pack("<HB23H", 0x800b, 46, *controls)
    assert image[t:t+tn] == factory_touches + returns
    pos, w, h, flags = struct.unpack_from("<IHHI", image, BACKGROUND_TABLE + 29 * 12)
    assert (w, h, flags >> 24) == (320, 480, 3)
    colors = decode_background(memoryview(image), pos, flags & 0xffffff)
    assert len(colors) == PIXELS and not any(colors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bin", type=Path)
    parser.add_argument("zip", type=Path)
    args = parser.parse_args()
    blank, multi, menu = projects()
    with TemporaryDirectory() as tmp, ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server, sync_playwright() as playwright:
        Thread(target=server.serve_forever, daemon=True).start()
        browser = playwright.chromium.launch(channel="msedge")
        page = browser.new_page()
        page.goto(f"http://127.0.0.1:{server.server_port}/")
        page.evaluate("async () => { window.api = await import('/compiler/index.js'); }")
        for project, input_path in ((blank, args.bin), (multi, args.zip), (menu, args.zip)):
            page.locator("#input").set_input_files(input_path.resolve())
            with page.expect_download(timeout=180000) as download:
                browser_result = page.evaluate("""async project => {
                  const progress = [];
                  const res = await api.buildResources(project, input.files[0], {onProgress:p => progress.push(p)});
                  const link = document.createElement('a');
                  link.href = URL.createObjectURL(res.blob);
                  link.download = 'compiled.bin'; link.click();
                  setTimeout(() => URL.revokeObjectURL(link.href), 5000);
                  return {sha256:res.sha256, size:res.size, pages:res.pages,
                          progress:progress[0]===0 && progress.at(-1)===100 &&
                            progress.every((p,i) => !i || p>=progress[i-1])};
                }""", project)
            expected = compile_project(project, args.bin, Path(tmp))
            assert browser_result["progress"]
            assert (browser_result["pages"], browser_result["size"]) == (expected["pages"], expected["size"])
            web = download.value.path().read_bytes()
            assert sha256(web).hexdigest() == browser_result["sha256"]
            if project is blank:
                samples = [(0, 20, 20, "#3a709b")]
            elif project is multi:
                samples = [(0, 319, 479, "#10161f"), (0, 11, 186, "#26333f"), (1, 20, 20, "#ff0000"),
                           (1, 319, 479, "#10161f"), (2, 9, 40, "#26333f")]
            else:
                samples = [(0, 319, 479, "#223344"), (1, 319, 479, "#442233")]
                check_factory_menu(web, args.bin, project)
            compare_resources((Path(tmp) / expected["filename"]).read_bytes(), web, project, samples)
            if project is blank:
                assert browser_result["sha256"] == expected["sha256"]
            print(f"{project['name']} passed: {browser_result}", flush=True)
        restored = page.evaluate("""async () => {
          const r = await api.restoreResources(input.files[0]);
          const digest = await crypto.subtle.digest('SHA-256',await r.blob.arrayBuffer());
          return Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2,'0')).join('');
        }""")
        assert restored == STOCK_HASH
        print("Verified byte-identical stock restore", restored, flush=True)
        manifest = json.loads((ROOT / "studio_vendor_files.json").read_text(encoding="utf-8"))
        checked = page.evaluate("""async manifest => {
          const refs = Object.values(manifest);
          const slices = await api.readFactorySlices(input.files[0], refs);
          for (let i=0; i<slices.length; i++) {
            const hash = await crypto.subtle.digest('SHA-256',slices[i]);
            const hex = Array.from(new Uint8Array(hash), b => b.toString(16).padStart(2,'0')).join('');
            if (hex !== refs[i].sha256) throw new Error('Vendor resource slice differs');
          }
          return refs.length;
        }""", manifest)
        print(f"Verified {checked} installer file fingerprints from ZIP", flush=True)
        browser.close()
        server.shutdown()


if __name__ == "__main__":
    main()
