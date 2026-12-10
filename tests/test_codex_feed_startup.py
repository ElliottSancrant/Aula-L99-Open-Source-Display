"""Exercise the extracted Windows startup controls using a file-backed registry double."""
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from zipfile import ZipFile

from tools.build_codex_feed import build_feed_zip


VALUE = "L99 Studio Codex Feed"
# Install the substitute before any helper module is imported. It also applies
# to the hidden child interpreter because that process uses the same runtime.
ISOLATED_REGISTRY = r'''
from pathlib import Path
import json
import sys
import types

registry_file = Path(__file__).with_name("test-registry.json")
module = types.ModuleType("winreg")
module.is_test_double = True
module.HKEY_CURRENT_USER = object()
module.REG_SZ = 1
module.KEY_QUERY_VALUE, module.KEY_SET_VALUE = 1, 2
module.KEY_READ, module.KEY_WRITE = 0x20019, 0x20006
class Key:
    def __enter__(self): return self
    def __exit__(self, *args): pass
def key(root, path, *args, **kwargs):
    assert root is module.HKEY_CURRENT_USER
    assert path == r"Software\Microsoft\Windows\CurrentVersion\Run"
    return Key()
def read(handle, name):
    data = json.loads(registry_file.read_text(encoding="utf-8"))
    if name not in data: raise FileNotFoundError(2, "Value absent")
    return data[name], module.REG_SZ
def store(handle, name, reserved, kind, value):
    assert name == "L99 Studio Codex Feed" and kind == module.REG_SZ
    data = json.loads(registry_file.read_text(encoding="utf-8"))
    data[name] = value
    registry_file.write_text(json.dumps(data), encoding="utf-8")
def remove(handle, name):
    assert name == "L99 Studio Codex Feed"
    data = json.loads(registry_file.read_text(encoding="utf-8"))
    if name not in data: raise FileNotFoundError(2, "Value absent")
    del data[name]
    registry_file.write_text(json.dumps(data), encoding="utf-8")
module.OpenKey = module.CreateKey = module.CreateKeyEx = key
module.QueryValueEx, module.SetValueEx, module.DeleteValue = read, store, remove
module.CloseKey = lambda handle: None
sys.modules["winreg"] = module
'''

SYNTHETIC_THREADS = '''
from pathlib import Path
import os
import time
from types import SimpleNamespace
started = time.monotonic()
class CodexProxy:
    def __init__(self):
        with Path(__file__).with_name("test-workers.txt").open("a") as stream:
            print(os.getpid(), file=stream)
    def close(self): pass
def snapshot(proxy):
    # Also bound the lifetime of a worker if the test is interrupted.
    if Path(__file__).with_name("test-stop-worker").exists() or time.monotonic() - started > 18:
        raise KeyboardInterrupt
    return [SimpleNamespace(id="00000000-0000-0000-0000-000000000001", name="Synthetic fixture", state="Working")]
'''


@unittest.skipUnless(os.name == "nt", "the packaged startup controls run on Windows")
class StartupPackageTest(unittest.TestCase):
    sample_rows = [{"id": "00000000-0000-0000-0000-000000000001",
                    "name": "Synthetic fixture", "status": "Working"}]
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="L99 startup test "))).resolve()
        with ZipFile(io.BytesIO(build_feed_zip())) as package:
            package.extractall(self.folder)
        self.registry = self.folder / "test-registry.json"
        self.other = {"Unrelated app":"leave this entry intact"}
        self.registry.write_text(json.dumps(self.other), encoding="utf-8")
        (self.folder / "sitecustomize.py").write_text(ISOLATED_REGISTRY, encoding="utf-8")
        (self.folder / "codex_threads.py").write_text(SYNTHETIC_THREADS, encoding="utf-8")
        with (self.folder / "runtime/python313._pth").open("a", encoding="ascii") as stream:
            stream.write("\nimport site\n")
        self.python = self.folder / "runtime/python.exe"
        # Refuse to exercise an installer unless isolation has actually taken effect.
        self.invoke([str(self.python), "-B", "-c", "import winreg; assert winreg.is_test_double"])
        self.feed = self.folder / "Codex status.json"

    def invoke(self, command):
        result = subprocess.run(command, cwd=self.folder, input=b"\r\n", capture_output=True,
                                timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
        self.assertEqual(result.returncode, 0, (result.stdout + result.stderr).decode(errors="replace"))

    def script(self, action):
        self.invoke([os.environ["COMSPEC"], "/d", "/c", "call", f"{action} Codex Feed at sign-in.cmd"])

    def wait_feed(self, online):
        until = time.monotonic() + 12
        while time.monotonic() < until:
            if self.feed.exists():
                data = json.loads(self.feed.read_text(encoding="utf-8"))
                if data["online"] is online:
                    return data
            time.sleep(.05)
        self.fail(f"The isolated helper did not publish online={online}.")

    def wait_for_worker_exit(self, pid):
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        handle = kernel.OpenProcess(0x100000, False, pid)  # SYNCHRONIZE only
        if not handle:
            self.assertEqual(ctypes.get_last_error(), 87)  # process already exited
            return
        try:
            self.assertEqual(kernel.WaitForSingleObject(handle, 9000), 0)
        finally:
            kernel.CloseHandle(handle)

    def test_manual_one_time_feed_does_not_enable_startup(self):
        self.invoke([os.environ["COMSPEC"], "/d", "/c", "call", "Start Codex Feed.cmd", "--once"])
        self.assertEqual(self.wait_feed(True)["threads"], self.sample_rows)
        self.assertEqual(json.loads(self.registry.read_text()), self.other)

    def test_packaged_enable_repeat_and_disable(self):
        self.assertEqual(json.loads(self.registry.read_text()), self.other)
        self.script("Enable")
        signin = None
        second = None
        try:
            initial = json.loads(self.registry.read_text())
            self.assertEqual(set(initial), {VALUE, *self.other})
            self.assertIn(str(self.folder / "runtime/pythonw.exe").lower(), initial[VALUE].lower())
            self.assertEqual(self.wait_feed(True)["threads"], self.sample_rows)
            self.script("Enable")
            self.invoke([os.environ["COMSPEC"], "/d", "/c", "call", "Start Codex Feed.cmd", "--once"])
            self.assertEqual(json.loads(self.registry.read_text()), initial)
            worker_log = self.folder / "test-workers.txt"
            first, = worker_log.read_text().splitlines()
            # End the first login session while preserving its registration. The
            # next native CreateProcess call gets precisely the stored command.
            stop = self.folder / "test-stop-worker"
            stop.touch()
            self.wait_for_worker_exit(int(first))
            self.wait_feed(False)
            stop.unlink()
            elsewhere = self.folder / "different current directory"
            elsewhere.mkdir()
            signin = subprocess.Popen(initial[VALUE], cwd=elsewhere, stdin=subprocess.DEVNULL,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                      creationflags=subprocess.CREATE_NO_WINDOW)
            self.assertEqual(self.wait_feed(True)["threads"], self.sample_rows)
            former, second = worker_log.read_text().splitlines()
            self.assertEqual(former, first)
            self.assertNotEqual(int(second), int(first))
            self.assertEqual(list(elsewhere.iterdir()), [])
        finally:
            self.script("Disable")
            if signin is not None:
                self.assertEqual(signin.wait(timeout=10), 0)
            if second is not None:
                self.wait_for_worker_exit(int(second))
        self.wait_feed(False)
        self.script("Disable")
        self.assertEqual(json.loads(self.registry.read_text()), self.other)
        # Windows may already have read the old command when a user disables it.
        # A delayed launch must recheck the current configuration before starting a writer.
        known_workers = worker_log.read_text()
        self.invoke(initial[VALUE])
        self.assertEqual(worker_log.read_text(), known_workers)
        self.assertFalse(json.loads(self.feed.read_text(encoding="utf-8"))["online"])


if __name__ == "__main__":
    unittest.main()
