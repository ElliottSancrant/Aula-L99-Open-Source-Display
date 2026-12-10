"""Exercise the installed L99's native video controls without a browser or network."""
import argparse
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

WHEEL = Path(__file__).resolve().parent / "lib" / "pyserial-3.5-py2.py3-none-any.whl"
if WHEEL.is_file():
    sys.path.insert(0, str(WHEEL))

from touch_cards import HOME
from widget_host import PacedScreen, apply_page_request, connect, draw_frame
from widget_protocol import COLS, COMMAND, CONTROL_MODE, LIBRARY, NATIVE_PAGES, PLAYER, ROWS, STRIDE, VBASE


class DiagnosticScreen(PacedScreen):
    def __init__(self, port):
        super().__init__(port)
        self.phase = "initial page check"
        self.operation = None
        self.last_reply = None
        self.last_page = None
        self.queue_counts = None
        self.started = time.monotonic()

    def send(self, body):
        address = int.from_bytes(body[1:3], "big")
        if body[0] == 3:
            words = int.from_bytes(body[3:5], "big")
            description = f"read request for {words} word(s) at 0x{address:04x}"
        else:
            description = f"RAM write of {len(body)-3} byte(s) at 0x{address:04x}"
        self.operation = f"sending {description}"
        self.started = time.monotonic()
        try:
            super().send(body)
        except OSError:
            if sys.platform.startswith("linux"):
                try:
                    self.queue_counts = (self.port.out_waiting, self.port.in_waiting)
                except OSError:
                    pass
            raise
        self.operation = f"awaiting reply to {description}" if body[0] == 3 else None

    def read(self, address, count):
        result = super().read(address, count)
        self.last_reply = f"{count} word(s) at 0x{address:04x}"
        self.operation = None
        return result

    def page(self):
        self.last_page = super().page()
        return self.last_page

    def log_failure(self, log):
        log(f"Test phase: {self.phase}. Last successful read: {self.last_reply or 'none'}.")
        if self.last_page is not None:
            log(f"Last page reported by the LCD: {self.last_page}.")
        if self.operation:
            log(f"Failed while {self.operation} ({time.monotonic()-self.started:.2f}s elapsed).")
        if self.queue_counts is not None:
            tx, rx = self.queue_counts
            log(f"Linux driver queue estimate at write failure: {tx} outgoing, {rx} incoming bytes.")


def poll_only(screen, log, expected_page=None):
    screen.phase = "page reads only"
    log("Reading the page every 0.5s for 90s. Leave the LCD as it is.")
    start = time.monotonic()
    reads = 0
    while True:
        page = screen.page()
        if expected_page is not None and page != expected_page:
            raise ValueError(f"LCD left page {expected_page} during page polling (now {page}).")
        reads += 1
        elapsed = time.monotonic() - start
        if elapsed >= 90:
            log(f"PASS: {reads} successful page reads over {elapsed:.1f}s, final page {page}.")
            return True
        if reads == 1 or reads % 30 == 0:
            log(f"Page {page}, {reads} successful reads in {elapsed:.1f}s.")
        time.sleep(0.5)


def pattern(frame):
    rows = []
    for y in range(ROWS):
        row = bytearray()
        for x in range(COLS):
            shade = (x + y + frame) % 8
            glyph = shade * 585  # Four identical three-bit gray samples in one 8 × 8 tile.
            row.extend((0xA1 + glyph//94, 0xA1 + glyph%94))
        rows.append(bytes(row))
    return rows


def compare_player(screen, log):
    screen.phase = "opening the player for comparison"
    if screen.page() != PLAYER:
        log("On the LCD, open YouTube and select either title. Then leave it untouched.")
        deadline = time.monotonic() + 120
        while screen.page() != PLAYER:
            if time.monotonic() >= deadline:
                raise ValueError("The player page did not open within two minutes.")
            time.sleep(0.5)
    if int.from_bytes(screen.read(CONTROL_MODE, 1), "big") != NATIVE_PAGES:
        raise ValueError("Select a title using the installed native Play/Pause layout.")
    log(f"Stage 1 of 2: player page {PLAYER}, page reads only.")
    poll_only(screen, log, expected_page=PLAYER)
    log("Stage 2 of 2: same page and connection, drawing moving bands for 90s.")
    previous = [None]*ROWS
    frames = 0
    start = time.monotonic()
    while time.monotonic() - start < 90:
        screen.phase = f"page check before steady animation frame {frames+1}"
        if screen.page() != PLAYER:
            raise ValueError("LCD left the player during steady animation.")
        rows = pattern(frames)
        screen.phase = f"steady animation frame {frames+1}"
        sent, verified = draw_frame(screen, rows, previous, frames+1, True)
        if previous != rows:
            raise ValueError("LCD left the player during a frame transfer.")
        frames += 1
        log(f"Frame {frames} complete, {sent} rows sent, {verified} chunks read back.")
        time.sleep(0.18)
    screen.phase = "checking the last steady animation frame"
    if screen.page() != PLAYER:
        raise ValueError("LCD left the player before the final frame check.")
    if int.from_bytes(screen.read(VBASE + ROWS*STRIDE - 1, 1), "big") != frames:
        raise OSError("The last row did not return the final frame number.")
    log(f"PASS: both player stages completed. Final frame {frames} confirmed by readback.")


def run(screen, log, queued=False):
    page = screen.page()
    if page in (PLAYER, LIBRARY):
        screen.navigate(HOME)
    elif page != HOME:
        raise ValueError("Return the keyboard to Home, then run the check again.")
    log("Tap YouTube on the keyboard, then select either title. Moving diagonal bands should appear.")
    log("Tap Pause, wait for the bands to stop, then tap Play. Repeat four times.")
    previous = [None]*ROWS
    frames = cycles = 0
    last = HOME
    paused = False
    frames_after_resume = 0
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        screen.phase = f"page check after {frames} complete frames and {cycles} resumes"
        page = screen.page()
        if queued and page in (LIBRARY, PLAYER):
            mailbox = screen.read(COMMAND, 2)
            command = int.from_bytes(mailbox[:2], "big")
            cookie = int.from_bytes(mailbox[2:], "big")
            if apply_page_request(screen, page, command, cookie):
                page = screen.page()
        if page != last:
            log(f"LCD page {last} -> {page} at animation frame {frames}.")
            if last == PLAYER and page == LIBRARY:
                paused = True
            elif paused and last == LIBRARY and page == PLAYER:
                cycles += 1
                paused = False
                frames_after_resume = 0
                log(f"Observed resume {cycles}.")
            elif page == HOME and frames:
                log("The user returned to Home before completing four cycles.")
                return False
            else:
                paused = False
            last = page
        if page == PLAYER:
            if not frames and int.from_bytes(screen.read(CONTROL_MODE, 1), "big") != NATIVE_PAGES:
                raise ValueError("The installed screen did not report the native Play/Pause layout.")
            screen.phase = f"drawing frame {frames+1} after {cycles} resumes"
            rows = pattern(frames)
            sent, verified = draw_frame(screen, rows, previous, frames % 65535 + 1, True)
            if previous == rows:
                frames += 1
                frames_after_resume += 1
                log(f"Frame {frames} complete, {sent} rows sent, {verified} chunks read back.")
                if cycles >= 4 and frames_after_resume >= 4:
                    log("PASS: four observed pause/resume cycles and four further complete frames.")
                    return True
            else:
                log(f"Frame {frames+1} interrupted by a page change after {sent} rows.")
        time.sleep(0.18 if page == PLAYER else 0.35)
    log(f"Time limit reached after {frames} frames and {cycles} completed cycles.")
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--poll-only", action="store_true", help="read the current page for 90 seconds without drawing or navigating")
    modes.add_argument("--compare-player", action="store_true", help="compare 90s of page polling with 90s of animation on the same player page")
    modes.add_argument("--queued-controls", action="store_true", help="test touch navigation coordinated by the host between frames")
    args = parser.parse_args()
    filename = "l99-usb-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".log"
    path = Path.cwd() / filename
    with path.open("x", encoding="utf-8") as output:
        def log(message):
            line = datetime.now(timezone.utc).isoformat(timespec="milliseconds") + " " + message
            print(line, flush=True)
            print(line, file=output, flush=True)
        log(f"Local test log: {path}")
        try:
            with connect(terminal_ready=True) as port:
                screen = DiagnosticScreen(port)
                log(f"Display {port.port}.")
                try:
                    if args.poll_only:
                        return 0 if poll_only(screen, log) else 1
                    if args.compare_player:
                        compare_player(screen, log)
                        return 0
                    log(f"Initial page {screen.page()}.")
                    success = run(screen, log, args.queued_controls)
                    screen.phase = "returning to Home"
                    if screen.page() in (LIBRARY, PLAYER):
                        screen.navigate(HOME)
                    return 0 if success else 1
                except OSError:
                    # The tty may spend additional time draining when the context closes.
                    screen.log_failure(log)
                    raise
        except (OSError, ValueError, KeyboardInterrupt) as exc:
            log(f"Stopped: {type(exc).__name__}: {exc}")
            return 1


if __name__ == "__main__":
    sys.exit(main())
