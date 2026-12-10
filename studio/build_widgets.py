"""Add a PC launcher and a RAM-driven video page to the proven native Home image."""
import argparse
import hashlib
import json
import struct
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from build_layout import ICON_TABLE, ORIGIN, PAGE_TABLE, draw_art, records
from widget_protocol import (BUNNY, COLS, COMMAND, CONTROL_MODE, COOKIE, LIBRARY, NATIVE_PAGES, NOTEPAD, OPEN_LIBRARY, PLAYER,
                             PLAYER_TOP, ROWS, SINTEL, STATUS, STRIDE, VBASE, VIDEO_FONT, VIDEOS)


BASE_HASH = "67c5fcf7b0af073bce5827351bb103746842dc059154a1281155f39c27952e53"
BASE = Path(__file__).with_name("native-layout") / "UartTFT-II_Flash.bin"


def label(draw, xy, text, size, color="#F2F6FA", bold=False, anchor="lm"):
    try:
        font = ImageFont.truetype("segoeuib.ttf" if bold else "segoeui.ttf", size)
    except OSError:
        font = ImageFont.load_default(size=size)
    draw.text(xy, text, font=font, fill=color, anchor=anchor)


def button(draw, rect, caption, background, size=21):
    x, y, r, b = rect
    draw.rounded_rectangle((x,y,r-1,b-1), radius=10, fill=background)
    label(draw, ((x+r)//2,(y+b)//2), caption, size, bold=True, anchor="mm")


def artwork():
    config = json.loads(Path(__file__).with_name("desk_layout.json").read_text())
    for item in config["buttons"]:
        x, y, r, b = item["rect"]
        item["rect"] = [x, y*3//4, r, b*3//4]
    home = draw_art(config, Path(__file__).parent)
    draw = ImageDraw.Draw(home)
    button(draw,(0,246,140,318),"Notepad","#246155")
    button(draw,(148,246,288,318),"YouTube","#982C42")
    library = Image.new("RGB",(320,480),"#10161F")
    draw = ImageDraw.Draw(library)
    label(draw,(16,23),"YouTube",26,bold=True)
    button(draw,(16,46,194,91),VIDEOS[0][0],"#35556A",18)
    button(draw,(202,46,304,91),VIDEOS[1][0],"#574562",18)
    draw.rectangle((0,PLAYER_TOP,319,PLAYER_TOP+ROWS*8-1), fill="black")
    button(draw,(16,370,154,456),"Home","#26333F")
    button(draw,(166,370,304,456),"Play","#246155")
    player = Image.new("RGB",(320,480),"#10161F")
    draw = ImageDraw.Draw(player)
    label(draw,(16,43),"YouTube",32,bold=True)
    draw.rectangle((0,PLAYER_TOP,319,PLAYER_TOP+ROWS*8-1), fill="black")
    button(draw,(16,370,154,456),"Videos","#324352")
    button(draw,(166,370,304,456),"Pause","#6E3342")
    return config, home, library, player


def video_font():
    # GB2312 glyphs index a 2 x 2 patch with eight levels of luma per sample.
    # Two four-bit coverage values per byte. Every shade spans 4 x 4 physical pixels.
    raw = bytearray(b"GB" + bytes([8,8,0xA0,0xA1,0xFE,0xF7,2]) + bytes([8])*95 + bytes(95*32))
    for index in range(4096):
        a,b,c,d = [round(((index >> shift) & 7) * 15/7) * 0x11 for shift in (9,6,3,0)]
        raw.extend(bytes([a,a,b,b])*4 + bytes([c,c,d,d])*4)
    return bytes(raw)


def record(kind, payload):
    return struct.pack("<HHB",kind,0xFFFF,len(payload)) + payload


def sprite(icon):
    return record(3,struct.pack("<7H",7,0,0,icon,0xFFFF,0,0))


def text_line(address, count, rect, w, h, font, *, alignment=0):
    # Same native String_Label record as the stock calculator result field.
    payload = struct.pack("<6H5B",address,count,*rect,w,h,font,0,alignment)
    return record(1,payload + bytes.fromhex("00 00 00 FF FF 00 01"))


def goto(rect, page):
    return struct.pack("<HB8H",0x8001,16,*rect,0x20,0xFFFF,0xFFFF,page)


def event(rect, value, page=0xFFFF):
    words = (*rect,0xFFFF,0xFFFF,page,COMMAND,value,COMMAND+1,COOKIE,CONTROL_MODE,NATIVE_PAGES,*([0xFFFF]*10))
    return struct.pack("<HB23H",0x800B,46,*words)


MIX_REGISTER = 0x0620
MIX_ICON = 453
MIX_NAMES = ("Black", "Blue", "Green", "Cyan", "Red", "Magenta", "Yellow", "White")
MIX_INPUTS = ("None", "B", "G", "G + B", "R", "R + B", "R + G", "R + G + B")


def choose_mix(rect, value, page=0xFFFF):
    words = (*rect, 0xFFFF, 0xFFFF, page, MIX_REGISTER, value, *([0xFFFF] * 14))
    return struct.pack("<HB23H", 0x800B, 46, *words)


def mixer_page(add_icon):
    background = Image.new("RGB", (320, 480), "#10161F")
    draw = ImageDraw.Draw(background)
    label(draw, (16, 28), "RGB mixer", 27, bold=True)
    touches = bytearray()
    for value, name in enumerate(MIX_NAMES):
        rgb = tuple(255 if value & bit else 0 for bit in (4, 2, 1))
        swatch = Image.new("RGB", (288, 140), rgb)
        ink = "#10161F" if value & 2 or value == 5 else "#FFFFFF"
        pen = ImageDraw.Draw(swatch)
        label(pen, (14, 45), name, 30, color=ink, bold=True)
        label(pen, (14, 93), "#{:02X}{:02X}{:02X}".format(*rgb), 20, color=ink)
        add_icon(MIX_ICON + value, swatch)
        x = 16 + (value % 2) * 148
        y = 214 + (value // 2) * 46
        button(draw, (x, y, x+140, y+41), MIX_INPUTS[value], "#354859", 18)
        touches += choose_mix((x, y, x+139, y+40), value)
    button(draw, (16, 411, 304, 463), "Home", "#26333F")
    touches += goto((16, 411, 303, 462), 1)
    add_icon(451, background)
    swatch_record = record(3, struct.pack("<7H", MIX_REGISTER, 16, 56, MIX_ICON, MIX_ICON+7, 0, 7))
    return sprite(451) + swatch_record, touches


def dashboard_event(rect, command, page=0xFFFF):
    from thread_layout import SIGNATURE, LEAVE
    words = (*rect, 0xFFFF, 0xFFFF, page, COMMAND, command, COMMAND+1, COOKIE,
             COMMAND+3, 0 if command == LEAVE else SIGNATURE, *([0xFFFF]*10))
    return struct.pack("<HB23H", 0x800B, 46, *words)


def dashboard_page(add_icon):
    import thread_layout as layout
    bg = Image.new("RGB", (320, 480), "#10161F")
    draw = ImageDraw.Draw(bg)
    label(draw, (16, 25), "Codex threads", 27, bold=True)
    display = bytearray(sprite(layout.BACKGROUND))
    for i, state in enumerate(layout.STATES):
        img = Image.new("RGB", (176, 23), "#10161F")
        if state:
            ink = ImageDraw.Draw(img)
            ink.rounded_rectangle((0, 0, 175, 22), radius=6, fill=layout.COLORS[i])
            label(ink, (8, 11), state, 16, bold=True)
        add_icon(layout.BADGE+i, img)
    for i in range(layout.ROWS):
        top = 50+i*87
        address = layout.row_address(i)
        for line in range(2):
            y = top+line*22
            display += text_line(address+line*layout.WORDS, layout.WORDS,
                                 (16,y,303,y+21),20,20,3)
        display += record(3, struct.pack("<7H", address+2*layout.WORDS, 16, top+46,
                                        layout.BADGE, layout.BADGE+len(layout.STATES)-1,
                                        0, len(layout.STATES)-1))
        draw.line((16,top+78,303,top+78), fill="#344351")
    display += text_line(layout.FOOTER, 12, (16,396,303,417), 20,20,3)
    touches = bytearray()
    for rect, caption, cmd in [((8,425,107,472),"Previous",layout.PREVIOUS),
                               ((111,425,209,472),"Home",layout.LEAVE),
                               ((213,425,312,472),"Next",layout.NEXT)]:
        button(draw, rect, caption, "#304454", 18)
        x,y,r,b = rect
        touches += dashboard_event((x,y,r-1,b-1), cmd, 1 if cmd == layout.LEAVE else 0xFFFF)
    add_icon(layout.BACKGROUND, bg)
    return display, touches


def store_image(out_dir, queued=False, mixer=False, dashboard=False):
    from widget_protocol import PAUSE_TO_LIBRARY, RESUME_TO_PLAYER
    import thread_layout as layout
    if dashboard:
        if out_dir.resolve() == Path(__file__).with_name("onboard-mixer").resolve():
            raise ValueError("Choose a separate output folder to preserve the installed mixer.")
        mixer = True
    if mixer and out_dir.resolve() in {
            BASE.parent.resolve(), *(Path(__file__).with_name(name).resolve()
                                     for name in ("pc-widgets", "page-controls", "queued-controls"))}:
        raise ValueError("Choose a separate output folder for the mixer image.")
    if queued and out_dir.resolve() == Path(__file__).with_name("page-controls").resolve():
        raise ValueError("Choose a separate output folder to preserve the installed image.")
    blob = bytearray(BASE.read_bytes())
    if hashlib.sha256(blob).hexdigest() != BASE_HASH:
        raise ValueError("Expected the Home image already tested on this keyboard.")
    cursor = struct.unpack_from("<I",blob,0x174)[0]
    def append(raw):
        nonlocal cursor
        start = (cursor+3) & ~3
        cursor = start+len(raw)
        if cursor >= 0x04000000 or any(blob[start:cursor]):
            raise ValueError("Resource storage area is occupied.")
        blob[start:cursor] = raw
        return start
    def add_icon(slot, img):
        pixels = bytearray()
        for r,g,b in img.convert("RGB").get_flattened_data():
            pixels.extend(struct.pack("<H",0xF000 | ((r>>4)<<8) | ((g>>4)<<4) | (b>>4)))
        pos = append(pixels)
        for bank in range(2):
            descriptor = ICON_TABLE + 12*(bank*569 + slot)
            if slot!=450 and blob[descriptor+4:descriptor+12] != bytes.fromhex("00 00 00 00 00 00 00 FF"):
                raise ValueError("Custom icon slot is occupied.")
            struct.pack_into("<IHHI",blob,descriptor,pos,*img.size,(2<<24)|len(pixels))
    def new_page(page, display, touches):
        entry=PAGE_TABLE+12*page
        if struct.unpack_from("<IHIH",blob,entry)[1::2] != (0,0):
            raise ValueError(f"Page {page} is occupied.")
        struct.pack_into("<IHIH",blob,entry,append(display),len(display),append(touches),len(touches))

    config, home, library, player = artwork()
    if mixer:
        button(ImageDraw.Draw(home), (148,246,288,318), "RGB mixer", "#365A78")
    if dashboard:
        draw = ImageDraw.Draw(home)
        draw.rectangle((0,246,287,319),fill="black")
        for x,caption,color in [(0,"Notepad","#246155"),(98,"Mixer","#365A78"),(196,"Codex","#4A436B")]:
            button(draw,(x,246,x+92,318),caption,color,18)
    add_icon(450,home)
    if not mixer:
        add_icon(451,library)
        add_icon(452,player)
        font = video_font()
        font_pos = append(font)
        old_fonts, count = struct.unpack_from("<II",blob,16)
        if count!=VIDEO_FONT:
            raise ValueError("Unexpected stock font count.")
        new_fonts = bytes(blob[old_fonts:old_fonts+8*count])+struct.pack("<II",font_pos,len(font))
        struct.pack_into("<II",blob,16,append(new_fonts),count+1)
    home_entry = PAGE_TABLE+12
    d,dn,t,tn = struct.unpack_from("<IHIH",blob,home_entry)
    zones = bytearray(blob[t:t+tn])
    for (pos,_),item in zip(records(zones,0,tn,"<HB"),config["buttons"]):
        x,y,r,b = item["rect"]
        struct.pack_into("<4H",zones,pos+3,x+ORIGIN[0],y+ORIGIN[1],r-1+ORIGIN[0],b-1+ORIGIN[1])
    tile = (164,294,303,365)
    launch = choose_mix(tile, 0, LIBRARY) if mixer else event(tile,OPEN_LIBRARY,LIBRARY)
    if dashboard:
        zones = (event((16,294,107,365),NOTEPAD) + choose_mix((114,294,205,365),0,LIBRARY)
                 + dashboard_event((212,294,303,365),layout.OPEN,layout.PAGE) + zones)
    else:
        zones = launch + event((16,294,155,365),NOTEPAD) + zones
    struct.pack_into("<IHIH",blob,home_entry,d,dn,append(zones),len(zones))
    if mixer:
        new_page(LIBRARY, *mixer_page(add_icon))
        if dashboard:
            new_page(layout.PAGE, *dashboard_page(add_icon))
    else:
        frame_rows = bytearray()
        for y in range(ROWS):
            top = PLAYER_TOP + y*8
            frame_rows += text_line(VBASE+y*STRIDE,COLS+1,(0,top,319,top+7),8,8,VIDEO_FONT)
        action = (166,370,303,455)
        videos = (16,370,153,455)
        play = event(action, RESUME_TO_PLAYER) if queued else goto(action, PLAYER)
        pause = event(action, PAUSE_TO_LIBRARY) if queued else goto(action, LIBRARY)
        show_titles = event(videos, PAUSE_TO_LIBRARY) if queued else goto(videos, LIBRARY)
        new_page(LIBRARY,sprite(451)+frame_rows,event((16,46,193,90),BUNNY,PLAYER)
                 +event((202,46,303,90),SINTEL,PLAYER)+goto((16,370,153,455),1)
                 +play)
        display = sprite(452) + frame_rows + text_line(STATUS,8,(16,319,303,359),32,32,2)
        new_page(PLAYER,display,show_titles+pause)
    struct.pack_into("<I",blob,0x174,cursor)
    out_dir.mkdir(parents=True,exist_ok=True)
    target=out_dir/"UartTFT-II_Flash.bin"
    if target.resolve()==BASE.resolve():
        raise ValueError("Preserve the previous working Home image.")
    tmp=target.with_suffix(".partial")
    with tmp.open("xb") as f:
        f.write(blob)
    tmp.replace(target)
    home.save(out_dir/"home.png")
    if not mixer:
        library.save(out_dir/"youtube.png")
    print(f"{target}  SHA256 {hashlib.sha256(blob).hexdigest()}")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--queued-controls", action="store_true", help="let the host switch playback pages between frames")
    mode.add_argument("--mixer", action="store_true", help="use an onboard RGB mixer in place of the video tile")
    mode.add_argument("--codex", action="store_true", help="add Codex threads alongside the onboard mixer and Notepad")
    args = parser.parse_args()
    store_image(args.out, args.queued_controls, args.mixer, args.codex)
