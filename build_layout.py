"""Build a native L99 Home layout from the official resource image, completely offline."""
import argparse
import hashlib
import json
import struct
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


STOCK_HASH = "4cb3fa5c77eea973a2b62ca61873f071692694f4c9a1832507fe2c8c9ba582b4"
STOCK_SIZE = 127_599_044
ART_SIZE = (288, 320)
ORIGIN = (16, 48)
PAGE_TABLE = 0x21DD0
ICON_TABLE = 0x622A84
FREE_ICON = 450
ART_OFFSET = 0xA355EC
DESTINATIONS = {
    "settings": 4, "display": 16, "lighting": 17, "music": 18, "stats": 19,
    "memo": 20, "keypad": 21, "calculator": 22, "touchpad": 23, "gif": 0xFFFF,
}


def stock_image(path):
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            containers = [i for i in archive.infolist() if i.file_size == 194_946_048]
            if len(containers) != 1:
                raise ValueError("Expected the AULA May 2026 reset archive.")
            with archive.open(containers[0]) as updater:
                updater.seek(0x03FDD1B4)
                blob = updater.read(STOCK_SIZE)
    else:
        blob = path.read_bytes()
    if hashlib.sha256(blob).hexdigest() != STOCK_HASH:
        raise ValueError("Unsupported stock resource image. Its SHA-256 differs from the verified layout.")
    return blob


def draw_art(config, layout_dir):
    buttons = config["buttons"]
    if len(buttons) != 10:
        raise ValueError("The normal Home page has ten programmable tile records.")
    canvas = Image.new("RGBA", ART_SIZE, (0, 0, 0, 255))
    draw = ImageDraw.Draw(canvas)
    rects = []
    for button in buttons:
        x, y, right, bottom = button["rect"]
        if not (0 <= x < right <= ART_SIZE[0] and 0 <= y < bottom <= ART_SIZE[1]):
            raise ValueError(f"Outside artwork: {button}")
        if any(x < r and right > l and y < b and bottom > t for l, t, r, b in rects):
            raise ValueError(f"Overlapping touch targets: {button}")
        if button["action"] not in DESTINATIONS:
            raise ValueError(f"Unknown screen action: {button['action']}")
        rects.append((x, y, right, bottom))
        if "artwork" in config:
            continue
        color = button["color"]
        label = button["label"]
        wide = right-x > 230
        size = 32 if wide else (22 if right-x >= 120 else 15)
        try:
            font = ImageFont.truetype("segoeuisl.ttf" if wide else "segoeuib.ttf", size)
        except OSError:
            font = ImageFont.load_default(size=size)
        ink = "#122119" if wide else "#F5FAFA"
        if draw.textlength(label, font=font) > right-x-10:
            raise ValueError(f"Label does not fit: {label}")
        draw.rounded_rectangle((x,y,right-1,bottom-1), radius=11, fill=color)
        if wide:
            draw.text((x+16, (y+bottom)//2), label, font=font, fill=ink, anchor="lm")
            cx, cy = right-31, (y+bottom)//2
            draw.line([(cx-7,cy-8),(cx+1,cy),(cx-7,cy+8)], fill=ink, width=3)
        else:
            draw.text(((x+right)//2, (y+bottom)//2), label, font=font, fill=ink, anchor="mm")
    if "artwork" in config:
        with Image.open(layout_dir / config["artwork"]) as supplied:
            if supplied.size != ART_SIZE:
                raise ValueError(f"Custom artwork must be {ART_SIZE[0]} x {ART_SIZE[1]} pixels.")
            return supplied.convert("RGBA")
    return canvas


def records(data, offset, length, header):
    end = offset + length
    while offset < end:
        fields = struct.unpack_from(header, data, offset)
        yield offset, fields
        offset += struct.calcsize(header) + (fields[-1] & 0x7F)
    if offset != end:
        raise ValueError("Widget record boundary mismatch.")


def compile_layout(stock, buttons, art):
    output = bytearray(stock)
    pixels = bytearray()
    for r, g, b, a in art.convert("RGBA").get_flattened_data():
        word = (a >> 4) << 12 | (r >> 4) << 8 | (g >> 4) << 4 | b >> 4
        pixels.extend(struct.pack("<H", word))
    end = ART_OFFSET + len(pixels)
    if struct.unpack_from("<I", stock, 0x174)[0] != ART_OFFSET or any(stock[ART_OFFSET:end]):
        raise ValueError("The stock project does not have the expected unused art area.")
    output[ART_OFFSET:end] = pixels
    struct.pack_into("<I", output, 0x174, end)
    for bank in range(2):
        descriptor = ICON_TABLE + 12*(bank*569 + FREE_ICON)
        if stock[descriptor+4:descriptor+12] != bytes.fromhex("00 00 00 00 00 00 00 FF"):
            raise ValueError("The selected stock icon slot is occupied.")
        struct.pack_into("<IHHI", output, descriptor, ART_OFFSET, *ART_SIZE, (2 << 24) | len(pixels))

    display, dlen, touch, tlen = struct.unpack_from("<IHIH", stock, PAGE_TABLE+12)
    sprites = [pos+5 for pos, (kind, _, size) in records(stock, display, dlen, "<HHB")
               if kind == 3 and size == 14 and struct.unpack_from("<4H", stock, pos+5) == (7,19,80,0)]
    if len(sprites) != 1:
        raise ValueError("Cannot locate Home's original icon grid.")
    struct.pack_into("<3H", output, sprites[0]+2, *ORIGIN, FREE_ICON)
    zones = [pos for pos, (kind, size) in records(stock, touch, tlen, "<HB")
             if size == 16 and (kind == 0x8001 or struct.unpack_from("<H", stock, pos+11)[0] == 0x60)]
    if len(zones) != len(buttons):
        raise ValueError("Unexpected number of native Home actions.")
    for pos, button in zip(zones, buttons, strict=True):
        x, y, right, bottom = button["rect"]
        destination = DESTINATIONS[button["action"]]
        gif = button["action"] == "gif"
        struct.pack_into("<HB8H", output, pos, 0xC001 if gif else 0x8001, 16,
                         ORIGIN[0]+x, ORIGIN[1]+y, ORIGIN[0]+right-1, ORIGIN[1]+bottom-1,
                         0x60 if gif else 0x20, 0xFFFF, 0xFFFF, destination)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock", type=Path, help="AULA factory ZIP or its stock UartTFT-II_Flash.bin")
    parser.add_argument("--layout", type=Path, default=Path(__file__).with_name("desk_layout.json"))
    parser.add_argument("--out", type=Path, required=True, help="directory for the resource file and preview")
    args = parser.parse_args()
    config = json.loads(args.layout.read_text(encoding="utf-8"))
    art = draw_art(config, args.layout.parent)
    output = compile_layout(stock_image(args.stock), config["buttons"], art)
    args.out.mkdir(parents=True, exist_ok=True)
    dest = args.out / "UartTFT-II_Flash.bin"
    if dest.resolve() == args.stock.resolve():
        raise ValueError("Choose a different destination from the stock input.")
    temporary = dest.with_suffix(".partial")
    with temporary.open("xb") as stream:
        stream.write(output)
    temporary.replace(dest)
    art.save(args.out / "home-buttons.png")
    print(f"{dest}   SHA-256 {hashlib.sha256(output).hexdigest()}")


if __name__ == "__main__":
    main()
