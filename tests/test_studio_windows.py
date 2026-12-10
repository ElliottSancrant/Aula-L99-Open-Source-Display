"""Exercise desktop activation without switching the user's desktop or opening a program."""
import ctypes
from ctypes import wintypes as wt
import os
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest.mock import Mock, patch
import uuid

from studio_windows import _focus, _Windows, win_function


class WindowSelectionTests(unittest.TestCase):
    def setUp(self):
        self.path = os.path.abspath("editor.exe")
        self.api = Mock()
        self.api.windows.return_value = [11,12,13,14]
        self.api.front.return_value = 11
        self.api.switchable.side_effect = lambda hwnd: hwnd != 12
        self.api.pid.side_effect = {11:71,12:72,13:73,14:73}.__getitem__
        paths = {71:os.path.join("other", "editor.exe"),72:self.path,73:self.path}
        self.api.image.side_effect = lambda pid: os.path.normcase(paths[pid])
        self.api.minimized.return_value = False

    def test_restores_minimized_exact_match_and_uses_frontmost_candidate(self):
        self.api.minimized.side_effect = [True, False]
        self.api.activate.side_effect = lambda hwnd: setattr(self.api.front, "return_value", hwnd)
        _focus(self.path, self.api)
        self.api.show.assert_called_once_with(13,9)
        self.api.activate.assert_called_once_with(13)

    def test_existing_foreground_window_stays_active(self):
        self.api.front.return_value = 14
        _focus(self.path, self.api)
        self.api.activate.assert_not_called()
        self.api.show.assert_not_called()

    def test_identical_basename_and_hidden_window_are_not_eligible(self):
        self.api.windows.return_value = [11,12]
        with self.assertRaisesRegex(OSError, "No open window"):
            _focus(self.path, self.api)
        self.api.show.assert_not_called()
        self.api.activate.assert_not_called()

    def test_foreground_denial_is_reported_even_if_activation_call_returns_true(self):
        self.api.activate.return_value = True
        with patch("studio_windows.time.monotonic", side_effect=[10,11]):
            with self.assertRaisesRegex(OSError, "Select editor.exe on the taskbar"):
                _focus(self.path, self.api)
        self.api.activate.assert_called_once_with(13)


@unittest.skipUnless(os.name == "nt", "Win32 private desktop check")
class PrivateDesktopTests(unittest.TestCase):
    def test_real_minimized_window_on_an_isolated_noninteractive_desktop(self):
        user = ctypes.WinDLL("user32",use_last_error=True)
        kernel = ctypes.WinDLL("kernel32",use_last_error=True)
        create_desktop = win_function(user, "CreateDesktopW", wt.HANDLE, wt.LPCWSTR,
            wt.LPCWSTR, wt.LPVOID, wt.DWORD, wt.DWORD, wt.LPVOID)
        close_desktop = win_function(user, "CloseDesktop", wt.BOOL, wt.HANDLE)
        set_desktop = win_function(user, "SetThreadDesktop", wt.BOOL, wt.HANDLE)
        desktop_for = win_function(user, "GetThreadDesktop", wt.HANDLE, wt.DWORD)
        thread_id = win_function(kernel, "GetCurrentThreadId", wt.DWORD)
        create_window = win_function(user, "CreateWindowExW", wt.HWND, wt.DWORD,
            wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID)
        show = win_function(user, "ShowWindow", wt.BOOL, wt.HWND, ctypes.c_int)
        destroy = win_function(user, "DestroyWindow", wt.BOOL, wt.HWND)
        peek = win_function(user, "PeekMessageW", wt.BOOL, ctypes.POINTER(wt.MSG), wt.HWND,
                            wt.UINT, wt.UINT, wt.UINT)
        dispatch = win_function(user, "DispatchMessageW", ctypes.c_ssize_t, ctypes.POINTER(wt.MSG))
        desktop = create_desktop("StudioWindowTest-"+uuid.uuid4().hex, None, None, 0, 0x00cf, None)
        if not desktop:
            raise ctypes.WinError(ctypes.get_last_error())
        self.addCleanup(close_desktop,desktop)
        ready, done = threading.Event(), threading.Event()
        errors, windows = [], []

        def on_private_desktop(callback):
            old = desktop_for(thread_id())
            try:
                if not set_desktop(desktop):
                    raise ctypes.WinError(ctypes.get_last_error())
                callback()
            except BaseException as exc:
                errors.append(exc)
                done.set()
            finally:
                set_desktop(old)
                ready.set()

        def window_loop():
            hwnd = create_window(0, "STATIC", "Studio focus fixture", 0x00cf0000,
                                 8, 8, 220, 120, None, None, None, None)
            if not hwnd:
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                show(hwnd,7)  # SW_SHOWMINNOACTIVE
                windows.append(hwnd)
                ready.set()
                msg = wt.MSG()
                while not done.wait(0.005):
                    while peek(ctypes.byref(msg), None, 0, 0, 1):
                        dispatch(ctypes.byref(msg))
            finally:
                destroy(hwnd)

        def check_window():
            hwnd, = windows
            api = _Windows()
            self.assertIn(hwnd,api.windows())
            self.assertTrue(api.minimized(hwnd))
            path = str(Path(sys.executable).resolve(strict=True))
            self.assertEqual(api.image(api.pid(hwnd)),os.path.normcase(path))
            self.assertTrue(api.switchable(hwnd))
            # Both real mutation APIs are restricted to the fixture's HWND; the
            # private desktop is never made the user's input desktop.
            restore, activate = api.show, api.activate
            def guarded(fn):
                def call(window,*args):
                    self.assertEqual(window,hwnd)
                    return fn(window,*args)
                return call
            api.show = guarded(restore)
            api.activate = guarded(activate)
            try:
                _focus(path,api)
            except OSError as exc:
                # Activation depends on Windows' foreground permission.
                self.assertIn("taskbar",str(exc))
            until = time.monotonic()+1
            while api.minimized(hwnd) and time.monotonic()<until:
                time.sleep(.01)
            self.assertFalse(api.minimized(hwnd))

        ui = threading.Thread(target=on_private_desktop,args=(window_loop,),daemon=True)
        ui.start()
        try:
            self.assertTrue(ready.wait(4))
            if not errors:
                probe = threading.Thread(target=on_private_desktop,args=(check_window,),daemon=True)
                probe.start()
                probe.join(4)
                self.assertFalse(probe.is_alive())
        finally:
            done.set()
            ui.join(4)
        if errors:
            raise errors[0]


if __name__ == "__main__":
    unittest.main()
