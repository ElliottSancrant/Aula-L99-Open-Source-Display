"""An editable, tap-to-reveal card deck on an AULA L99's built-in memo page."""
import argparse
import json
import struct
import sys
import time
from pathlib import Path

import serial
from serial.tools.list_ports import comports


HOME, MEMO = 1, 20
PAGE = 0x7000
# Native page 20 has eight text widgets, each bound to a separate word address.
LINES = tuple(0x0110 + 0x20 * i for i in range(8))
DEFAULT_CARDS = Path(__file__).with_name("cards.json")


def crc16(data):
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ (0xA001 if crc & 1 else 0)
    return crc


class Screen:
    def __init__(self, port):
        self.port = port

    def send(self, body):
        message = b"\x5a\xa5" + bytes([len(body) + 2]) + body + struct.pack("<H", crc16(body))
        if self.port.write(message) != len(message):
            raise serial.SerialTimeoutException("Incomplete L99 request")

    def _receive(self, size, deadline):
        """A serial read can return a fragment even while the panel is replying."""
        data = bytearray()
        while len(data) < size and time.monotonic() < deadline:
            data.extend(self.port.read(size - len(data)))
        if len(data) != size:
            raise TimeoutError("The L99 did not reply on " + self.port.port)
        return bytes(data)

    def request(self, body):
        self.send(body)
        deadline = time.monotonic() + 1.5
        while time.monotonic() < deadline:
            header = self._receive(3, deadline)
            if header[:2] != b"\x5a\xa5" or not 3 <= header[2] <= 64:
                raise OSError("Unexpected L99 reply header: " + header.hex())
            packet = self._receive(header[2], deadline)
            if crc16(packet[:-2]) != int.from_bytes(packet[-2:], "little"):
                raise OSError("Incomplete reply or wrong L99 checksum")
            reply = packet[:-2]
            if reply in (b"\x03\xff", b"\x10\xff"):
                continue
            # A late reply to a retried read can precede the next variable.
            if body[0] == 3 and reply[0] == 3 and reply[:5] != body:
                continue
            return reply
        raise TimeoutError("The L99 did not reply on " + self.port.port)

    def read(self, address, count):
        body = struct.pack(">BHH", 3, address, count)
        try:
            reply = self.request(body)
        except TimeoutError:
            # The panel can miss the first read while it redraws a page.
            self.port.reset_input_buffer()
            try:
                reply = self.request(body)
            except TimeoutError as exc:
                exc.add_note(f"No reply after two reads of 0x{address:04x} ({count} words).")
                raise
        if not reply.startswith(body) or len(reply) != len(body) + count * 2:
            raise OSError("Unexpected L99 variable read: " + reply.hex())
        return reply[len(body):]

    def write(self, address, data):
        limit = 2 if address == PAGE else 16
        if address not in (*LINES, PAGE) or not 0 < len(data) <= limit or len(data) % 2:
            raise ValueError("Write outside card or navigation variables")
        # V1.06 applies RAM writes silently. Verify with a separate read.
        self.send(struct.pack(">BH", 0x10, address) + data)
        time.sleep(0.6 if address == PAGE else 0.02)
        if self.read(address, len(data) // 2) != data:
            raise OSError(f"L99 variable 0x{address:04x} failed readback")

    def page(self):
        return int.from_bytes(self.read(PAGE, 1), "big")

    def navigate(self, page):
        self.write(PAGE, struct.pack(">H", page))

    def show(self, lines):
        for address, line in zip(LINES, lines, strict=True):
            value = line.encode("ascii").ljust(16, b"\0")
            if self.read(address, 8) != value:
                self.write(address, value)
        self.navigate(MEMO)


def load_cards(path):
    cards = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(cards, list) or not 1 <= len(cards) <= 99:
        raise ValueError("Supply between 1 and 99 cards.")
    for card in cards:
        for face in ("front", "back"):
            lines = card[face]
            if not isinstance(lines, list) or not 1 <= len(lines) <= 4:
                raise ValueError("Each face needs one to four lines.")
            if any(not isinstance(s, str) or len(s) > 8
                   or any(ord(c) < 32 or ord(c) > 126 for c in s) for s in lines):
                raise ValueError("Use up to eight printable ASCII characters per line.")
    return cards


def run(screen, cards):
    prior_page = screen.page()
    original = {addr: screen.read(addr, 8) for addr in LINES}
    print(f"Starting on native page {prior_page}.", flush=True)
    try:
        for number, card in enumerate(cards, 1):
            for face in ("front", "back"):
                content = card[face]
                action = "REVEAL" if face == "front" else ("FINISH" if number == len(cards) else "NEXT")
                lines = [f"{number:02}/{len(cards):02}", "", *content, *([""] * (4-len(content))), "TAP TO", action]
                screen.show(lines)
                print(f"Card {number}/{len(cards)}, {face}: {' '.join(content)}. Page 20 verified.", flush=True)
                while True:
                    time.sleep(0.15)
                    page = screen.page()
                    if page == HOME:
                        print("Observed page 20 -> Home.", flush=True)
                        break
                    if page != MEMO:
                        print(f"Left deck on page {page}.", flush=True)
                        return
    finally:
        # A session only borrows the first eight words in each native memo line.
        try:
            for address, value in original.items():
                if screen.read(address, 8) != value:
                    screen.write(address, value)
            if screen.page() in (HOME, MEMO):
                screen.navigate(prior_page)
        except (OSError, serial.SerialException) as exc:
            print(f"Could not restore the borrowed memo variables: {exc}", file=sys.stderr)
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cards", type=Path, nargs="?", default=DEFAULT_CARDS)
    args = parser.parse_args()
    cards = load_cards(args.cards)
    ports = [p.device for p in comports() if (p.vid, p.pid) == (0xEEEF, 0x268A)]
    if len(ports) != 1:
        parser.exit(1, f"Expected one wired L99 display, found {ports}.\n")
    port = serial.Serial(None, 115200, timeout=0.5, write_timeout=1)
    port.dtr = port.rts = False
    port.port = ports[0]
    with port:
        screen = Screen(port)
        if screen.read(0x004A, 4) != b"AULA L99":
            parser.exit(1, "The connected display did not identify as AULA L99.\n")
        run(screen, cards)


if __name__ == "__main__":
    try:
        main()
    except (OSError, serial.SerialException) as exc:
        sys.exit(f"Card session ended: {exc}")
