"""Decode both compilers' outputs independently. Only raster-dependent bytes may differ."""
from array import array
from hashlib import sha256
import struct


SCREEN = (320, 480)
PIXELS = 320 * 480
RESERVATION = 2 * PIXELS
ICON_TABLE = 0x622A84
BACKGROUND_TABLE = 0x5C008E
PAGE_TABLE = 0x21DD0
WALLPAPER = 0x04180000


def rgb565(rgb444):
    r, g, b = (rgb444 >> 8) & 15, (rgb444 >> 4) & 15, rgb444 & 15
    return ((r * 2 + (r >> 3)) << 11) | ((g * 4 + (g >> 2)) << 5) | (b * 2 + (b >> 3))


def crc16(data):
    value = 0xffff
    for b in data:
        value ^= b
        for _ in range(8):
            value = (value >> 1) ^ (0xa001 if value & 1 else 0)
    return value


def decode_background(data, pos, length):
    magic, w, h, chunks, kind, total = struct.unpack_from("<2sHHBBI", data, pos)
    assert (magic, w, h, kind, total) == (b"LT", *SCREEN, 3, length)
    assert chunks > 0 and 12 + chunks * 516 < length <= RESERVATION
    table = pos + 12
    ptr = table + 516 * chunks
    end = pos + length
    words = array("H")
    for i in range(chunks):
        chunk = table + 516 * i
        descriptor, = struct.unpack_from("<I", data, chunk)
        size, encoding = descriptor & 0xffffff, descriptor >> 24
        assert encoding in (0, 1) and size and ptr + size <= end
        palette = struct.unpack_from("<256H", data, chunk + 4)
        indices = data[ptr:ptr+size]
        ptr += size
        if encoding == 0:
            assert len(words) + size <= PIXELS
            words.extend(palette[idx] for idx in indices)
        else:
            assert size % 2 == 0
            for run, idx in struct.iter_unpack("BB", indices):
                assert len(words) + run + 1 <= PIXELS
                words.extend([palette[idx]] * (run + 1))
    assert ptr == end and len(words) == PIXELS
    assert not any(data[end:pos + RESERVATION]), "Unexpected data in LT's reserved padding"
    return words


def read_art(image, project, samples):
    """Return ranges validated as art, sorted later by their positions in the image."""
    data = memoryview(image)
    ranges = []
    for i, page in enumerate(project["pages"]):
        number = (1, 24, 29)[i]
        live = [w for w in page["widgets"] if w["type"] == "value"]
        display, length, touch, touch_length = struct.unpack_from("<IHIH", data, PAGE_TABLE + number * 12)
        end = display + length
        kinds = []
        while display < end:
            kind, _, size = struct.unpack_from("<HHB", data, display)
            kinds.append(kind)
            display += 5 + size
        assert display == end and kinds == ([3] if i == 0 else []) + [1] * len(live)
        if i == 0:
            descriptors = [struct.unpack_from("<IHHI", data, ICON_TABLE + (450 + 569 * bank) * 12)
                           for bank in range(2)]
            pos, w, h, flags = descriptors[0]
            assert descriptors[0] == descriptors[1]
            assert (w, h, flags) == (*SCREEN, (2 << 24) | RESERVATION)
            assert 0xA355EC <= pos <= 0x04000000 - RESERVATION
            words = array("H", (v for v, in struct.iter_unpack("<H", data[pos:pos + RESERVATION])))
            assert len(words) == PIXELS and all(v >> 12 == 15 for v in words)
            ranges.append((pos, pos + RESERVATION))
            if live:
                size, width, height, fmt, checksum = struct.unpack_from("<IHHBH", data, WALLPAPER)
                assert (size, width, height, fmt) == (RESERVATION, *SCREEN, 0)
                payload = data[WALLPAPER + 11:WALLPAPER + 11 + size]
                assert crc16(payload) == checksum, "Home wallpaper CRC mismatch"
                assert all(rgb565(a) == b for a, (b,) in zip(words, struct.iter_unpack("<H", payload), strict=True)), \
                    "Home and repaint wallpaper have different pixels"
                ranges.append((WALLPAPER + 9, WALLPAPER + 11 + size))
            else:
                assert not any(data[WALLPAPER:WALLPAPER + 11 + RESERVATION])
        else:
            descriptor = BACKGROUND_TABLE + 12 * number
            pos, w, h, flags = struct.unpack_from("<IHHI", data, descriptor)
            assert (w, h, flags >> 24) == (*SCREEN, 3)
            assert 0xA355EC <= pos <= 0x04000000 - RESERVATION
            length = flags & 0xffffff
            words = decode_background(data, pos, length)
            # Preserve pointer, dimensions, format, LT magic and mode in the byte comparison.
            ranges.extend([(descriptor + 8, descriptor + 11), (pos + 6, pos + 7),
                           (pos + 8, pos + 12), (pos + 12, pos + length)])
        end_touch = touch+touch_length
        while touch < end_touch:
            kind, length = struct.unpack_from("<HB",data,touch)
            left,top,right,bottom = struct.unpack_from("<4H",data,touch+3)
            idle,pressed = struct.unpack_from("<2H",data,touch+(11 if kind==0x800b else 13))
            touch += length+3
            if idle == 0xffff:
                assert pressed == 0xffff
                continue
            assert pressed == idle+1
            faces = []
            for slot in (idle,pressed):
                descriptor = ICON_TABLE+slot*12
                assert data[descriptor:descriptor+12] == data[descriptor+569*12:descriptor+570*12]
                pos,w,h,flags = struct.unpack_from("<IHHI",data,descriptor)
                assert (w,h,flags)==(right-left+1,bottom-top+1,0x02000000+2*w*h)
                faces.append(data[pos:pos+2*w*h].cast("H"))
                ranges.append((pos,pos+2*w*h))
            border = min(3,(min(w,h)+1)//2)
            for y in range(h):
                for x in range(w):
                    p = y*w+x
                    assert faces[0][p]>>12 == 15
                    if i==0:
                        assert faces[0][p]==words[(top+y)*320+left+x]
                    assert faces[1][p]==(0xffe9 if min(x,y,w-1-x,h-1-y)<border else faces[0][p])
        assert touch == end_touch
        for pi, x, y, color in samples:
            if pi == i:
                rgb = int(color.lstrip("#"), 16)
                packed = ((rgb >> 12) & 0xf00) | ((rgb >> 8) & 0xf0) | ((rgb >> 4) & 15)
                expected = (0xf000 | packed) if i == 0 else rgb565(packed)
                assert words[y*320+x] == expected, f"Unexpected artwork color on page {i + 1} at {x},{y}"
    return sorted(ranges)


def compare_resources(desktop, web, project, samples):
    assert len(desktop) == len(web) == 127_599_044
    left, right = read_art(desktop, project, samples), read_art(web, project, samples)
    start = 0
    for (a, b), (c, d) in zip(left, right, strict=True):
        assert a == c and start <= a, "Compilers disagree on the reserved artwork positions"
        assert sha256(memoryview(desktop)[start:a]).digest() == sha256(memoryview(web)[start:a]).digest(), \
            f"Non-art bytes differ in [{start:#x},{a:#x})"
        # The shorter LT's trailing bytes through max(b,d) were independently verified as zero.
        start = max(b, d)
    assert sha256(memoryview(desktop)[start:]).digest() == sha256(memoryview(web)[start:]).digest(), \
        f"Non-art bytes differ from {start:#x} to the end of the image"
