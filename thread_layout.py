"""Native layout and RAM fields shared by the Codex dashboard and its builder."""
import unicodedata

PAGE, SIGNATURE = 29, 0xCD29
OPEN, PREVIOUS, NEXT, LEAVE = 8, 9, 10, 11
ROWS, WORDS = 4, 20
BASE, FOOTER = 0x0800, 0x08C0
BACKGROUND, BADGE = 452, 461
STATES = ("", "Working", "Thinking", "Done", "Stalled", "Possibly stalled",
          "Awaiting input", "Awaiting approval", "Interrupted", "Error", "Paused",
          "Idle", "Unknown", "Offline")
COLORS = ("#10161F", "#234966", "#403659", "#254A3C", "#673C36", "#604E30",
          "#60522C", "#60522C", "#484048", "#673C36", "#414250", "#37414C",
          "#37414C", "#673C36")
# ASCII advances from stock 20-pixel font 3. Chinese glyphs use the full cell.
ADVANCES = bytes.fromhex("0604060a09110d030505080a0506030809090a0a0b0a090a090903050a0a0a08120d0a0c0b09090c0b03090c090d0b0d0a0e0b0a0c0b0c110c0c0b050705090b050909090a09080b0904060a040f090a090a070908090b100a0b090502050a")


def row_address(index):
    return BASE + index*(2*WORDS+1)


def title_lines(title, short_id):
    title = "".join(ch if ch.isprintable() else " " for ch in title)
    title = " ".join(unicodedata.normalize("NFKC", title).split())
    title = title.encode("gb2312", "replace").decode("gb2312")
    lines = []
    for row in range(2):
        width = size = count = 0
        for ch in title:
            advance = ADVANCES[ord(ch)-32] if 32 <= ord(ch) <= 126 else 20
            nbytes = len(ch.encode("gb2312"))
            if width+advance > 284 or size+nbytes > WORDS*2-2:
                break
            width += advance
            size += nbytes
            count += 1
        if 0 < count < len(title) and row == 0:
            space = title.rfind(" ", 0, count+1)
            if space > count//2:
                count = space
        line, title = title[:count], title[count:].lstrip()
        if row == 1 and title:
            # The suffix also distinguishes long titles sharing a prefix.
            suffix = "..." + short_id[-4:]
            suffix_width = sum(ADVANCES[ord(ch)-32] for ch in suffix)
            while line and (width+suffix_width > 284 or size+len(suffix) > WORDS*2-2):
                ch = line[-1]
                width -= ADVANCES[ord(ch)-32] if 32 <= ord(ch) <= 126 else 20
                size -= len(ch.encode("gb2312"))
                line = line[:-1]
            line = line.rstrip() + suffix
        lines.append(line.encode("gb2312").ljust(WORDS*2, b"\0"))
    return b"".join(lines)
