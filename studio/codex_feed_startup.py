"""Current-user sign-in and lifetime management for the portable Windows Codex feed."""
import argparse
import contextlib
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

if os.name == "nt":
    import winreg

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "L99 Studio Codex Feed"
HERE = Path(__file__).resolve().parent
_PREFIX = r"Local\L99Studio.CodexFeed."
_TIMEOUT = 258


def _name(path):
    identity = os.path.normcase(str(Path(path).resolve()))
    return _PREFIX + hashlib.sha256(identity.encode("utf-8")).hexdigest()


class Windows:
    def __init__(self):
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        handle, word, flag, text = wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR

        def api(name, result, *args):
            fn = getattr(kernel, name)
            fn.argtypes, fn.restype = args, result
            return fn

        self.mutex = api("CreateMutexW", handle, handle, flag, text)
        self.release = api("ReleaseMutex", flag, handle)
        self.event = api("CreateEventW", handle, handle, flag, flag, text)
        self.open_event = api("OpenEventW", handle, word, flag, text)
        self.signal = api("SetEvent", flag, handle)
        self.wait = api("WaitForSingleObject", word, handle, word)
        self.close = api("CloseHandle", flag, handle)

    @contextlib.contextmanager
    def lock(self, name, seconds):
        handle = self.mutex(None, False, name)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            result = self.wait(handle, round(seconds * 1000))
            if result == _TIMEOUT:
                yield False
            elif result in (0, 0x80):  # Also accept a lock abandoned when a writer crashed.
                try:
                    yield True
                finally:
                    self.release(handle)
            else:
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            self.close(handle)

    def running(self, name, *, stop=False):
        handle = self.open_event(0x0002 if stop else 0x100000, False, name)
        if not handle:
            if ctypes.get_last_error() == 2:  # Named event does not exist.
                return False
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if stop and not self.signal(handle):
                raise ctypes.WinError(ctypes.get_last_error())
            return True
        finally:
            self.close(handle)


class StopEvent:
    def __init__(self, windows, name):
        self.windows = windows
        self.handle = windows.event(None, True, False, name)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())

    def wait(self, seconds):
        result = self.windows.wait(self.handle, round(seconds * 1000))
        if result == 0:
            return True
        if result == _TIMEOUT:
            return False
        raise ctypes.WinError(ctypes.get_last_error())

    def is_set(self):
        return self.wait(0)

    def close(self):
        self.windows.close(self.handle)


def worker(path, run, *, once=False, background=False):
    """Coordinate foreground and hidden writers for this exact output file."""
    windows = Windows()
    name = _name(path)
    with windows.lock(name + ".writer", 0) as acquired:
        if not acquired:
            print("A Codex feed is already running for this file.")
            if once:
                try:
                    with Path(path).open("rb") as stream:
                        raw = stream.read(524289)
                    if len(raw) > 524288:
                        return 2
                    data = json.loads(raw)
                    return 0 if data.get("online") is True and time.time() - data["updatedAt"] <= 45 else 1
                except (OSError, TypeError, ValueError, KeyError, AttributeError, OverflowError, RecursionError):
                    return 2
            return 0
        role = ".background" if background else ".foreground"
        with contextlib.closing(StopEvent(windows, name + role)) as stop:
            return run(path, once=once, stop=stop)


def _stop(windows, name, role):
    if not windows.running(name + role, stop=True):
        return
    with windows.lock(name + ".writer", 20) as done:
        if not done:
            raise OSError("The feed is finishing a Codex request. Try again in a moment.")


def _command(folder, *, verify=True):
    folder = Path(folder).resolve()
    executable = folder / "runtime" / "pythonw.exe"
    if verify and (not executable.is_file() or not (folder / "codex_feed.py").is_file()
                   or not (folder / "codex_feed_startup.py").is_file()):
        raise ValueError("Extract the complete Windows feed ZIP before setting up sign-in.")
    # The bundled python313._pth includes the helper directory. -m works at sign-in from any cwd.
    argv = [str(executable), "-B", "-m", "codex_feed_startup", "sign-in"]
    command = subprocess.list2cmdline(argv)
    if verify and len(command.encode("utf-16-le")) // 2 > 260:
        raise ValueError("Extract the feed to a shorter folder path for Windows sign-in.")
    return argv, command


def _registered(key):
    try:
        value, kind = winreg.QueryValueEx(key, VALUE_NAME)
        return value if kind == winreg.REG_SZ else object()
    except FileNotFoundError:
        return None


def _start(windows, name, folder, argv):
    if windows.running(name + ".background"):
        return
    _stop(windows, name, ".foreground")
    child = subprocess.Popen([*argv[:-1], "background"], cwd=folder, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=subprocess.CREATE_NO_WINDOW)
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if windows.running(name + ".background"):
            return
        if child.poll() is not None:
            break
        time.sleep(0.08)
    if child.poll() is None:
        # Retain the exact handle returned by Popen; a late launcher must not survive failed setup.
        if windows.running(name + ".background"):
            return
        child.terminate()
        child.wait(timeout=5)
    raise OSError("The background feed did not start. Try Start Codex Feed.cmd to see any errors.")


def _configure(folder, registry_path, action):
    folder = Path(folder).resolve()
    argv, command = _command(folder, verify=action != "disable")
    windows = Windows()
    name = _name(folder / "Codex status.json")
    # Serialize management across copies racing to claim the same sign-in entry.
    control = _PREFIX + "settings." + hashlib.sha256(registry_path.encode("utf-8")).hexdigest()
    with windows.lock(control, 30) as acquired:
        if not acquired:
            raise OSError("Another Codex feed setup is still finishing. Try again in a moment.")
        if action == "sign-in":
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, registry_path, 0, winreg.KEY_QUERY_VALUE) as key:
                    registered = _registered(key)
            except FileNotFoundError:
                return
            if registered == command:
                _start(windows, name, folder, argv)
            return
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, registry_path, 0,
                                winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE) as key:
            old = _registered(key)
            if action == "enable":
                if old is not None and old != command:
                    raise ValueError("Another entry already uses this sign-in name. Disable the previous feed from its original folder first.")
                if old is None:
                    winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, command)
                try:
                    _start(windows, name, folder, argv)
                except BaseException:
                    if old is None and _registered(key) == command:
                        winreg.DeleteValue(key, VALUE_NAME)
                    raise
            else:
                if old == command:
                    winreg.DeleteValue(key, VALUE_NAME)
                _stop(windows, name, ".background")


def enable(folder, registry_path=RUN_KEY):
    _configure(folder, registry_path, "enable")


def disable(folder, registry_path=RUN_KEY):
    _configure(folder, registry_path, "disable")


def sign_in(folder, registry_path=RUN_KEY):
    _configure(folder, registry_path, "sign-in")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("enable", "disable", "sign-in", "background"))
    args = parser.parse_args()
    if os.name != "nt":
        parser.error("Sign-in setup uses Windows. For a manual feed, run codex_feed.py.")
    try:
        if args.action == "enable":
            enable(HERE)
            print("The background feed is running. Windows will start it when you sign in.")
        elif args.action == "disable":
            disable(HERE)
            print("Sign-in and the background feed are off for this folder.")
        elif args.action == "sign-in":
            sign_in(HERE)
        else:
            from codex_feed import run
            return worker(HERE / "Codex status.json", run, background=True)
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
