"""Run a touch-operated counter on the L99's existing Memo page."""
import argparse
import time

from touch_cards import HOME, LINES, MEMO
from widget_host import PacedScreen, connect


def run(screen, target):
    original_page = screen.page()
    saved = [screen.read(address, 8) for address in LINES]
    lines = ["TAPS", "", "0", "", "TAP", "CENTER", "TO ADD", "ONE"]
    screen.show(lines)
    count = 0
    print("Counter ready. Tap once when the number is visible.", flush=True)
    try:
        while count < target:
            time.sleep(0.5)
            page = screen.page()
            if page == MEMO:
                continue
            if page != HOME:
                print(f"Left counter for page {page}.", flush=True)
                break
            # A native center tap takes Memo to Home. Rearm it after the update.
            count += 1
            screen.write(LINES[2], str(count).encode("ascii").ljust(16, b"\0"))
            screen.navigate(MEMO)
            print(f"Tap {count} confirmed. Counter and page read back.", flush=True)
        if count == target:
            time.sleep(2)
            print(f"Completed {count} taps.", flush=True)
    except KeyboardInterrupt:
        print("Counter stopped.", flush=True)
    except OSError:
        print(f"USB failed after {count} observed taps. Temporary Memo text may still be visible.", flush=True)
        raise
    for address, old in zip(LINES, saved):
        if screen.read(address, 8) != old:
            screen.write(address, old)
    if screen.page() in (MEMO, HOME):
        screen.navigate(original_page)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--taps", type=int, default=12, choices=range(1, 100),
                        metavar="1-99")
    args = parser.parse_args()
    with connect(terminal_ready=True) as port:
        run(PacedScreen(port), args.taps)
