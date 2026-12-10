"""Render a Studio project and compile it into an L99 screen resource image."""
import base64
import hashlib
import io
import json
import os
import struct
import tempfile
import zipfile
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from build_layout import ART_OFFSET, DESTINATIONS, ICON_TABLE, PAGE_TABLE, STOCK_HASH, STOCK_SIZE, records, stock_image
from build_widgets import goto, record, sprite, text_line
from studio_model import (COMMAND, COOKIE, PAGE_NUMBERS, TEXT_WORDS, command_id,
                          local_page, project_signature, validate_project, value_address)


SCREEN = (320, 480)
RESOURCE_NAME = "UartTFT-II_Flash.bin"
BACKGROUND_TABLE = 0x5C008E
HOME_WALLPAPER = 0x04180000
PAGE_ART_BYTES = SCREEN[0] * SCREEN[1] * 2
FACTORY_MENU_PAGE = 29
FACTORY_BACK_ICON = 453
FACTORY_GRID_ICON = 454
PRESS_PAIRS = (*range(365,399,2), *range(436,450,2), *range(456,500,2),
               *range(22,30,2), *range(44,50,2), *range(255,259,2), *range(270,280,2),
               *range(290,300,2), *range(514,520,2), *range(541,549,2), *range(555,559,2))
FACTORY_BACK_ORIGIN = (24, 354)
FACTORY_BACK_SIZE = (272, 28)

# Fixed bitmap letters keep these short native navigation labels identical in
# both editions without adding an external font dependency to the browser.
_BACK_GLYPHS = {
    "A": (14,17,17,31,17,17,17), "B": (30,17,17,30,17,17,30),
    "C": (14,17,16,16,16,17,14), "K": (17,18,20,24,20,18,17),
    "H": (17,17,17,31,17,17,17), "O": (14,17,17,17,17,17,14),
    "M": (17,27,21,21,17,17,17), "E": (31,16,16,30,16,16,31),
    "P": (30,17,17,30,16,16,16), "G": (14,17,16,23,17,17,14),
    "2": (14,17,1,2,4,8,31), " ": (0,0,0,0,0,0,0),
}


@lru_cache(maxsize=96)
def _font(size, bold=False):
    for name in (("segoeuib.ttf", "DejaVuSans-Bold.ttf") if bold else
                 ("segoeui.ttf", "DejaVuSans.ttf")):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


@lru_cache(maxsize=1)
def _icons():
    path = Path(__file__).with_name("studio_web") / "icons.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _draw_icon(draw, name, x, y, size, color):
    for line in _icons()[name]:
        points = [(x+px*size/24, y+py*size/24) for px, py in line]
        draw.line(points, fill=color, width=max(1, round(size*1.8/24)), joint="curve")


def _image_data(uri):
    prefix = "data:image/png;base64,"
    if not isinstance(uri, str) or not uri.startswith(prefix) or len(uri)-len(prefix) > 2_796_204:
        raise ValueError("Choose a PNG image of 2 MiB or smaller.")
    try:
        raw = base64.b64decode(uri[len(prefix):], validate=True)
        with Image.open(io.BytesIO(raw), formats=["PNG"]) as img:
            if (len(raw) > 2*1024*1024 or img.width*img.height > 4_194_304
                    or img.is_animated):
                raise ValueError("Choose a still PNG of at most 4 megapixels and 2 MiB.")
            return img.convert("RGBA")
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError("The widget contains an unreadable PNG.") from exc


def _wrapped(draw, label, font, width):
    lines = []
    for paragraph in label.split("\n"):
        line = ""
        for word in paragraph.split():
            candidate = f"{line} {word}".lstrip()
            if line and draw.textlength(candidate, font=font) > width:
                lines.append(line)
                line = word
            else:
                line = candidate
        lines.append(line)
    return "\n".join(lines)


def _value_box(widget):
    x, y, w, h = (widget[key] for key in ("x", "y", "w", "h"))
    inset = min(8, max(0, (w-1)//2))
    if widget.get("textAlign") == "center" and not widget["label"].strip():
        bottom = y+(h-22)//2+21
    else:
        bottom = y+h-1-min(6, max(0, h-22))
    return x+inset, max(y, bottom-21), x+w-1-inset, bottom


def _render(page, values=None):
    canvas = Image.new("RGB", SCREEN, page["background"])
    for widget in page["widgets"]:
        x, y, w, h = (widget[key] for key in ("x", "y", "w", "h"))
        kind = widget["type"]
        color, ink = widget["color"], widget["textColor"]
        card = Image.new("RGBA", (w,h))
        pen = ImageDraw.Draw(card)
        label, size = widget["label"], widget["size"]
        font = _font(size, kind == "button")
        pen.rounded_rectangle((0,0,w-1,h-1), radius=min(12,w//2,h//2), fill=color)
        if kind == "image":
            if widget.get("image"):
                image = ImageOps.contain(_image_data(widget["image"]), (w,h), Image.Resampling.LANCZOS)
                card.alpha_composite(image, ((w-image.width)//2, (h-image.height)//2))
        elif kind == "button":
            middle_x, middle_y = w/2, h/2
            if widget.get("icon") and widget.get("textAlign") == "center":
                side = min(24, w-4, h-4)
                text_left = middle_x - pen.textlength(label, font=font)/2
                if side > 0 and (not label or text_left >= side+8):
                    icon_x = 4 if label else (w-side)/2
                    _draw_icon(pen, widget["icon"], icon_x, (h-side)/2, side, ink)
            elif widget.get("icon"):
                side = min(24, max(1, min(w,h)-4))
                if h >= 70:
                    icon_y = (h-side-(size+8))/2
                    _draw_icon(pen, widget["icon"], (w-side)/2, icon_y, side, ink)
                    middle_y = icon_y+side+8+size/2
                else:
                    label_width = pen.textlength(label, font=font)
                    start = (w-side-8-label_width)/2
                    _draw_icon(pen, widget["icon"], start, (h-side)/2, side, ink)
                    middle_x = start+side+8+label_width/2
            pen.text((middle_x,middle_y), label, font=font, fill=ink, anchor="mm")
        elif kind == "label":
            text = _wrapped(pen,label,font,max(1,w-16))
            pen.multiline_text((8,h//2), text, font=font, fill=ink, anchor="lm", spacing=2)
        elif kind == "value":
            centered = widget.get("textAlign") == "center"
            text_x, anchor = (w/2, "mt") if centered else (8, "lt")
            pen.text((text_x,5), label, font=font, fill=ink, anchor=anchor)
            if values is not None:
                left, top, _, _ = _value_box(widget)
                value = str(values.get(widget["id"], "—"))
                pen.text((w/2 if centered else left-x, top-y), value, font=_font(20), fill="white", anchor=anchor)
        canvas.paste(card, (x,y), card)
    return canvas


def render_page(project, page_id, values=None):
    """Render the editable page at its physical resolution for a desktop preview."""
    normal = validate_project(project)
    for page in normal["pages"]:
        if page["id"] == page_id:
            return _render(page, {} if values is None else values)
    raise ValueError("Unknown page.")


def _touch_regions(widgets):
    """Merge scan bands into disjoint rectangles. The last button wins an overlap."""
    active = [(i, w) for i,w in enumerate(widgets)
              if w.get("action", {}).get("type", "none") != "none"]
    ys = sorted({0,SCREEN[1]} | {n for _,w in active for n in (w["y"],w["y"]+w["h"])})
    result = []
    previous = {}
    for y, bottom in zip(ys, ys[1:]):
        row = [(i,w["x"],w["x"]+w["w"]) for i,w in active if w["y"] <= y < w["y"]+w["h"]]
        xs = sorted({0,SCREEN[0]} | {n for _,a,b in row for n in (a,b)})
        runs = []
        for x, right in zip(xs, xs[1:]):
            index = next((i for i,a,b in reversed(row) if a <= x < b), None)
            if runs and runs[-1][0] == index:
                runs[-1][2] = right
            else:
                runs.append([index,x,right])
        current = {}
        for index,x,right in runs:
            key = (index,x,right)
            if key in previous:
                previous[key][4] = bottom
                current[key] = previous[key]
            else:
                region = [index,x,y,right,bottom]
                result.append(region)
                current[key] = region
        previous = current
    return result


def _tap(rect, destination, cmd, sig):
    words = (*rect, 0xffff, 0xffff, destination, COMMAND, cmd,
             COMMAND+1, COOKIE if cmd else 0, COMMAND+2, sig[0], COMMAND+3, sig[1])
    return struct.pack("<HB23H",0x800b,46,*words,*([0xffff]*(23-len(words))))


def _page_records(page_index, page, page_numbers, signature):
    # Home uses the wallpaper selected by the controller. Ordinary pages
    # paint their own background before any dynamic display records.
    display = bytearray(sprite(450)) if page_index == 0 else bytearray()
    for i, widget in enumerate(page["widgets"]):
        if widget["type"] == "value":
            display.extend(text_line(value_address(page_index,i), TEXT_WORDS,
                                     _value_box(widget), 20,20,3,
                                     alignment=int(widget.get("textAlign") == "center")))
    touches = bytearray()
    local_only = local_page(page)
    regions = _touch_regions(page["widgets"])
    active = any(region[0] is not None for region in regions)
    # Entry into a secondary page stamps the project signature. Blank space
    # there needs no mailbox handler and must not clear a pending button tap.
    for index,x,y,right,bottom in sorted(regions, key=lambda region: region[0] is None):
        if index is None and (local_only or (page_index and active)):
            continue
        rect = (x,y,right-1,bottom-1)
        action = page["widgets"][index]["action"] if index is not None else {"type":"none"}
        kind = action["type"]
        if kind == "native":
            target = action["target"]
            if target == "factory-menu":
                touches.extend(_tap(rect, FACTORY_MENU_PAGE, 0, signature))
            elif target == "gif":
                touches.extend(struct.pack("<HB8H",0xc001,16,*rect,0x60,0xffff,0xffff,0xffff))
            else:
                touches.extend(goto(rect, DESTINATIONS[target]))
        elif kind == "page":
            target = page_numbers[action["target"]]
            # Return to Home using the stock navigation control on secondary pages.
            # Entry to a secondary page also seeds the signature for its live fields.
            touches.extend(goto(rect, target) if page_index and target == PAGE_NUMBERS[0]
                           else _tap(rect, target, 0, signature))
        else:
            cmd = command_id(page_index,index) if index is not None else 0
            touches.extend(_tap(rect, 0xffff, cmd, signature))
    if len(touches) > 65_535:
        raise ValueError(f'The touch areas on "{page["name"]}" are too complex. Reduce overlapping buttons.')
    return display, touches


def _button_feedback(touches, slots, add_icon, pixels, live_boxes):
    """The LCD paints touch sprites opaquely. Use the actual page face for both states."""
    controls = bytearray()
    for offset, (kind, length) in records(touches, 0, len(touches), "<HB"):
        control = bytearray(touches[offset:offset+3+length])
        x, y, right, bottom = struct.unpack_from("<4H", control, 3)
        if kind == 0x800b:
            destination, _, command = struct.unpack_from("<3H", control, 15)
            if destination == 0xffff and command == 0:
                controls.extend(control)
                continue
        # Keep the original full hit area, with a sprite-free continuation over
        # native text. A release must never paint a static copy over a live value.
        text_y = min((max(y, top) for left, top, edge, base in live_boxes
                      if left <= right and x <= edge and top <= bottom and y <= base), default=bottom+1)
        slot = next(slots, None) if text_y > y else None
        if slot is None:
            controls.extend(control)
            continue
        face = pixels.crop((x,y,right+1,text_y))
        add_icon(slot, face.size, face.tobytes())
        ImageDraw.Draw(face).rectangle((0,0,face.width-1,face.height-1), outline=0xffe9,
                                      width=min(3,(min(face.size)+1)//2))
        add_icon(slot+1, face.size, face.tobytes())
        pressed = bytearray(control)
        struct.pack_into("<H", pressed, 9, text_y-1)
        struct.pack_into("<2H", pressed, 11 if kind==0x800b else 13, slot, slot+1)
        controls.extend(pressed)
        if text_y <= bottom:
            struct.pack_into("<H", control, 5, text_y)
            controls.extend(control)
    if len(controls) > 65535:
        # Preserve every action even if fragments of overlapping widgets fill the table.
        return touches
    return controls


def _factory_return(sources, signature):
    """Group each originating page's buttons into a single native return target."""
    x, y = FACTORY_BACK_ORIGIN
    w, h = FACTORY_BACK_SIZE
    strip = Image.new("I;16", (w, h), 0)
    draw = ImageDraw.Draw(strip)
    touch = bytearray()
    if len(sources) == 1:
        buttons = [(0, w, "BACK", sources[0])]
    else:
        buttons = [(0, 132, "HOME", sources[0]), (140, 132, "PAGE 2", sources[1])]
    for left, width, label, destination in buttons:
        right = left + width - 1
        draw.rectangle((left, 0, right, h-1), fill=0xf234, outline=0xf579)
        tx = left + (width - (6*len(label)-1)*3)//2
        for ch in label:
            for row, mask in enumerate(_BACK_GLYPHS[ch]):
                for column in range(5):
                    if mask & (16 >> column):
                        gx, gy = tx+3*column, 3+3*row
                        draw.rectangle((gx,gy,gx+2,gy+2), fill=0xffff)
            tx += 18
        touch.extend(_tap((x+left, y, x+right, y+h-1), destination, 0, signature))
    return strip.tobytes(), touch


def _rgb565_pixels(argb4444, reduced=False):
    colors = []
    for index in range(4096):
        r, g, b = index >> 8, (index >> 4) & 15, index & 15
        if reduced:
            r, g, b = r >> 1, g >> 1, b >> 2
            r, g, b = (r << 2) | (r >> 1), (g << 3) | g, (b << 3) | (b << 1) | (b >> 1)
        else:
            r, g, b = (r << 1) | (r >> 3), (g << 2) | (g >> 2), (b << 1) | (b >> 3)
        colors.append((r << 11) | (g << 5) | b)
    return [colors[word & 0xfff] for word, in struct.iter_unpack("<H", argb4444)]


def _encode_lt(words):
    """Encode the panel's paletted background. None means more than 255 chunks."""
    descriptors, bodies = bytearray(), bytearray()
    start = count = 0
    while start < len(words):
        if count == 255:
            return None
        palette, indices = {}, bytearray()
        cursor = start
        while cursor < len(words):
            color = words[cursor]
            if color not in palette:
                if len(palette) == 256:
                    break
                palette[color] = len(palette)
            indices.append(palette[color])
            cursor += 1
        runs = bytearray()
        i = 0
        while i < len(indices):
            end = i + 1
            limit = min(i + 256, len(indices))
            while end < limit and indices[end] == indices[i]:
                end += 1
            runs.extend((end - i - 1, indices[i]))
            i = end
        compressed = len(runs) <= len(indices)
        payload = runs if compressed else indices
        descriptors.extend(struct.pack("<I", (int(compressed) << 24) | len(payload)))
        descriptors.extend(struct.pack("<256H", *palette, *([0] * (256 - len(palette)))))
        bodies.extend(payload)
        start = cursor
        count += 1
    total = 12 + len(descriptors) + len(bodies)
    return struct.pack("<2sHHBBI", b"LT", *SCREEN, count, 3, total) + descriptors + bodies


def _background(art):
    # A detailed photograph can need more palettes than LT's one-byte count.
    # RGB332 guarantees a single 256-colour palette in that case.
    encoded = _encode_lt(_rgb565_pixels(art))
    if encoded is None:
        encoded = _encode_lt(_rgb565_pixels(art, reduced=True))
    if encoded is None or len(encoded) > PAGE_ART_BYTES:
        raise ValueError("The page background exceeds its LT allocation.")
    return encoded


def _set_home_wallpaper(image, art):
    from touch_cards import crc16
    words = _rgb565_pixels(art)
    payload = struct.pack(f"<{len(words)}H", *words)
    header = struct.pack("<IHHBH", len(payload), *SCREEN, 0, crc16(payload))
    end = HOME_WALLPAPER + len(header) + len(payload)
    if any(memoryview(image)[HOME_WALLPAPER:end]):
        raise ValueError("The factory Home repaint slot is occupied.")
    image[HOME_WALLPAPER:end] = header + payload


def _isolate_factory_grid(image, transparent_pixel, factory_menu):
    # The panel can paint icon zero at (0, 0) over a custom page. Keep the
    # original language-specific art for the screens that deliberately draw it.
    for bank in range(2):
        default = ICON_TABLE + 12 * 569 * bank
        grid = default + 12 * FACTORY_GRID_ICON
        if struct.unpack_from("<HHI", image, grid+4) != (0, 0, 0xff000000):
            raise ValueError("The reserved factory grid icon is occupied.")
        image[grid:grid+12] = image[default:default+12]
        struct.pack_into("<IHHI", image, default, transparent_pixel, 1, 1, 0x02000002)

    # The two factory timer pages reuse the menu art. A separate Factory menu
    # is a copy of the original Home display list with its own return button.
    menu_record = record(3, struct.pack("<7H", 7, 19, 80, 0, 0xffff, 0, 0))
    references = [(2, 19), (3, 19)]
    if factory_menu:
        references.append((FACTORY_MENU_PAGE, 14))
    for page, offset in references:
        display, length = struct.unpack_from("<IH", image, PAGE_TABLE + 12*page)
        start = display + offset
        if offset + len(menu_record) > length or image[start:start+len(menu_record)] != menu_record:
            raise ValueError("Unexpected factory grid display record.")
        struct.pack_into("<H", image, start+11, FACTORY_GRID_ICON)


def read_factory_image(path):
    """Accept the verified raw image or AULA's small, bounded reset archive."""
    path = Path(path)
    n = path.stat().st_size
    if n == STOCK_SIZE:
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != STOCK_HASH:
            raise ValueError("The input BIN differs from the supported AULA factory resource.")
        return data
    if n > 64*1024*1024 or not zipfile.is_zipfile(path):
        raise ValueError("Choose the AULA May 2026 L99 reset ZIP or its original screen resource BIN.")
    # Bound the central directory before ZipFile constructs its member list.
    with path.open("rb") as stream:
        stream.seek(max(0,n-65557))
        tail = stream.read()
    end = tail.rfind(b"PK\x05\x06")
    if end < 0 or len(tail)-end < 22:
        raise ValueError("Invalid factory ZIP directory.")
    _, disk, start, count, total, size, _, comment = struct.unpack_from("<4s4H2IH", tail, end)
    if (disk or start or count != total or total > 64 or size > 131072
            or end+22+comment != len(tail)):
        raise ValueError("Unexpected factory ZIP directory.")
    with zipfile.ZipFile(path) as archive:
        if sum(f.file_size for f in archive.infolist()) > 256*1024*1024:
            raise ValueError("Unexpected factory ZIP size.")
    return stock_image(path)


def compile_project(project, stock_path, out_dir):
    """Build the verified resource layout offline, atomically replacing the output BIN."""
    project = validate_project(project)
    out_dir = Path(out_dir)
    target = out_dir / RESOURCE_NAME
    if target.resolve() == Path(stock_path).resolve():
        raise ValueError("Choose a separate output folder to preserve the factory image.")
    image = bytearray(read_factory_image(stock_path))
    cursor = struct.unpack_from("<I", image, 0x174)[0]
    if cursor != ART_OFFSET:
        raise ValueError("Unexpected factory image data boundary.")

    def append(data):
        nonlocal cursor
        start = (cursor+3) & ~3
        end = start+len(data)
        if end > 0x4000000 or any(memoryview(image)[start:end]):
            raise ValueError("The new resources exceed the empty factory allocation.")
        image[start:end] = data
        cursor = end
        return start

    def add_icon(slot, size, pixels):
        position = append(pixels)
        for bank in range(2):
            descriptor = ICON_TABLE + 12 * (569*bank + slot)
            if image[descriptor+4:descriptor+12] != bytes.fromhex("00 00 00 00 00 00 00 ff"):
                raise ValueError("The selected stock artwork slot is occupied.")
            struct.pack_into("<IHHI", image, descriptor, position, *size, (2<<24) | len(pixels))

    def add_background(page, background):
        descriptor = BACKGROUND_TABLE + 12*page
        if struct.unpack_from("<HHI", image, descriptor+4) != (*SCREEN, 0x10000000):
            raise ValueError("The selected native page background is occupied.")
        # A fixed reservation keeps native record addresses independent of compression.
        position = append(background.ljust(PAGE_ART_BYTES, b"\0"))
        struct.pack_into("<IHHI", image, descriptor, position, *SCREEN, (3<<24) | len(background))

    pages = project["pages"]
    numbers = {p["id"]: PAGE_NUMBERS[i] for i,p in enumerate(pages)}
    factory_sources = [numbers[p["id"]] for p in pages
                       if any(w.get("action") == {"type":"native", "target":"factory-menu"} for w in p["widgets"])]
    if factory_sources:
        # Save the original when page 1 still points to AULA's own records.
        d, dn, t, tn = struct.unpack_from("<IHIH", image, PAGE_TABLE+12)
        factory_display = image[d:d+dn]
        factory_touch = image[t:t+tn]
    signature = project_signature(project)
    press_slots = iter(PRESS_PAIRS)
    for i,page in enumerate(pages):
        entry = PAGE_TABLE + 12*PAGE_NUMBERS[i]
        if i and struct.unpack_from("<IHIH",image,entry)[1::2] != (0,0):
            raise ValueError("The selected custom page slot is occupied.")
        art = _render(page)
        r,g,b = (band.point(lambda v:v>>4) for band in art.split())
        # Native format is little-endian ARGB4444. BG form the low byte, AR the high byte.
        low = bytes((gv<<4)|bv for gv,bv in zip(g.tobytes(),b.tobytes()))
        high = bytes(0xf0|rv for rv in r.tobytes())
        pixels = bytearray(2*len(low))
        pixels[0::2],pixels[1::2] = low,high
        if i == 0:
            add_icon(450, SCREEN, pixels)
            if any(w["type"] == "value" for w in page["widgets"]):
                # Native fields on Home restore their pixels from the wallpaper slot.
                _set_home_wallpaper(image, pixels)
        else:
            add_background(PAGE_NUMBERS[i], _background(pixels))
        display, touch = _page_records(i,page,numbers,signature)
        face = Image.frombytes("I;16", SCREEN, pixels)
        boxes = [_value_box(w) for w in page["widgets"] if w["type"] == "value"]
        touch = _button_feedback(touch, press_slots, add_icon, face, boxes)
        struct.pack_into("<IHIH",image,entry,append(display),len(display),append(touch),len(touch))
    if factory_sources:
        entry = PAGE_TABLE + 12*FACTORY_MENU_PAGE
        if struct.unpack_from("<IHIH", image, entry)[1::2] != (0,0):
            raise ValueError("The factory menu needs a free display page.")
        add_background(FACTORY_MENU_PAGE, _background(bytes(PAGE_ART_BYTES)))
        strip, return_touch = _factory_return(factory_sources, signature)
        add_icon(FACTORY_BACK_ICON, FACTORY_BACK_SIZE, strip)
        factory_display.extend(record(3, struct.pack("<7H", 7, *FACTORY_BACK_ORIGIN, FACTORY_BACK_ICON, 0xffff, 0, 0)))
        factory_touch.extend(return_touch)
        struct.pack_into("<IHIH", image, entry, append(factory_display), len(factory_display),
                         append(factory_touch), len(factory_touch))
    if len(pages) > 1 or factory_sources:
        _isolate_factory_grid(image, append(b"\x00\x00"), bool(factory_sources))
    struct.pack_into("<I",image,0x174,cursor)
    out_dir.mkdir(parents=True,exist_ok=True)
    tmp_name = None
    try:
        with tempfile.NamedTemporaryFile(dir=out_dir, prefix=".l99-", suffix=".partial", delete=False) as tmp:
            tmp_name = tmp.name
            tmp.write(image)
        digest = hashlib.sha256(image).hexdigest()
        os.replace(tmp_name,target)
    finally:
        if tmp_name is not None:
            Path(tmp_name).unlink(missing_ok=True)
    return {"filename":RESOURCE_NAME,"sha256":digest,"size":len(image),"pages":len(pages)}
