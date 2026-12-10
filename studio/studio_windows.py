"""Find an existing desktop window belonging to a locally selected Windows app."""
import ctypes
from ctypes import wintypes as wt
import json
import os
from pathlib import Path
import subprocess
import time


def win_function(library, name, result, *args):
    fn = getattr(library, name)
    fn.restype, fn.argtypes = result, args
    return fn


def process_image_reader(kernel):
    """Build a PID to canonical executable path lookup, including short-path aliases."""
    open_process = win_function(kernel, "OpenProcess", wt.HANDLE, wt.DWORD, wt.BOOL, wt.DWORD)
    image_name = win_function(kernel, "QueryFullProcessImageNameW", wt.BOOL, wt.HANDLE, wt.DWORD,
                              wt.LPWSTR, ctypes.POINTER(wt.DWORD))
    close = win_function(kernel, "CloseHandle", wt.BOOL, wt.HANDLE)

    def read(pid):
        handle = open_process(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return None
        try:
            buffer = ctypes.create_unicode_buffer(32768)
            count = wt.DWORD(len(buffer))
            if image_name(handle, 0, buffer, ctypes.byref(count)):
                try:
                    return os.path.normcase(str(Path(buffer.value).resolve(strict=True)))
                except (OSError, RuntimeError):
                    return None
        finally:
            close(handle)
        return None
    return read


class _Windows:
    def __init__(self):
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        user = ctypes.WinDLL("user32", use_last_error=True)
        dwm = ctypes.WinDLL("dwmapi", use_last_error=True)
        self.image = process_image_reader(kernel)
        self.callback = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
        self._enum = win_function(user, "EnumWindows", wt.BOOL, self.callback, wt.LPARAM)
        self._window_thread = win_function(user, "GetWindowThreadProcessId", wt.DWORD, wt.HWND,
                                           ctypes.POINTER(wt.DWORD))
        self._visible = win_function(user, "IsWindowVisible", wt.BOOL, wt.HWND)
        self._enabled = win_function(user, "IsWindowEnabled", wt.BOOL, wt.HWND)
        self._style = win_function(user, "GetWindowLongW", wt.LONG, wt.HWND, ctypes.c_int)
        self._attribute = win_function(dwm, "DwmGetWindowAttribute", wt.LONG, wt.HWND,
                                       wt.DWORD, wt.LPVOID, wt.DWORD)
        self.minimized = win_function(user, "IsIconic", wt.BOOL, wt.HWND)
        self.show = win_function(user, "ShowWindowAsync", wt.BOOL, wt.HWND, ctypes.c_int)
        self.front = win_function(user, "GetForegroundWindow", wt.HWND)
        self.activate = win_function(user, "SetForegroundWindow", wt.BOOL, wt.HWND)

    def windows(self):
        windows = []

        @self.callback
        def collect(hwnd, _):
            windows.append(hwnd)
            return True

        if not self._enum(collect, 0):
            raise ctypes.WinError(ctypes.get_last_error())
        return windows

    def switchable(self, hwnd):
        # Task-bar auxiliaries, menus, tooltips, and windows cloaked by the shell
        # aren't candidates. A visible, enabled modal dialog can be one.
        if not self._visible(hwnd) or not self._enabled(hwnd):
            return False
        if self._style(hwnd, -20) & 0x08000080:  # WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
            return False
        cloaked = wt.DWORD()
        result = self._attribute(hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
        return result != 0 or not cloaked.value

    def pid(self, hwnd):
        pid = wt.DWORD()
        self._window_thread(hwnd, ctypes.byref(pid))
        return pid.value


def _focus(path, api):
    target = os.path.normcase(path)
    label = Path(path).name
    images = {}
    # EnumWindows walks the desktop's top-level windows in z-order. Prefer the
    # current foreground if it already belongs to this app, including its modal dialog.
    foreground = api.front()
    windows = api.windows()
    if foreground in windows:
        windows.remove(foreground)
        windows.insert(0, foreground)
    for hwnd in windows:
        if not api.switchable(hwnd):
            continue
        pid = api.pid(hwnd)
        if pid not in images:
            images[pid] = api.image(pid)
        if images[pid] == target and api.pid(hwnd) == pid:
            break
    else:
        raise OSError(f"No open window for {label}. Open the app, then tap again.")

    _activate_window(hwnd, pid, label, api)


def _activate_window(hwnd, pid, label, api, *, exact=False):
    if api.minimized(hwnd):
        if not api.show(hwnd, 9):  # SW_RESTORE; post to the window's own UI thread
            raise OSError(f"Windows could not restore {label}.")
    if api.front() != hwnd:
        api.activate(hwnd)

    # Foreign GUI threads process activation and restoration asynchronously.
    # Verify the actual foreground before reporting success, even if USER32
    # accepted the request. Bound this wait so the companion keeps polling.
    deadline = time.monotonic() + 0.45
    while True:
        front = api.front()
        if front and (front == hwnd if exact else api.pid(front) == pid) and not api.minimized(front):
            return
        if time.monotonic() >= deadline:
            raise OSError(f"Windows kept the current window in front. Select {label} on the taskbar.")
        time.sleep(0.025)


def focus_application(path):
    """Focus a window of this exact, validated executable; never start a process."""
    if os.name != "nt":
        raise OSError("Focusing an application needs the Windows companion.")
    _focus(path, _Windows())


# Use Windows Terminal's tab selection provider. Feed values travel as data in
# the child environment. This code never types into a terminal or launches Codex.
_SELECT_CODEX_TAB = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
$root = [System.Windows.Automation.AutomationElement]::RootElement
$scope = [System.Windows.Automation.TreeScope]
$condition = [System.Windows.Automation.Condition]::TrueCondition
$kind = [System.Windows.Automation.ControlType]::TabItem
$tabs = New-Object System.Windows.Automation.PropertyCondition ([System.Windows.Automation.AutomationElement]::ControlTypeProperty,$kind)
$terminals = @(Get-Process -Name WindowsTerminal -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Id)
$exact = @()
$named = @()
foreach ($window in $root.FindAll($scope::Children,$condition)) {
  if ($terminals -notcontains $window.Current.ProcessId) {continue}
  $hwnd = $window.Current.NativeWindowHandle
  if (!$hwnd) {continue}
  foreach ($tab in $window.FindAll($scope::Descendants,$tabs)) {
    $selection = $null
    if (!$tab.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern,[ref]$selection)) {continue}
    # Codex may add a Braille spinner and a pipe-delimited suffix, such as a branch.
    $title = $tab.Current.Name.Trim() -replace '^[\u2800-\u28ff]+\s+', '' -replace '^codex \| ', ''
    $candidate = @($hwnd, $selection)
    if ($title -ceq $env:L99_THREAD_ID -or $title.StartsWith($env:L99_THREAD_ID+' | ',[StringComparison]::Ordinal)) {
      $exact += ,$candidate
    } elseif ($env:L99_THREAD_TITLE -and ($title -ceq $env:L99_THREAD_TITLE -or
      ($env:L99_THREAD_SUFFIX -eq '1' -and $title.StartsWith($env:L99_THREAD_TITLE+' | ',[StringComparison]::Ordinal)))) {
      $named += ,$candidate
    }
  }
}
$found = $named
if ($exact.Count) {$found = $exact}
if ($found.Count -eq 0) {exit 2}
if ($found.Count -ne 1) {exit 3}
$found[0][1].Select()
if (!$found[0][1].Current.IsSelected) {exit 4}
[int]$found[0][0]
"""


def focus_codex_tab(thread_id, title, titles):
    if os.name != "nt":
        raise OSError("Focusing a Codex tab needs the Windows companion.")
    from studio_codex import valid_thread_id
    if not valid_thread_id(thread_id):
        raise ValueError("Choose a valid Codex thread.")
    name = title if title and titles.count(title) == 1 else ""
    allow_suffix = bool(name and not any(other.startswith(name+" | ") for other in titles))
    env = {**os.environ, "L99_THREAD_ID": thread_id, "L99_THREAD_TITLE": name,
           "L99_THREAD_SUFFIX": str(int(allow_suffix))}
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    try:
        result = subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-Command", _SELECT_CODEX_TAB],
                                env=env, capture_output=True, timeout=5, creationflags=subprocess.CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired as exc:
        raise OSError("Windows Terminal took too long to select the Codex tab.") from exc
    if result.returncode == 2:
        if not name:
            raise OSError("Give this Codex thread a unique name in its Windows Terminal tab.")
        raise OSError("No matching Windows Terminal tab. Use /title in that Codex session to show its thread title.")
    if result.returncode == 3:
        raise OSError("Multiple Windows Terminal tabs match this thread. Give its tab a unique title.")
    if result.returncode or not result.stdout.strip().isdigit():
        raise OSError("Windows Terminal could not select the Codex tab.")
    hwnd = int(result.stdout.strip())
    api = _Windows()
    pid = api.pid(hwnd)
    if not pid:
        raise OSError("The Codex tab's window closed.")
    _activate_window(hwnd, pid, "Windows Terminal", api, exact=True)
