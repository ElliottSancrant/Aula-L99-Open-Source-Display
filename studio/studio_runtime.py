"""Connect matching L99 Studio layouts to programs and data on this computer."""
import ctypes
from ctypes import wintypes as wt
import datetime as dt
import json
import logging
import os
from pathlib import Path
import stat
import struct
import subprocess
import webbrowser

from studio_codex import (BINDING as CODEX_BINDING, CodexPager, is_codex_source,
                          is_current, read_feed, thread_slot)
from studio_model import (COMMAND, COOKIE, MEDIA, PAGE_NUMBERS, TEXT_WORDS, command_id,
                          local_page, project_signature, required_bindings, validate_project, value_address)
from studio_windows import focus_application, focus_codex_tab, process_image_reader, win_function
from thread_layout import ADVANCES


def check_binding(kind, path):
    """Resolve a file explicitly selected on this computer by its owner."""
    if kind not in ("app", "text", "json") or not isinstance(path, (str, Path)):
        raise ValueError("Choose a local program or data file.")
    file = Path(path)
    if not file.is_absolute() or (os.name == "nt" and (not file.drive.endswith(":") or ":" in str(file)[2:])):
        raise ValueError("Choose an absolute path on a local drive.")
    try:
        file = file.resolve(strict=True)
        if not stat.S_ISREG(file.stat().st_mode):
            raise ValueError("Select a file.")
    except (OSError, RuntimeError) as exc:
        raise ValueError("The selected file is unavailable.") from exc
    if os.name == "nt" and not file.drive.endswith(":"):
        raise ValueError("Choose a file on a local drive.")
    if kind == "app":
        if os.name == "nt" and file.suffix.lower() != ".exe":
            raise ValueError("Choose the application's .exe file.")
        if os.name != "nt" and not os.access(file, os.X_OK):
            raise ValueError("Choose an executable application.")
    return str(file)


class _ProcessEntry(ctypes.Structure):
    _fields_ = [("size", wt.DWORD), ("usage", wt.DWORD), ("pid", wt.DWORD),
                ("heap", ctypes.c_size_t), ("module", wt.DWORD), ("threads", wt.DWORD),
                ("parent", wt.DWORD), ("priority", wt.LONG), ("flags", wt.DWORD),
                ("name", wt.WCHAR * 260)]


def _windows_running(paths):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    snapshot = win_function(kernel, "CreateToolhelp32Snapshot", wt.HANDLE, wt.DWORD, wt.DWORD)
    first = win_function(kernel, "Process32FirstW", wt.BOOL, wt.HANDLE, ctypes.POINTER(_ProcessEntry))
    next_item = win_function(kernel, "Process32NextW", wt.BOOL, wt.HANDLE, ctypes.POINTER(_ProcessEntry))
    image_for = process_image_reader(kernel)
    close = win_function(kernel, "CloseHandle", wt.BOOL, wt.HANDLE)
    by_name = {}
    state = {p: "Closed" for p in paths}
    for p in paths:
        by_name.setdefault(Path(p).name.casefold(), set()).add(p)
    handle = snapshot(2, 0)
    if handle == ctypes.c_void_p(-1).value:
        return dict.fromkeys(paths, "Unknown")
    try:
        entry = _ProcessEntry()
        entry.size = ctypes.sizeof(entry)
        ok = first(handle, ctypes.byref(entry))
        if not ok:
            return dict.fromkeys(paths, "Unknown")
        while ok:
            matches = by_name.get(entry.name.casefold())
            if matches:
                executable = image_for(entry.pid)
                for path in matches:
                    if executable == os.path.normcase(path):
                        state[path] = "Running"
                    elif executable is None and state[path] == "Closed":
                        state[path] = "Unknown"
            ok = next_item(handle, ctypes.byref(entry))
    finally:
        close(handle)
    return state


def _running(paths):
    if not paths:
        return {}
    if os.name == "nt":
        return _windows_running(paths)
    if Path("/proc/self/exe").is_symlink():
        active = set()
        for entry in Path("/proc").iterdir():
            if entry.name.isdecimal():
                try:
                    active.add(os.readlink(entry / "exe"))
                except OSError:
                    continue
        return {p: "Running" if p in active else "Closed" for p in paths}
    return dict.fromkeys(paths, "Unknown")


def _source_value(source, bindings, running, counters=None):
    kind, target = source["type"], source["target"]
    if kind == "clock":
        fmt = {"HH:mm": "%H:%M", "HH:mm:ss": "%H:%M:%S", "date": "%Y-%m-%d"}[target]
        return dt.datetime.now().strftime(fmt)
    if kind == "counter":
        return str((counters or {}).get(target, 0))
    file = bindings.get(target)
    if not file:
        return "Choose a file"
    if kind == "running":
        return running.get(file, "Unknown")
    try:
        with open(file, "rb") as stream:
            if kind == "text":
                # A game's log can be much larger than its last line.
                size = stream.seek(0, os.SEEK_END)
                stream.seek(max(0, size - 65536))
                lines = stream.read(65536).decode("utf-8-sig", "replace").splitlines()
                return next((line.strip() for line in reversed(lines) if line.strip()), "")
            data = stream.read(524289)
            if len(data) > 524288:
                return "JSON too large"
        value = json.loads(data.decode("utf-8-sig"))
        key = source.get("key", "")
        for part in key.split(".") if key else ():
            if isinstance(value, list):
                if not part.isascii() or not part.isdecimal():
                    return "Field missing"
                value = value[int(part)]
            elif isinstance(value, dict):
                value = value[part]
            else:
                return "Field missing"
        if isinstance(value, (dict, list)):
            return "Choose a field"
        if isinstance(value, bool) or value is None:
            return json.dumps(value)
        return str(value)
    except (IndexError, KeyError):
        return "Field missing"
    except (ValueError, RecursionError):
        return "Invalid data"
    except OSError:
        return "File unavailable"


def _lcd_text(value, width):
    # Stock GB2312 has the centered separator at A1 A4 under the Japanese middle-dot code point.
    clean = " ".join(value.split()).replace("·", "・").encode("gb2312", "replace").decode("gb2312")
    raw = bytearray()
    pixels = 0
    for c in clean:
        encoded = c.encode("gb2312")
        if not c.isprintable():
            continue
        advance = ADVANCES[ord(c)-32] if 32 <= ord(c) < 127 else 20
        if len(raw) + len(encoded) > TEXT_WORDS*2-2 or pixels + advance > width:
            break
        raw.extend(encoded)
        pixels += advance
    return bytes(raw).ljust(TEXT_WORDS*2, b"\0")


class StudioSession:
    """One companion, with at most one deferred tap and bounded visible-page writes."""
    def __init__(self, project, bindings, emit=None):
        self.project = validate_project(project)
        self.signature = project_signature(self.project)
        self.bindings = {}
        self.binding_errors = {}
        self.counters = {}
        self.codex = CodexPager()
        self.emit = emit
        for name, kind in required_bindings(self.project).items():
            if name in bindings:
                try:
                    self.bindings[name] = check_binding(kind, bindings[name])
                except ValueError as exc:
                    # Moving one linked app or file must leave the rest of the board usable.
                    self.binding_errors[name] = str(exc)
        self.pages = dict(zip(PAGE_NUMBERS, self.project["pages"]))
        self.reset()

    def reset(self):
        self.native = None
        self.clearing = None
        self.sent = {}
        self.unchecked = {}
        self.cursor = 0
        self.writes_since_check = 0
        self.visible_threads = {}

    def _values(self, screen, page_index, widgets):
        paths = {self.bindings[s["target"]] for w in widgets
                 if w["type"] == "value" and (s := w["source"])["type"] == "running"
                 and s["target"] in self.bindings}
        running = _running(paths)
        values = {}
        codex_fields = None
        row_values = {}
        selectable = any(thread_slot(w.get("action", {}).get("target", "")) is not None for w in widgets)
        for index, widget in enumerate(widgets):
            if widget["type"] == "value":
                addr = value_address(page_index, index)
                source = widget["source"]
                missing = source["type"] in ("running", "text", "json") and source["target"] in self.binding_errors
                if is_codex_source(source):
                    if codex_fields is None:
                        feed = {} if missing else read_feed(self.bindings.get(CODEX_BINDING))
                        codex_fields = self.codex.fields(feed, selectable=selectable)
                    text = codex_fields.get(source["key"], "")
                    if selectable and source["key"].startswith("threads."):
                        slot = int(source["key"].split(".")[1])
                        row_values.setdefault(slot, []).append(addr)
                else:
                    text = ("File unavailable" if missing else
                            _source_value(source, self.bindings, running, self.counters))
                values[addr] = _lcd_text(text, widget["w"]-16)
        if not values:
            return

        addresses = list(values)
        # A long thread list used to queue four full fields immediately after a
        # page transition. Limit redraws to one field per USB session and verify
        # on a separate session. The touch mailbox always gets serviced first.
        order = addresses[self.cursor:] + addresses[:self.cursor]
        changed = next((a for a in order if self.sent.get(a) != values[a]), None)
        check = next((a for a in self.unchecked if self.sent.get(a) == values[a]), None)
        if check is not None and (changed is None or self.writes_since_check >= len(addresses)):
            if screen.read(check, TEXT_WORDS) != values[check]:
                self.sent.pop(check, None)
            self.unchecked.pop(check)
            self.writes_since_check = 0
        elif changed is not None:
            screen.send(struct.pack(">BH", 0x10, changed) + values[changed])
            self.sent[changed] = values[changed]
            self.unchecked[changed] = True
            self.writes_since_check += 1
            self.cursor = (addresses.index(changed) + 1) % len(addresses)
        self.visible_threads = {
            slot: row["id"] for slot, row in enumerate(self.codex.visible)
            if row.get("id") and row_values.get(slot) and
            all(self.sent.get(addr) == values[addr] for addr in row_values[slot])
        } if selectable else {}

    def poll(self, screen):
        native = screen.page()
        if native != self.native:
            self.reset()
            self.native = native
        page = self.pages.get(native)
        if page is None:
            return "Connected · idle clock" if native == 26 else "Connected · built-in page", None
        slots = page["widgets"]
        if local_page(page):
            return f"Connected · {page['name']}", None
        index = PAGE_NUMBERS.index(native)
        cmd, cookie, sig1, sig2 = struct.unpack(">4H", screen.read(COMMAND, 4))
        if (sig1, sig2) != self.signature:
            self.reset()
            return "Waiting for the matching layout. Tap a Studio button or the Home background.", None
        widget_index = cmd-command_id(index, 0)
        current = None
        if cookie == COOKIE and 0 <= widget_index < len(slots):
            w = slots[widget_index]
            if w.get("action", {}).get("type") in (
                    "app", "focus", "steam", "url", "discord", "counter", "media", "event"):
                current = widget_index
        ready = None
        if self.clearing is not None and self.clearing != current:
            ready = slots[self.clearing]
        self.clearing = None
        if current is not None:
            # This clears only the command and cookie; the two signature words survive.
            screen.send(struct.pack(">BHHH", 0x10, COMMAND, 0, 0))
            self.clearing = current
        elif ready is None:
            self._values(screen, index, slots)
        return f"Connected · {page['name']}", ready

    def dispatch(self, widget):
        action = widget["action"]
        kind, target = action["type"], action["target"]
        if kind in ("app", "focus"):
            if target in self.binding_errors:
                raise ValueError(f"Reconnect “{target}”. {self.binding_errors[target]}")
            if target not in self.bindings:
                raise ValueError(f"Choose an application for “{target}” in Connections.")
            path = check_binding("app", self.bindings[target])
            if kind == "focus":
                focus_application(path)
                return f"Focused · {widget['label']}"
            subprocess.Popen([path], cwd=str(Path(path).parent))
        elif kind == "steam":
            uri = "steam://rungameid/" + target
            if os.name == "nt":
                os.startfile(uri)
            elif not webbrowser.open(uri):
                raise OSError("Could not open Steam.")
        elif kind in ("url", "discord"):
            if not webbrowser.open_new_tab(target or "https://discord.com/channels/@me"):
                raise OSError("Could not open the default browser.")
        elif kind == "counter":
            self.counters[target] = self.counters.get(target, 0) + 1
            return f"{target} · {self.counters[target]}"
        elif kind == "media":
            _send_media_key(target)
            return f"Media control · {widget['label']}"
        elif kind == "event":
            page = self.pages[self.native]
            dashboard = any(w["type"] == "value" and is_codex_source(w["source"]) for w in page["widgets"])
            slot = thread_slot(target) if dashboard and widget["type"] == "value" else None
            if slot is not None:
                return self._focus_thread(slot)
            handled = dashboard and self.codex.navigate(target)
            if handled:
                self.visible_threads.clear()
            if self.emit is not None:
                self.emit({"event":target, "page":page["id"], "widget":widget["id"]})
            elif not handled:
                raise ValueError("Start the companion from L99 Studio to publish app events.")
            return f"App event · {target}"
        return f"Opened · {widget['label']}"

    def _focus_thread(self, slot):
        thread_id = self.visible_threads.get(slot)
        if thread_id is None:
            if slot < len(self.codex.visible) and self.codex.visible[slot].get("name") and not self.codex.visible[slot].get("id"):
                raise ValueError("Update the Codex Feed helper to open threads.")
            raise ValueError("No current thread in this row. Wait for the list to update.")
        feed = read_feed(self.bindings.get(CODEX_BINDING))
        if not is_current(feed):
            raise ValueError("The Codex feed is offline or stale.")
        threads = feed["threads"]
        row = next((row for row in threads if row.get("id") == thread_id), None)
        if row is None:
            raise ValueError("That thread has left the list.")
        focus_codex_tab(thread_id, row["name"], [item["name"] for item in threads])
        return f"Focused Codex · {row['name']}"


def _send_media_key(target):
    if target not in MEDIA:
        raise ValueError("Choose a supported media control.")
    if os.name != "nt":
        raise OSError("Media controls need the Windows companion.")
    # Win32 INPUT is a tagged union; MOUSEINPUT sets its size on both Win32 and Win64.
    class Key(ctypes.Structure):
        _fields_ = [("vk", wt.WORD), ("scan", wt.WORD), ("flags", wt.DWORD),
                    ("time", wt.DWORD), ("extra", ctypes.c_size_t)]
    class Mouse(ctypes.Structure):
        _fields_ = [("x", wt.LONG), ("y", wt.LONG), ("data", wt.DWORD), ("flags", wt.DWORD),
                    ("time", wt.DWORD), ("extra", ctypes.c_size_t)]
    class Payload(ctypes.Union):
        _fields_ = [("key", Key), ("mouse", Mouse)]
    class Input(ctypes.Structure):
        _fields_ = [("kind", wt.DWORD), ("payload", Payload)]
    events = (Input*2)()
    for event, flags in zip(events, (1, 3)):  # extended key down, extended key up
        event.kind = 1
        event.payload.key = Key(MEDIA[target], 0, flags, 0, 0)
    send = ctypes.WinDLL("user32", use_last_error=True).SendInput
    send.argtypes = (wt.UINT, ctypes.POINTER(Input), ctypes.c_int)
    send.restype = wt.UINT
    count = send(2, events, ctypes.sizeof(Input))
    if count == 1:
        count += send(1, ctypes.byref(events[1]), ctypes.sizeof(Input))
    if count != 2:
        raise OSError("Windows could not deliver the media control.")


def run_companion(project, bindings, stop, report, emit=None, on_stall=None):
    """Blocking worker. The caller owns its stop event and UI status callback."""
    import widget_host as host
    session = StudioSession(project, bindings, emit)
    port = None
    previous = None
    action_page = None
    action_message = ""
    failures = 0
    terminal_ready = False
    last_timeout = None
    while not stop.is_set():
        try:
            opening = port is None
            if opening:
                port = host.connect(terminal_ready=terminal_ready)
            with port:
                state, widget = session.poll(host.PacedScreen(port, gap=0.18, settle=opening))
            last_timeout = None
            failures = 0
        except OSError as exc:
            device = port.port if port is not None else None
            port = None
            no_reply = isinstance(exc, TimeoutError)
            timed_out = no_reply or isinstance(exc, host.serial.SerialTimeoutException)
            # Try an asserted DTR/RTS session once after a silent read. Keep
            # that configuration only if it works. Never replay a failed write.
            timeout = (device, type(exc)) if timed_out and device else None
            terminal_ready = no_reply and timeout != last_timeout and not terminal_ready
            if timeout and timeout != last_timeout:
                logging.warning("Display USB timeout on %s, LCD page %s: %s", device, session.native,
                                " ".join(getattr(exc, "__notes__", ())) or str(exc))
            last_timeout = timeout
            session.reset()
            failures = min(failures + 1, 4)
            state, widget = f"Waiting for keyboard · {exc}", None
            if timeout:
                issue = "No display reply" if no_reply else "Display USB write timed out"
                state = (f"{issue} on {device}. Retrying automatically. If this persists, stop the companion "
                         "after any update finishes, power-cycle the keyboard and reconnect USB.")
        if on_stall:
            on_stall(last_timeout[0] if last_timeout else None)
        if state != action_page:
            action_message = ""
        if widget is not None and not stop.is_set():
            action_page = state
            try:
                action_message = session.dispatch(widget)
            except (ValueError, OSError, webbrowser.Error) as exc:
                action_message = str(exc)
        if action_message:
            state = f"{state} · Last tap · {action_message}"
        if state != previous:
            report(state)
            previous = state
        stop.wait(2 ** max(1, failures))
