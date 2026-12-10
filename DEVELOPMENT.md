# Building L99 Studio

The editor and test suite can run with the keyboard disconnected. Use Python 3.13 or later. From the repository root, create a virtual environment and install the test dependencies. The following commands use the Windows environment directly.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python -m pip install Pillow pyserial wsproto playwright
.\.venv\Scripts\python l99_studio.py
```

The desktop entry point serves the editor on localhost. Each machine stores executable bindings separately from the portable project JSON. Keyboard setup is the point at which Studio needs the model-specific factory resources.

## Release builds

Run the following commands from the repository root with your Python environment active. The Windows ZIP build needs Windows x64 and a C# compiler from the .NET SDK or the .NET Framework. It fetches hash-pinned distributions of embedded CPython, Pillow and pySerial on the first build. It starts the extracted editor with a temporary profile to verify the result.

```sh
python build_studio_release.py --out release/L99-Studio-Windows-x64.zip
python build_web_studio.py --zip release/L99-Studio-Web.zip
```

The web build can run separately on Linux, macOS or Windows. It uses the checked-in browser bundle and packages the Windows Codex feed helper with a verified CPython runtime. To change the JavaScript, install the build dependencies and regenerate the bundle.

```sh
npm ci --prefix web_studio
python build_web_studio.py --refresh-bundle --serve
```

## Tests

```sh
python -m unittest discover
node --test test_studio_alignment.mjs web_studio/device/device.test.mjs web_studio/compiler/compiler.test.js
```

The browser and stock-resource tests opt in through environment variables. Set `L99_STUDIO_TEST_BROWSER` to your Chromium or Edge executable, `L99_STUDIO_TEST_FACTORY` to your original supported AULA ZIP, and `L99_STUDIO_TEST_ARCHIVE` to that same ZIP to include the Windows installer staging tests. For example, the following PowerShell invocation tests a browser build against a locally supplied archive.

```powershell
$env:L99_STUDIO_TEST_BROWSER = "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe"
$env:L99_STUDIO_TEST_FACTORY = (Resolve-Path .\factory.zip).Path
$env:L99_STUDIO_TEST_ARCHIVE = $env:L99_STUDIO_TEST_FACTORY
python -m unittest discover
```

These tests render pages, examine compiled backgrounds and touch records, and exercise the extracted browser bundle. Physical button behavior, RGB output and sustained USB operation still need a real keyboard. [Hardware results and protocol notes](DISPLAY-PROTOCOL.md)

## Source map

| Component | Entry point |
| --- | --- |
| Windows editor and local API | [l99_studio.py](l99_studio.py) |
| Portable project schema and presets | [studio_model.py](studio_model.py), [studio_templates.py](studio_templates.py) |
| Native resource compiler | [studio_compiler.py](studio_compiler.py) |
| Desktop touch actions, serial polling and Windows focus | [studio_runtime.py](studio_runtime.py), [studio_windows.py](studio_windows.py) |
| Shared editor interface | [studio_web](studio_web) |
| Browser compiler and Web Serial | [web_studio/compiler](web_studio/compiler), [web_studio/device](web_studio/device) |
| Optional Codex feed | [codex_feed.py](codex_feed.py), [codex_threads.py](codex_threads.py) |
| Read/write framing and hardware experiments | [touch_cards.py](touch_cards.py), [usb_touch_check.py](usb_touch_check.py), [widget_host.py](widget_host.py) |
