"""Build the portable L99 Studio ZIP on Windows x64 using pinned official dependencies."""
import argparse
import hashlib
from http.cookiejar import CookieJar
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPCookieProcessor, Request, urlopen
import zipfile


SOURCE = Path(__file__).resolve().parents[1]
REPO = SOURCE.parent
CACHE = Path(tempfile.gettempdir()) / "L99StudioBuild"
PYTHON = "https://www.python.org/ftp/python/3.13.14/python-3.13.14-embed-amd64.zip"
PILLOW = ("https://files.pythonhosted.org/packages/a6/9b/"
          "7a58e61d62be561da3a356fe2384d4059a6345fc130e23ef1c36a5b81d24/"
          "pillow-12.3.0-cp313-cp313-win_amd64.whl")
SERIAL = ("https://files.pythonhosted.org/packages/07/bc/"
          "587a445451b253b285629263eb51c2d8e9bcea4fc97826266d186f96f558/"
          "pyserial-3.5-py2.py3-none-any.whl")
PACKAGES = {
    PYTHON: "90b4e5b9898b72d744650524bff92377c367f44bd5fbd09e3148656c080ad907",
    PILLOW: "1cca606cd25738df4ed873d5ad46bbdb3d83b5cbca291f6b4ff13a4df6b0bbe8",
    SERIAL: "c4451db6ba391ca6ca299fb3ec7bae67a5c55dde170964c7a14ceefec02f2cf0",
}
MODULES = (
    "l99_studio.py", "studio_model.py", "studio_desktop.py", "studio_templates.py",
    "studio_compiler.py", "studio_runtime.py", "studio_windows.py", "studio_codex.py", "studio_vendor_files.json",
    "build_layout.py", "build_widgets.py", "thread_layout.py", "widget_protocol.py",
    "touch_cards.py", "widget_host.py", "youtube_player.py",
)
ISOLATED_PATHS = b"python313.zip\n.\nLib/site-packages\n../app\n"


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def dependency(url):
    CACHE.mkdir(parents=True, exist_ok=True)
    target = CACHE / url.rsplit("/", 1)[-1]
    expected = PACKAGES[url]
    if target.is_file() and sha256(target) == expected:
        return target
    with tempfile.NamedTemporaryFile(dir=CACHE, delete=False) as temp:
        partial = Path(temp.name)
    try:
        with urlopen(url, timeout=60) as source, partial.open("wb") as out:
            shutil.copyfileobj(source, out)
        if sha256(partial) != expected:
            raise ValueError(f"SHA-256 mismatch for {target.name}.")
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    return target


def runtime(folder):
    folder.mkdir(parents=True, exist_ok=True)
    for url in PACKAGES:
        dest = folder if url == PYTHON else folder / "Lib" / "site-packages"
        with zipfile.ZipFile(dependency(url)) as package:
            package.extractall(dest)
    # Keep the embedded interpreter independent of the recipient's Python setup.
    (folder / "python313._pth").write_bytes(ISOLATED_PATHS)
    exe = folder / "python.exe"
    subprocess.run([str(exe), "-B", "-c",
                    "import serial, PIL; from PIL import _imaging; assert serial.VERSION=='3.5' and PIL.__version__=='12.3.0'"],
                   check=True)
    return exe


def launcher(folder):
    framework = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319"
    source = SOURCE / "packaging/StudioLauncher.cs"
    dest = folder / "L99 Studio.exe"
    sdk = Path(os.environ["ProgramFiles"]) / "dotnet/sdk"
    compilers = sorted(sdk.glob("*/Roslyn/bincore/csc.dll"),
                       key=lambda p: tuple(int(n) for n in p.parents[2].name.split("-")[0].split(".")))
    switches = ["/nologo", "/target:winexe", "/optimize+", "/platform:x64",
                f"/win32icon:{SOURCE / 'packaging/Studio.ico'}", f"/out:{dest}"]
    if compilers and shutil.which("dotnet"):
        refs = [f"/reference:{framework / name}" for name in
                ("mscorlib.dll", "System.dll", "System.Windows.Forms.dll")]
        subprocess.run(["dotnet", str(compilers[-1]), "/deterministic+", "/nostdlib+", *refs, *switches, str(source)], check=True)
    else:
        subprocess.run([str(framework / "csc.exe"), "/reference:System.Windows.Forms.dll",
                        *switches, str(source)], check=True)


def smoke_test(extracted, home):
    """Check the shipped browser entry point and a clean exit with an isolated project."""
    process = subprocess.Popen([
        str(extracted / "runtime/pythonw.exe"), "-B", str(extracted / "app/l99_studio.py"),
        "--data-dir", str(home), "--no-browser",
    ], cwd=extracted)
    try:
        session = home / "session.json"
        until = time.monotonic() + 90
        while not session.is_file():
            if process.poll() is not None or time.monotonic() >= until:
                raise RuntimeError("The packaged editor did not start.")
            time.sleep(0.1)
        launch = json.loads(session.read_text(encoding="utf-8"))["url"]
        origin = "http://" + urlsplit(launch).netloc
        client = build_opener(HTTPCookieProcessor(CookieJar()))
        with client.open(launch, timeout=10) as response:
            if b"L99 Studio" not in response.read():
                raise RuntimeError("The packaged editor page is missing.")
        with client.open(origin + "/api/templates", timeout=10) as response:
            if "starter" not in json.load(response):
                raise RuntimeError("The packaged editor could not load its example layouts.")
        quit_request = Request(origin + "/api/quit", b"{}", headers={
            "Content-Type": "application/json", "Origin": origin, "X-L99-Studio": "1",
        })
        with client.open(quit_request, timeout=10) as response:
            response.read()
        if process.wait(timeout=10) != 0:
            raise RuntimeError("The packaged editor did not shut down cleanly.")
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=10)


def bundle(output):
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="L99StudioRelease-") as work:
        folder = Path(work)
        launcher(folder)
        members = {"L99 Studio.exe": (folder / "L99 Studio.exe").read_bytes()}
        for url in PACKAGES:
            base = "runtime/" if url == PYTHON else "runtime/Lib/site-packages/"
            with zipfile.ZipFile(dependency(url)) as distribution:
                for item in distribution.infolist():
                    if not item.is_dir():
                        members[base + item.filename] = distribution.read(item)
        members["runtime/python313._pth"] = ISOLATED_PATHS
        for name in MODULES:
            members["app/" + name] = (SOURCE / name).read_bytes()
        for file in (SOURCE / "studio_web").rglob("*"):
            if file.is_file() and "__pycache__" not in file.parts and file.suffix != ".pyc":
                members["app/" + file.relative_to(SOURCE).as_posix()] = file.read_bytes()
        members["STUDIO-GUIDE.md"] = (REPO / "docs" / "STUDIO-GUIDE.md").read_bytes()
        from tools.build_codex_feed import build_feed_zip
        members["app/studio_web/downloads/L99-Codex-Feed-Windows.zip"] = build_feed_zip()
        members["Licenses/Python.txt"] = members["runtime/LICENSE.txt"]
        members["Licenses/L99-Studio.txt"] = (REPO / "LICENSE").read_bytes()
        members["Licenses/Pillow.txt"] = members["runtime/Lib/site-packages/pillow-12.3.0.dist-info/licenses/LICENSE"]
        members["Licenses/pySerial.txt"] = (SOURCE / "packaging/pyserial-LICENSE.txt").read_bytes()
        with tempfile.NamedTemporaryFile(dir=output.parent, prefix=".l99-zip-", delete=False) as temp:
            partial = Path(temp.name)
        try:
            # Assemble the 18 MB archive in memory and publish it in one write.
            # This also avoids per-member syncs on cloud-backed output folders.
            compressed = io.BytesIO()
            with zipfile.ZipFile(compressed, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
                for name, data in sorted(members.items()):
                    info = zipfile.ZipInfo("L99 Studio/" + name, date_time=(2026,1,1,0,0,0))
                    archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
            with zipfile.ZipFile(compressed) as archive:
                archive.extractall(folder)
            extracted = folder / "L99 Studio"
            subprocess.run([str(extracted / "runtime/python.exe"), "-B", "-c",
                            "import l99_studio, studio_runtime, widget_host; "
                            "from studio_compiler import render_page; from studio_templates import templates; "
                            "p=templates()['starter']; assert render_page(p,p['pages'][0]['id']).size==(320,480)"],
                           cwd=extracted, check=True)
            smoke_test(extracted, folder / "test-profile")
            partial.write_bytes(compressed.getbuffer())
            partial.replace(output)
        finally:
            partial.unlink(missing_ok=True)
    print(f"{output}\nSHA-256 {sha256(output)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare-runtime", type=Path, metavar="DIR",
                        help="extract the pinned runtime alone to a new directory for testing")
    parser.add_argument("--out", type=Path, default=REPO / "release/L99-Studio-Windows-x64.zip")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("Run the Windows release build on Windows x64.")
    if args.prepare_runtime:
        if args.prepare_runtime.exists():
            parser.error("Choose a new directory to prepare the runtime.")
        print(runtime(args.prepare_runtime.resolve()))
    else:
        bundle(args.out.resolve())
