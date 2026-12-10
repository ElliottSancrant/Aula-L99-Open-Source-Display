"""Assemble the Windows x64 feed with the pinned CPython runtime."""
import argparse
from hashlib import sha256
import io
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


SOURCE = Path(__file__).resolve().parents[1]
REPO = SOURCE.parent
STUDIO = REPO / "release" / "L99-Studio-Windows-x64.zip"
WHEELS = {
    "h11-0.16.0-py3-none-any.whl": "63cf8bbe7522de3bf65932fda1d9c2772064ffb3dae62d55932da54b31cb6c86",
    "wsproto-1.3.2-py3-none-any.whl": "61eea322cdf56e8cc904bd3ad7573359a242ba65688716b0710a5eb12beab584",
}
# Fingerprints of all top-level files except python313._pth, in filename order.
# Reference source: the official python-3.13.14-embed-amd64.zip (SHA-256
# 90b4e5b9898b72d744650524bff92377c367f44bd5fbd09e3148656c080ad907).
RUNTIME_HASH = "31fd1740281de4b2648655039237999684e3a4f5c33ae2fde082c336fc93fe05"


def runtime_files():
    if STUDIO.is_file():
        source, folder = STUDIO, "L99 Studio/runtime/"
    else:
        from tools.build_studio_release import PYTHON, dependency
        source, folder = dependency(PYTHON), ""
    with ZipFile(source) as archive:
        files = {name[len(folder):]: archive.read(name) for name in archive.namelist()
                 if name.startswith(folder) and "/" not in name[len(folder):]
                 and name != folder + "python313._pth" and not name.endswith("/")}
    digest = sha256()
    for name, data in sorted(files.items()):
        digest.update(name.encode("ascii") + b"\0" + sha256(data).digest())
    if digest.hexdigest() != RUNTIME_HASH:
        raise ValueError("The bundled Studio interpreter differs from the verified Python 3.13.14 runtime.")
    files["python313._pth"] = b"python313.zip\n.\n..\n"
    return {"runtime/" + name: data for name, data in files.items()}


def build_feed_zip():
    members = runtime_files()
    members["licenses/L99-Studio.txt"] = (REPO / "LICENSE").read_bytes()
    members["licenses/Python.txt"] = members["runtime/LICENSE.txt"]
    for name, expected in WHEELS.items():
        path = SOURCE / "packaging" / "third_party" / name
        wheel = path.read_bytes()
        if sha256(wheel).hexdigest() != expected:
            raise ValueError(f"The pinned Python wheel differs: {name}")
        members["packaging/third_party/" + name] = wheel
        with ZipFile(io.BytesIO(wheel)) as archive:
            license_path, = [n for n in archive.namelist() if ".dist-info/licenses/LICENSE" in n]
            members[f"licenses/{name.split('-')[0]}.txt"] = archive.read(license_path)
    for name, source in (("codex_threads.py", "codex_threads.py"), ("codex_feed.py", "codex_feed.py"),
                         ("codex_feed_startup.py", "codex_feed_startup.py"),
                         ("README.txt", "packaging/CODEX-FEED.txt")):
        # Git checkouts on Windows and Linux can use different line endings.
        members[name] = (SOURCE / source).read_text(encoding="utf-8").encode("utf-8")
    members["Start Codex Feed.cmd"] = (
        '@echo off\r\nsetlocal\r\ntitle L99 Studio - Codex Feed\r\n'
        '"%~dp0runtime\\python.exe" -B "%~dp0codex_feed.py" %*\r\n'
        'set "feed_exit=%errorlevel%"\r\n'
        'if "%~1"=="" if not "%feed_exit%"=="0" pause\r\n'
        'exit /b %feed_exit%\r\n'
    ).encode("ascii")
    for action in ("enable", "disable"):
        name = action.title() + " Codex Feed at sign-in.cmd"
        members[name] = (
            '@echo off\r\nsetlocal\r\ntitle L99 Studio - Codex Feed sign-in\r\n'
            f'"%~dp0runtime\\python.exe" -B "%~dp0codex_feed_startup.py" {action}\r\n'
            'set "feed_exit=%errorlevel%"\r\npause\r\nexit /b %feed_exit%\r\n'
        ).encode("ascii")
    output = io.BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        for name, data in sorted(members.items()):
            info = ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.create_system = 0
            info.external_attr = 0x20
            archive.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=6)
    return output.getvalue()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="destination ZIP file")
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(build_feed_zip())
