"""Windows USB companion for the AULA L99 Notepad and YouTube widgets."""
import argparse
import os
import re
import shutil
import struct
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

# This PC's optional browser dependencies live alongside the companion's user data.
if os.name == "nt" and "LOCALAPPDATA" in os.environ:
    packages = Path(os.environ["LOCALAPPDATA"]) / "L99WidgetHost/python"
    if packages.is_dir():
        sys.path.append(str(packages))

import serial
from serial.tools.list_ports import comports

from touch_cards import HOME, LINES, MEMO, Screen
from widget_protocol import (BUNNY, COMMAND, CONTROL_MODE, COOKIE, LIBRARY, NATIVE_PAGES, NOTEPAD, OPEN_LIBRARY, PLAYER, ROWS, SINTEL, STATUS,
                             PAUSE_TO_LIBRARY, RESUME_TO_PLAYER, STRIDE, TOGGLE, VBASE, VIDEOS, encode_frame, serial_write)


def open_notepad():
    if os.name == "nt":
        app = Path(os.environ["SystemRoot"]) / "System32" / "notepad.exe"
    else:
        app = next((path for name in ("gnome-text-editor", "gedit", "mousepad", "kate")
                    if (path := shutil.which(name))), None)
        if not app:
            print("Editor tap received. No supported graphical text editor was found.", flush=True)
            return
    process = subprocess.Popen([str(app)])
    print(f"{Path(app).name} launch requested, PID {process.pid}.", flush=True)


def notepad_demo(screen):
    previous = screen.page()
    saved = {address: screen.read(address, 8) for address in LINES}
    try:
        screen.show(["", "", "NOTEPAD", "", "TAP TO", "OPEN", "ON PC", ""])
        print("Notepad widget is ready. Tap the center of the LCD.", flush=True)
        while True:
            time.sleep(0.4)
            page = screen.page()
            if page != MEMO:
                break
        if page == HOME:
            print("Observed physical panel transition from the widget to Home.", flush=True)
            open_notepad()
    finally:
        for address, value in saved.items():
            if screen.read(address, 8) != value:
                screen.write(address, value)
        if screen.page() in (HOME, MEMO) and previous != screen.page():
            screen.navigate(previous)


def is_bootloader(port):
    if port.serial_number == "TEST_1.0":
        return True
    if os.name != "nt":
        return False
    # Windows can omit the serial number on the port. Query the connected
    # bootloader devnode directly so background reconnects never open a console.
    import ctypes
    from ctypes import wintypes
    locate = ctypes.WinDLL("cfgmgr32").CM_Locate_DevNodeW
    locate.argtypes = (ctypes.POINTER(wintypes.DWORD), wintypes.LPCWSTR, wintypes.ULONG)
    locate.restype = wintypes.ULONG
    node = wintypes.DWORD()
    result = locate(ctypes.byref(node), r"USB\VID_EEEF&PID_268A\TEST_1.0", 0)
    if result not in (0, 0x0d):  # CR_SUCCESS, CR_NO_SUCH_DEVNODE
        raise OSError(f"Windows could not check the L99 bootloader (ConfigMgr {result}).")
    return result == 0


def connect(terminal_ready=False):
    ports = [p for p in comports() if (p.vid, p.pid) == (0xEEEF, 0x268A)]
    if len(ports) != 1:
        raise OSError("Connect one L99 in normal wired mode.")
    if is_bootloader(ports[0]):
        raise OSError("The display is in the resource bootloader.")
    port = serial.Serial(None, 115200, timeout=0.5, write_timeout=5)
    if os.name == "posix":
        port.exclusive = True
    port.dtr = port.rts = terminal_ready
    port.port = ports[0].device
    return port


class PacedScreen(Screen):
    """Leave a quiet interval after each transaction on the display's CDC interface."""
    def __init__(self, port, gap=0.04, settle=False):
        super().__init__(port)
        self.gap = gap
        self.next_transfer = time.monotonic() + gap if settle else 0.0

    def send(self, body):
        remaining = self.next_transfer-time.monotonic()
        if remaining > 0:
            time.sleep(remaining)
        try:
            super().send(body)
        except OSError as exc:
            if len(body) >= 3:
                op = "read request" if body[0] == 3 else "write request"
                address = int.from_bytes(body[1:3], "big")
                exc.add_note(f"Sending {op} to 0x{address:04x}, {len(body)+5} bytes on the wire.")
            raise
        finally:
            self.next_transfer = time.monotonic()+self.gap

    def request(self, body):
        try:
            return super().request(body)
        finally:
            self.next_transfer = time.monotonic()+self.gap


def request_display_restart(expected_port=None):
    if os.name != "nt":
        raise OSError("The device restart uses Windows PnP.")
    # Only the system PnP utility is launched with elevation. The companion stays in the user session.
    utility = Path(os.environ["SystemRoot"]) / "System32/pnputil.exe"
    try:
        ports = subprocess.check_output([str(utility), "/enum-devices", "/connected", "/class", "Ports"],
                                        timeout=8, creationflags=subprocess.CREATE_NO_WINDOW)
    except subprocess.SubprocessError as exc:
        raise OSError("Windows could not identify the L99 display to restart.") from exc
    ids = re.findall(rb":\s*(USB\\VID_EEEF&PID_268A\\[A-Z0-9_&.\-]+)[ \t]*\r?$", ports, re.I | re.M)
    if len(ids) != 1 or ids[0].upper().endswith(b"\\TEST_1.0"):
        raise OSError("Expected one L99 display in normal wired mode.")
    if expected_port is not None and connect().port != expected_port:
        raise OSError("The L99 port changed. Wait for the companion to reconnect.")
    args = subprocess.list2cmdline(["/restart-device", ids[0].decode("ascii")])
    os.startfile(str(utility), "runas", args, str(utility.parent), 0)
    print("Windows accepted the L99 display restart request.", flush=True)


def write_verified(screen, address, data):
    for _ in range(3):
        serial_write(screen, address, data)
        time.sleep(0.012)
        if screen.read(address, len(data)//2) == data:
            return
    raise OSError(f"Widget RAM readback failed at 0x{address:04x}.")


def status(screen, message):
    write_verified(screen, STATUS, message.encode("ascii").ljust(16, b"\0"))


def accept_tap(screen, command):
    expected = struct.pack(">HH", command, COOKIE)
    if screen.read(COMMAND, 2) != expected:
        return False
    serial_write(screen, COMMAND, bytes(4))
    time.sleep(0.012)
    if screen.read(COMMAND, 2) == expected:
        raise OSError("The display did not acknowledge its touch event.")
    return True


def apply_page_request(screen, page, command, cookie):
    destinations = {(PLAYER, PAUSE_TO_LIBRARY): LIBRARY, (LIBRARY, RESUME_TO_PLAYER): PLAYER}
    target = destinations.get((page, command))
    if cookie != COOKIE or target is None or not accept_tap(screen, command):
        return False
    screen.navigate(target)
    print(f"Touch request confirmed: page {page} -> {target}.", flush=True)
    return True


def send_rows(screen, address, payload, verify, watch_page=False):
    # The L99 accepts two rows per write. Its read replies fit 24 words per packet.
    for _ in range(2):
        if watch_page and screen.page() != PLAYER:
            return None
        serial_write(screen, address, payload)
        time.sleep(len(payload)/10500 + 0.003)
        if not verify:
            return 0
        chunks = [payload[i:i+48] for i in range(0, len(payload), 48)]
        if all(screen.read(address+24*i, len(part)//2) == part for i, part in enumerate(chunks)):
            return len(chunks)
    raise OSError(f"Video row readback failed at 0x{address:04x}.")


def draw_frame(screen, rows, previous, sequence, watch_page=False):
    refresh = (sequence - 1) % 30 == 0
    sample_pair = (sequence - 1) % (ROWS//2)
    changed = checked = 0
    suffix = struct.pack(">HH", 0, sequence)
    for first in range(0, ROWS, 2):
        pending = [y for y in (first, first+1) if refresh or previous[y] != rows[y]]
        if pending:
            payload = b"".join(rows[y]+suffix for y in pending)
            verified = send_rows(screen, VBASE+pending[0]*STRIDE, payload,
                                 refresh or first//2 == sample_pair, watch_page)
            if verified is None:
                # A tap can interrupt a retry after the first write changed display RAM.
                for y in pending:
                    previous[y] = None
                break
            checked += verified
            for y in pending:
                previous[y] = rows[y]
            changed += len(pending)
    return changed, checked


@dataclass
class Playback:
    index: int | None = None
    position: float = 0
    paused: bool = False
    interrupted: bool = False


def serve(screen, playback=None):
    from youtube_player import Player
    player = Player()
    previous = [None]*ROWS
    frames = 0
    next_frame = 0
    if playback is None:
        playback = Playback()
    last_page = screen.page()
    native_pages = int.from_bytes(screen.read(CONTROL_MODE, 1), "big") == NATIVE_PAGES
    next_idle_check = time.monotonic() + 4
    print(f"Connected to {screen.port.port} on page {last_page}. Listening for widget taps.", flush=True)
    try:
        if last_page != PLAYER and not playback.interrupted:
            playback.index = None
        elif last_page == PLAYER and playback.index is not None:
            print(f"Restoring {VIDEOS[playback.index][0]} at {playback.position:.1f}s.", flush=True)
            display_status = screen.read(STATUS, 8).rstrip(b"\0")
            if native_pages:
                playback.paused = False
            elif display_status in (b"Paused", b"Playing"):
                playback.paused = display_status == b"Paused"
            try:
                player.open(playback.index, playback.position)
                if playback.paused:
                    player.toggle()
                playback.interrupted = False
            except Exception as exc:
                print(f"Could not resume YouTube: {exc}", flush=True)
            if screen.page() == PLAYER:
                state = "Paused" if playback.paused else "Playing"
                status(screen, state if player.page else "Unavailable")
        while True:
            page = last_page
            if last_page != HOME or time.monotonic() >= next_idle_check:
                page = screen.page()
            page_changed = page != last_page
            command = cookie = 0
            if not native_pages or page == HOME or page_changed or time.monotonic() >= next_idle_check:
                command, cookie, mode = struct.unpack(">HHH", screen.read(COMMAND, 3))
                native_pages = mode == NATIVE_PAGES
                if cookie == COOKIE or page_changed or time.monotonic() >= next_idle_check:
                    page = screen.page()
                    page_changed = page != last_page
                    next_idle_check = time.monotonic() + 2
            if page_changed:
                print(f"LCD page {last_page} -> {page}.", flush=True)
                last_page = page
            if native_pages and page == LIBRARY:
                if player.page and not playback.paused:
                    try:
                        player.set_playing(False)
                        playback.position = player.time()
                        print(f"Native Pause at {playback.position:.2f}s.", flush=True)
                    except Exception as exc:
                        print(f"Player pause failed: {exc}", flush=True)
                        player.close()
                    playback.paused = True
            elif page != PLAYER:
                if not playback.interrupted:
                    playback.index = None
                if player.page:
                    player.close()
                    print(f"Left player for page {page}. Browser closed.", flush=True)
            if apply_page_request(screen, page, command, cookie):
                continue
            if cookie == COOKIE and command in (NOTEPAD, BUNNY, SINTEL, TOGGLE, OPEN_LIBRARY):
                if not accept_tap(screen, command):
                    continue
                if command in (BUNNY, SINTEL) and page == LIBRARY:
                    # The native button sets the mailbox before navigating to the player.
                    deadline = time.monotonic()+1
                    while page == LIBRARY and time.monotonic() < deadline:
                        time.sleep(0.04)
                        page = screen.page()
                print(f"Touch event {command} on page {page}.", flush=True)
                if command == NOTEPAD and page == HOME:
                    open_notepad()
                elif command == OPEN_LIBRARY and page == HOME:
                    screen.navigate(LIBRARY)
                elif command in (BUNNY,SINTEL) and page == PLAYER:
                    index = command-BUNNY
                    if not playback.interrupted or playback.index != index:
                        playback.position = 0
                    playback.index, playback.paused, playback.interrupted = index, False, False
                    status(screen, "Loading")
                    try:
                        player.open(playback.index, playback.position)
                    except Exception as exc:
                        print(f"Could not open YouTube: {exc}", flush=True)
                        if screen.page() == PLAYER:
                            status(screen, "Unavailable")
                        continue
                    if screen.page() != PLAYER:
                        player.close()
                        continue
                    print(f"Playing {VIDEOS[command-BUNNY][0]}.", flush=True)
                    status(screen, "Playing")
                    previous = [None]*ROWS
                    frames = next_frame = 0
                elif command == TOGGLE and playback.index is not None and page == PLAYER:
                    try:
                        if player.page:
                            state = player.toggle()
                        else:
                            player.open(playback.index, playback.position)
                            state = "Playing"
                            previous = [None]*ROWS
                            frames = 0
                    except Exception as exc:
                        print(f"YouTube control failed: {exc}", flush=True)
                        player.close()
                        status(screen, "Unavailable")
                        continue
                    playback.paused = state == "Paused"
                    playback.position = player.time()
                    status(screen, state)
                    print(f"{state} at {playback.position:.2f}s.", flush=True)
            if (native_pages and page_changed and page == PLAYER and command not in (BUNNY, SINTEL)
                    and (playback.paused or not player.page)):
                try:
                    if player.page:
                        player.set_playing(True)
                    else:
                        if playback.index is None:
                            playback.index, playback.position = 0, 0
                        player.open(playback.index, playback.position)
                        previous = [None]*ROWS
                        frames = 0
                    playback.paused = False
                    print(f"Native Play at {player.time():.2f}s.", flush=True)
                except Exception as exc:
                    print(f"Player resume failed: {exc}", flush=True)
                    player.close()
                    status(screen, "Unavailable")
            if player.page and page == PLAYER and not playback.paused and time.monotonic() >= next_frame:
                try:
                    rows = encode_frame(player.frame())
                    media_time = player.time()
                    playback.position = media_time
                except Exception as exc:
                    print(f"YouTube playback stopped: {exc}", flush=True)
                    player.close()
                    status(screen, "Unavailable")
                    continue
                if screen.page() != PLAYER:
                    continue
                changed, checked = draw_frame(screen, rows, previous, frames % 65535 + 1, native_pages)
                frames += 1
                if frames <= 3 or frames % 30 == 0:
                    print(f"Frame {frames}, video {media_time:.2f}s, {changed} rows sent, {checked} chunks verified.", flush=True)
                next_frame = time.monotonic()+0.12
            time.sleep(0.16 if player.page and not playback.paused else 0.45)
    finally:
        player.close()


def run_companion(resume=None, recover_usb=False):
    last_error = None
    playback = Playback(*resume) if resume else Playback()
    timeouts = 0
    next_restart = 0
    while True:
        connected_at = time.monotonic()
        try:
            with connect(terminal_ready=True) as connection:
                serve(PacedScreen(connection), playback)
        except OSError as exc:
            playback.interrupted = playback.index is not None
            if time.monotonic() - connected_at > 20:
                timeouts = 0
            timeouts = timeouts + 1 if isinstance(exc, serial.SerialTimeoutException) else 0
            if str(exc) != last_error:
                print(f"Waiting for the L99: {exc}", flush=True)
                last_error = str(exc)
            if recover_usb and timeouts >= 2 and time.monotonic() >= next_restart:
                print("Requesting a Windows restart of the L99 display interface.", flush=True)
                try:
                    request_display_restart()
                except OSError as err:
                    print(f"Windows did not start the recovery: {err}", flush=True)
                    recover_usb = False
                next_restart = time.monotonic() + 60
                timeouts = 0
            time.sleep(3)


def run_launcher():
    """Listen for the onboard Home launcher, releasing the port between polls."""
    port = None
    last_error = None
    expected = struct.pack(">HH", NOTEPAD, COOKIE)
    while True:
        try:
            opening = port is None
            if opening:
                port = connect(terminal_ready=True)
            launch = False
            with port:
                screen = PacedScreen(port)
                if screen.read(COMMAND, 2) == expected and screen.page() == HOME:
                    launch = accept_tap(screen, NOTEPAD)
            if opening:
                print(f"L99 Notepad launcher listening on {port.port}.", flush=True)
            last_error = None
            if launch:
                try:
                    open_notepad()
                except OSError as exc:
                    print(f"Could not launch the text editor: {exc}", flush=True)
        except OSError as exc:
            port = None
            if str(exc) != last_error:
                print(f"Waiting for the L99 launcher: {exc}", flush=True)
                last_error = str(exc)
        time.sleep(2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo-notepad", action="store_true", help="Run the one-tap demo on the native Memo page.")
    parser.add_argument("--resume-video", choices=[video[1] for video in VIDEOS],
                        help="Resume a selected title if the LCD is still on the player page.")
    parser.add_argument("--at", type=int, default=0, help="Resume position, in seconds.")
    parser.add_argument("--recover-usb", action="store_true",
                        help="Request a Windows-approved display interface restart after repeated USB write timeouts.")
    parser.add_argument("--launcher-only", action="store_true",
                        help="Handle Home's Notepad tile with a brief mailbox check every two seconds.")
    parser.add_argument("--reconnect-display", action="store_true",
                        help="Request one Windows-approved restart of the L99 display interface, then exit.")
    args = parser.parse_args()
    if args.launcher_only and (args.recover_usb or args.reconnect_display or args.demo_notepad or args.resume_video):
        parser.error("--launcher-only runs by itself.")
    if args.at < 0 or (args.at and not args.resume_video):
        parser.error("--at needs a selected video and a nonnegative time.")
    if args.reconnect_display:
        request_display_restart()
    elif args.launcher_only:
        run_launcher()
    elif args.demo_notepad:
        with connect() as connection:
            notepad_demo(Screen(connection))
    else:
        selection = next((i for i, (_, vid) in enumerate(VIDEOS) if vid == args.resume_video), None)
        run_companion((selection, args.at) if selection is not None else None, args.recover_usb)
