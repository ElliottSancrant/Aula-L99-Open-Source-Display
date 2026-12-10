"""Shared video catalog, layout and RAM addresses for the L99 widgets."""
import struct


LIBRARY, PLAYER = 24, 29
COMMAND, COOKIE, STATUS = 0x0600, 0x4C39, 0x0610
CONTROL_MODE, NATIVE_PAGES = COMMAND+2, 0x5032
NOTEPAD, BUNNY, SINTEL, TOGGLE = 1, 2, 3, 4
OPEN_LIBRARY = 5
PAUSE_TO_LIBRARY, RESUME_TO_PLAYER = 6, 7
VBASE, COLS, ROWS = 0x0800, 40, 26
# Each row contains 40 two-byte glyphs, a terminator, and a delivery counter.
STRIDE = COLS + 2
PLAYER_TOP = 96
VIDEO_FONT = 4
VIDEOS = (("Big Buck Bunny", "YE7VzlLtp-4"), ("Sintel", "eRsGyueVLvQ"))


def glyph_index(a, b, c, d):
    return (a << 9) | (b << 6) | (c << 3) | d


def encode_frame(image):
    from PIL import Image
    small = image.convert("L").resize((2*COLS, 2*ROWS), Image.Resampling.BOX)
    shades = small.point([round(value * 7 / 255) for value in range(256)]).tobytes()
    width = 2*COLS
    rows = []
    for y in range(0, 2*ROWS, 2):
        line = bytearray()
        for x in range(0, width, 2):
            i = y*width + x
            g = glyph_index(shades[i], shades[i+1], shades[i+width], shades[i+width+1])
            line.extend((0xA1 + g//94, 0xA1 + g%94))
        rows.append(bytes(line))
    return rows


def serial_write(screen, address, data):
    # Only the mailbox, status and the new player page's frame rows are writable.
    offset = address-VBASE
    whole_rows = (offset >= 0 and offset % STRIDE == 0 and len(data) in (2*STRIDE, 4*STRIDE)
                  and offset+len(data)//2 <= ROWS*STRIDE)
    allowed = ((address == COMMAND and data == bytes(4)) or
               (address == STATUS and len(data) == 16) or
               whole_rows)
    if not allowed:
        raise ValueError("Write outside widget memory.")
    screen.send(struct.pack(">BH", 0x10, address) + data)
