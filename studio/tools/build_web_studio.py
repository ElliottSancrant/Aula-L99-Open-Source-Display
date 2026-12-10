"""Build L99 Studio Web as static files, optionally preview them on localhost."""
import argparse
from functools import partial
from hashlib import sha256
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import subprocess
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from tools.build_codex_feed import build_feed_zip
from studio_templates import templates


SOURCE = Path(__file__).resolve().parents[1]
REPO = SOURCE.parent
DEFAULT_OUTPUT = REPO / "release" / "l99-studio-web"
PREBUILT = SOURCE / "web_studio" / "prebuilt" / "studio-bundle.js"


def runtime_modules():
    source = SOURCE / "web_studio"
    for folder in (source, source / "device", source / "compiler"):
        for path in sorted(folder.glob("*.js")):
            if not path.name.endswith(".test.js") and not path.name.startswith("test_"):
                yield path


def bundle_header():
    """Stable for both LF and CRLF checkouts. Flag stale code before packaging."""
    source = SOURCE / "web_studio"
    inputs = [*runtime_modules(), SOURCE / "studio_web" / "codex.js", source / "bundle.mjs",
              source / "package.json", source / "package-lock.json"]
    fingerprint = sha256()
    for path in inputs:
        fingerprint.update(path.relative_to(SOURCE).as_posix().encode("utf-8") + b"\0")
        fingerprint.update(sha256(path.read_text(encoding="utf-8").encode("utf-8")).digest())
    return "// L99 Studio browser sources " + fingerprint.hexdigest() + "\n"


def refresh_bundle():
    compiled = subprocess.run(["node", str(SOURCE / "web_studio" / "bundle.mjs")],
                              check=True, cwd=SOURCE, stdout=subprocess.PIPE)
    PREBUILT.parent.mkdir(parents=True, exist_ok=True)
    PREBUILT.write_bytes(bundle_header().encode("ascii") + compiled.stdout)


def assets():
    source = SOURCE / "web_studio"
    shared = SOURCE / "studio_web"
    desktop = (shared / "index.html").read_text(encoding="utf-8")
    body = re.search(r"<body>(.*?)</body>", desktop, flags=re.DOTALL)
    marker = "<!-- L99_EDITOR_BODY -->"
    html = (source / "index.html").read_text(encoding="utf-8")
    if body is None or html.count(marker) != 1:
        raise ValueError("The web entry point must include the shared editor body exactly once.")
    yield "index.html", html.replace(marker, body.group(1)).encode("utf-8")
    for path in [*runtime_modules(), *sorted(source.glob("*.css"))]:
        yield path.relative_to(source).as_posix(), path.read_bytes()
    bundle = PREBUILT.read_text(encoding="utf-8") if PREBUILT.is_file() else ""
    if not bundle.startswith(bundle_header()):
        raise ValueError("Rebuild the browser script with npm ci --prefix web_studio "
                         "and python -m tools.build_web_studio --refresh-bundle.")
    yield "studio-bundle.js", bundle.encode("utf-8")
    for name in ("studio.js", "studio.css", "alignment.js"):
        yield "shared/" + name, (shared / name).read_bytes()
    yield "data/icons.json", (shared / "icons.json").read_bytes()
    yield "codex.js", (shared / "codex.js").read_bytes()
    yield "data/studio.ico", (SOURCE / "packaging" / "Studio.ico").read_bytes()
    yield "data/vendor-files.json", (SOURCE / "studio_vendor_files.json").read_bytes()
    designs = templates()
    yield "data/templates.json", json.dumps(designs, ensure_ascii=False).encode("utf-8")
    # Classic scripts can load adjacent files directly from disk. Keep the same
    # sources of truth as the desktop edition and avoid local-file fetch requests.
    data = {"templates": designs, "icons": json.loads((shared / "icons.json").read_bytes()),
            "vendorFiles": json.loads((SOURCE / "studio_vendor_files.json").read_bytes())}
    packaged_data = json.dumps(data, ensure_ascii=True, separators=(",", ":"))
    yield "data/studio-assets.js", ("window.L99StudioAssets = " + packaged_data + ";\n").encode("ascii")
    yield "downloads/L99-Codex-Feed-Windows.zip", build_feed_zip()
    yield "LICENSE.txt", (REPO / "LICENSE").read_bytes()


def build(output, archive=None):
    output.mkdir(parents=True, exist_ok=True)
    files = list(assets())
    # Catch missing feature modules before handing someone a partial site.
    required = {"index.html", "app.js", "model.js", "kit.js", "device/index.js", "compiler/index.js"}
    missing = required.difference(name for name, _ in files)
    if missing:
        raise ValueError("Missing web assets: " + ", ".join(sorted(missing)))
    if archive:
        archive.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(archive, "w", ZIP_DEFLATED) as bundle:
            for name, data in files:
                info = ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                info.create_system = 0
                info.external_attr = 0x20
                bundle.writestr(info, data, compress_type=ZIP_STORED if name.endswith(".zip") else ZIP_DEFLATED)
    for name, data in files:
        path = output / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return len(files)


class PreviewHandler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript",
                      ".json": "application/json", ".css": "text/css"}

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--zip", type=Path, help="also package the static website in a ZIP")
    parser.add_argument("--serve", action="store_true", help="serve the built site on this PC")
    parser.add_argument("--refresh-bundle", action="store_true", help="regenerate the checked-in browser script with esbuild")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.refresh_bundle:
        refresh_bundle()
    count = build(args.output, args.zip)
    print(f"Built {count} files in {args.output.resolve()}", flush=True)
    if args.zip:
        print(f"Website ZIP saved to {args.zip.resolve()}", flush=True)
    if args.serve:
        handler = partial(PreviewHandler, directory=str(args.output.resolve()))
        with ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
            print(f"Open http://127.0.0.1:{server.server_port}/", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()
