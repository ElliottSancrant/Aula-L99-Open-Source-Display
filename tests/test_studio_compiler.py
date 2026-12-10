import os
import struct
import tempfile
import unittest
from pathlib import Path

from build_layout import ICON_TABLE, PAGE_TABLE, STOCK_SIZE, records
from studio_compiler import (BACKGROUND_TABLE, HOME_WALLPAPER, PAGE_ART_BYTES, _background,
                             _page_records, _touch_regions, compile_project, render_page)
from studio_model import COMMAND, COOKIE, PAGE_NUMBERS, command_id, project_signature, validate_project, value_address


def sample():
    def tile(id_, x, y, w, h, action):
        return dict(id=id_, type="button", label=id_, x=x, y=y, w=w, h=h, action=action)
    return validate_project({
        "version": 1, "name": "Example",
        "pages": [
            {"id":"home","name":"Home","widgets":[
                tile("tools",0,0,160,80,{"type":"page","target":"tools"}),
                tile("launch",140,40,100,70,{"type":"app","target":"Editor"}),
                tile("calc",0,160,320,80,{"type":"native","target":"calculator"}),
                tile("photos",0,240,320,80,{"type":"native","target":"gif"})]},
            {"id":"tools","name":"Tools","background":"#924b71","widgets":[
                {"id":"value","type":"value","label":"FPS","x":10,"y":10,"w":120,"h":80,
                 "source":{"type":"json","target":"Game data","key":"fps"}},
                tile("back",0,400,320,80,{"type":"page","target":"home"})]},
        ]})


def decode_background(block):
    magic, width, height, count, flags, total = struct.unpack_from("<2sHHBBI", block)
    assert (magic, width, height, flags, total) == (b"LT", 320, 480, 3, len(block))
    pixel_words = []
    cursor = 12 + count*516
    for n in range(count):
        encoding, *palette = struct.unpack_from("<I256H", block, 12+n*516)
        mode, length = encoding >> 24, encoding & 0xffffff
        body = block[cursor:cursor+length]
        if mode == 0:
            pixel_words.extend(palette[index] for index in body)
        else:
            assert mode == 1 and length % 2 == 0
            for repeat, index in struct.iter_unpack("BB", body):
                pixel_words.extend([palette[index]]*(repeat+1))
        cursor += length
    assert cursor == total and len(pixel_words) == width*height
    return pixel_words


class StudioCompilerTest(unittest.TestCase):
    def test_centered_caption_keeps_its_position_with_an_icon(self):
        from PIL import ImageChops
        project = sample()
        home = project["pages"][0]
        button = home["widgets"][0]
        home["widgets"] = [button]
        button.update(label="GO", size=20, h=84, color="#000000", textColor="#ffffff")
        home["background"] = "#000000"
        self.assertNotIn("textAlign", validate_project(project)["pages"][0]["widgets"][0])
        button["textAlign"] = "center"
        for width, expect_icon in [(180, True), (48, False)]:
            with self.subTest(width=width):
                button["w"] = width
                button.pop("icon", None)
                plain = render_page(project, "home")
                left, top, right, bottom = plain.getbbox()
                self.assertAlmostEqual((left + right)/2, width/2, delta=3)
                self.assertAlmostEqual((top + bottom)/2, button["h"]/2, delta=4)
                button["icon"] = "grid"
                diff = ImageChops.difference(plain, render_page(project, "home")).getbbox()
                if expect_icon:
                    self.assertIsNotNone(diff)
                    self.assertLessEqual(diff[2], left-4)
                else:
                    self.assertIsNone(diff)
        button["label"] = ""
        ink = render_page(project, "home").getbbox()
        self.assertAlmostEqual((ink[0]+ink[2])/2, button["w"]/2, delta=2)
        self.assertAlmostEqual((ink[1]+ink[3])/2, button["h"]/2, delta=2)

    @unittest.skipUnless(os.environ.get("L99_STUDIO_TEST_FACTORY"),"set L99_STUDIO_TEST_FACTORY to a factory ZIP or BIN")
    def test_factory_menu_opens_from_each_source_and_preserves_stock_controls(self):
        from studio_compiler import read_factory_image
        source = Path(os.environ["L99_STUDIO_TEST_FACTORY"])
        stock = read_factory_image(source)
        sd, sdn, st, stn = struct.unpack_from("<IHIH", stock, PAGE_TABLE+12)
        stock_display, stock_touch = bytearray(stock[sd:sd+sdn]), stock[st:st+stn]
        self.assertEqual(struct.unpack_from("<H",stock_display,25)[0],0)
        struct.pack_into("<H",stock_display,25,454)
        self.assertEqual((sdn,stn),(204,266))
        def tap_data(row):
            kind,size,*words = struct.unpack("<HB23H",row)
            self.assertEqual((kind,size),(0x800b,46))
            return tuple(words[:4]),words[6],tuple(words[7:15])

        for origins in [(0,), (1,), (0,1)]:
            with self.subTest(origins=origins), tempfile.TemporaryDirectory() as tmp:
                project = sample()
                for i in origins:
                    # Two entry buttons on one source must still produce only one return button there.
                    for n in range(2):
                        project["pages"][i]["widgets"].append(dict(id=f"factory{n}", type="button",
                            label="Factory menu", x=12+n*100, y=330, w=92, h=38,
                            action={"type":"native","target":"factory-menu"}))
                sig = project_signature(project)
                metadata = compile_project(project,source,tmp)
                with (Path(tmp)/metadata["filename"]).open("rb") as image:
                    def read(start, length):
                        image.seek(start)
                        return image.read(length)
                    def directory(page):
                        return struct.unpack("<IHIH", read(PAGE_TABLE+page*12,12))
                    def image_descriptor(start):
                        return struct.unpack("<IHHI", read(start,12))
                    signed = (COMMAND,0,COMMAND+1,0,COMMAND+2,sig[0],COMMAND+3,sig[1])
                    for i in origins:
                        _,_,t,tn = directory(PAGE_NUMBERS[i])
                        touches = read(t,tn)
                        enter = [tap_data(touches[p:p+49]) for p,(kind,size) in records(touches,0,tn,"<HB")
                                 if kind == 0x800b and struct.unpack_from("<H",touches,p+15)[0] == 29]
                        self.assertEqual(enter,[((12,330,103,367),29,signed),((112,330,203,367),29,signed)])
                    d,dn,t,tn = directory(29)
                    self.assertEqual(read(d,sdn),stock_display)
                    self.assertEqual(read(t,stn),stock_touch)
                    self.assertEqual(dn,sdn+19)
                    self.assertEqual(tn,stn+49*len(origins))
                    self.assertEqual(struct.unpack("<HHB7H",read(d+sdn,19)),
                                     (3,0xffff,14,7,24,354,453,0xffff,0,0))
                    rects = [(24,354,295,381)] if len(origins)==1 else [(24,354,155,381),(164,354,295,381)]
                    for n,i in enumerate(origins):
                        self.assertEqual(tap_data(read(t+stn+n*49,49)),(rects[n],PAGE_NUMBERS[i],signed))
                    pos,w,h,flags = image_descriptor(BACKGROUND_TABLE+12*29)
                    self.assertEqual((w,h,flags>>24),(320,480,3))
                    self.assertEqual(set(decode_background(read(pos,flags & 0xffffff))),{0})
                    both = [image_descriptor(ICON_TABLE+12*(569*bank+453)) for bank in range(2)]
                    self.assertEqual(both[0],both[1])
                    pos,w,h,flags = both[0]
                    self.assertEqual((w,h,flags),(272,28,0x2000000+272*28*2))
                    strip = read(pos,272*28*2)
                    def word(x,y):
                        return struct.unpack_from("<H",strip,2*(272*y+x))[0]
                    self.assertEqual((word(0,0),word(1,1)),(0xf579,0xf234))
                    self.assertEqual(word(136,0),0xf579 if len(origins)==1 else 0)
                    self.assertIn(b"\xff\xff",strip)
                    for page in set(range(30))-{1,24,29}:
                        addr = PAGE_TABLE+12*page
                        self.assertEqual(read(addr,12),stock[addr:addr+12])

    def test_all_pixels_have_one_action_and_topmost_overlapping_button_wins(self):
        project = sample()
        widgets = project["pages"][0]["widgets"]
        cover = bytearray(320*480)
        for index,x,y,r,b in _touch_regions(widgets):
            marker = index+1 if index is not None else 255
            for yy in range(y,b):
                area = slice(320*yy+x,320*yy+r)
                self.assertFalse(any(cover[area]))
                cover[area] = bytes([marker])*(r-x)
        self.assertNotIn(0,cover)
        self.assertEqual(cover[320*41+141], 2)
        self.assertEqual(cover[320*110+140], 255)
        signature = project_signature(project)
        _, touch = _page_records(0,project["pages"][0],{"home":1,"tools":24},signature)
        def at(x,y):
            for offset,(kind,size) in records(touch,0,len(touch),"<HB"):
                words = struct.unpack_from("<"+"H"*(size//2),touch,offset+3)
                if words[0]<=x<=words[2] and words[1]<=y<=words[3]:
                    return kind,words[4:]
            self.fail("No bound touch region")
        self.assertEqual(at(0,0)[1][2:11],(24,COMMAND,0,COMMAND+1,0,COMMAND+2,signature[0],COMMAND+3,signature[1]))
        self.assertEqual(at(141,41)[1][3:7],(COMMAND,command_id(0,1),COMMAND+1,COOKIE))
        self.assertEqual(at(140,110)[1][3:7],(COMMAND,0,COMMAND+1,0))
        self.assertEqual(at(0,160),(0x8001,(0x20,0xffff,0xffff,22)))
        self.assertEqual(at(0,240),(0xc001,(0x60,0xffff,0xffff,0xffff)))

    def test_preview_contains_dynamic_value_and_does_not_modify_saved_project(self):
        project = sample()
        image = render_page(project,"tools",{"value":"120 FPS"})
        self.assertEqual(image.size,(320,480))
        self.assertEqual(image.getpixel((319,100)),(146,75,113))
        self.assertNotEqual(image.crop((17,60,120,87)).tobytes(),
                            render_page(project,"tools",{"value":""}).crop((17,60,120,87)).tobytes())
        self.assertNotIn("value",project["pages"][1])

    def test_thread_page_keeps_native_back_and_both_paging_buttons_in_compact_table(self):
        from studio_templates import templates
        page = templates()["codex"]["pages"][0]
        page["widgets"].append({"type":"button","x":240,"y":6,"w":68,"h":45,
                                "action":{"type":"page","target":"home"}})
        _, touch = _page_records(2,page,{"home":1},(123,456))
        self.assertEqual(len(touch),411)
        rows = list(records(touch,0,len(touch),"<HB"))
        self.assertEqual(len(rows),9)
        self.assertEqual(struct.unpack_from("<HB8H",touch,rows[0][0])[-1],1)
        buttons = [struct.unpack_from("<23H",touch,at+3) for at,(kind,_) in rows if kind==0x800b]
        for w, ident in zip(buttons[-2:],("prev","next"),strict=True):
            index = next(i for i,x in enumerate(page["widgets"]) if x.get("id")==ident)
            self.assertEqual(w[8:11],(command_id(2,index),COMMAND+1,COOKIE))

    def test_pressed_live_widget_preserves_the_text_band_and_clicks_across_the_whole_row(self):
        from PIL import Image
        from studio_compiler import _button_feedback, _tap
        face = Image.new("I;16",(320,480),0xfa35)
        rect = (12,80,307,130)
        action = _tap(rect,29,0,(123,456))
        sprites = {}
        compiled = _button_feedback(action, iter([365]), lambda n,s,p: sprites.update({n:p}),
                                    face,[(20,101,299,122)])
        rows = [struct.unpack_from("<23H",compiled,at+3) for at,_ in records(compiled,0,len(compiled),"<HB")]
        self.assertEqual([r[:7] for r in rows],[(12,80,307,100,365,366,29),(12,101,307,130,65535,65535,29)])
        self.assertEqual(rows[0][6:],rows[1][6:])
        self.assertEqual(sprites[365],struct.pack("<H",0xfa35)*(296*21))
        self.assertEqual(sprites[366][:2],struct.pack("<H",0xffe9))

    def test_secondary_photo_falls_back_within_native_chunk_and_storage_limits(self):
        # Cycling all 4096 colours needs 600 first-seen palettes without reduction.
        words = [0xf000 | (i % 4096) for i in range(320*480)]
        encoded = _background(struct.pack(f"<{len(words)}H", *words))
        self.assertLessEqual(len(encoded), PAGE_ART_BYTES)
        self.assertEqual(encoded[6], 1)
        decoded = decode_background(encoded)
        self.assertEqual((decoded[0], decoded[4], decoded[8], decoded[12], decoded[4095]),
                         (0, 10, 21, 31, 0xffff))
        self.assertEqual(len(set(decoded)), 256)

    @unittest.skipUnless(os.environ.get("L99_STUDIO_TEST_FACTORY"),"set L99_STUDIO_TEST_FACTORY to a factory ZIP or BIN")
    def test_real_resource_tables_and_untouched_factory_pages(self):
        from studio_compiler import read_factory_image
        source = Path(os.environ["L99_STUDIO_TEST_FACTORY"])
        original = read_factory_image(source)
        with tempfile.TemporaryDirectory() as tmp:
            project = sample()
            result = compile_project(project,source,tmp)
            dest = Path(tmp)/result["filename"]
            self.assertEqual(dest.stat().st_size,STOCK_SIZE)
            with dest.open("rb") as image:
                for page in range(30):
                    entry = PAGE_TABLE+12*page
                    image.seek(entry)
                    data = image.read(12)
                    if page not in PAGE_NUMBERS[:2]:
                        self.assertEqual(original[entry:entry+12],data)
                        continue
                    d,dn,t,tn = struct.unpack("<IHIH",data)
                    image.seek(d)
                    display = image.read(dn)
                    self.assertEqual(len(display),dn)
                    parsed = list(records(display,0,dn,"<HHB"))
                    if page == 24:
                        self.assertEqual([rec[1][0] for rec in parsed],[1])
                        self.assertEqual(struct.unpack_from("<H",display,parsed[0][0]+5)[0],value_address(1,0))
                    image.seek(t)
                    touches = image.read(tn)
                    self.assertTrue(list(records(touches,0,tn,"<HB")))
                for page in range(30):
                    descriptor = BACKGROUND_TABLE+12*page
                    image.seek(descriptor)
                    entry = image.read(12)
                    if page == 24:
                        address,w,h,flags = struct.unpack("<IHHI",entry)
                        self.assertEqual((w,h,flags>>24),(320,480,3))
                        image.seek(address)
                        pixels = decode_background(image.read(flags & 0xffffff))
                        self.assertEqual(pixels[100*320+319], 0x9a2e)
                    else:
                        self.assertEqual(entry, original[descriptor:descriptor+12])
                feedback = set()
                for page in (1,24):
                    image.seek(PAGE_TABLE+12*page)
                    _,_,t,tn = struct.unpack("<IHIH", image.read(12))
                    image.seek(t)
                    controls = image.read(tn)
                    for at,(kind,size) in records(controls,0,tn,"<HB"):
                        up,down = struct.unpack_from("<2H",controls,at+(11 if kind==0x800b else 13))
                        if up != 0xffff:
                            self.assertEqual(down,up+1)
                            feedback.update((up,down))
                self.assertTrue(feedback)
                for bank in range(2):
                    base = ICON_TABLE+12*569*bank
                    image.seek(base)
                    table = image.read(569*12)
                    self.assertEqual(table[454*12:455*12], original[base:base+12])
                    blank,w,h,flags = struct.unpack_from("<IHHI",table)
                    self.assertEqual((w,h,flags), (1,1,0x02000002))
                    image.seek(blank)
                    self.assertEqual(image.read(2),bytes(2))
                    for ix in set(range(569))-{0,450,454}-feedback:
                        self.assertEqual(table[12*ix:12*(ix+1)],original[base+12*ix:base+12*(ix+1)])
                for page in (2,3):
                    draw,length = struct.unpack_from("<IH",original,PAGE_TABLE+12*page)
                    expected = bytearray(original[draw:draw+length])
                    struct.pack_into("<H",expected,30,454)
                    image.seek(draw)
                    self.assertEqual(image.read(length),expected)
                image.seek(HOME_WALLPAPER)
                self.assertEqual(image.read(11+307200), original[HOME_WALLPAPER:HOME_WALLPAPER+11+307200])

            # Real Home text repaint and a static tools page like the reported project.
            project["pages"][0]["widgets"].append(project["pages"][1]["widgets"].pop(0))
            compile_project(project, source, tmp)
            with dest.open("rb") as image:
                image.seek(PAGE_TABLE + 24*12)
                _, display_size, touch, touch_size = struct.unpack("<IHIH", image.read(12))
                self.assertEqual(display_size, 0)
                self.assertEqual(touch_size, 19)
                image.seek(touch)
                kind,size,*words = struct.unpack("<HB8H", image.read(touch_size))
                self.assertEqual((kind,size,*words[:5],words[-1]),(0x8001,16,0,400,319,479,0x20,1))
                self.assertEqual(words[6], words[5]+1)
                art = render_page(project,"tools").convert("RGB").crop((0,400,320,480))
                expected = b"".join(struct.pack("<H",0xf000 | (r>>4)<<8 | (g>>4)<<4 | b>>4)
                                    for r,g,b in art.get_flattened_data())
                for slot in (words[5],words[6]):
                    image.seek(ICON_TABLE+12*slot)
                    addr,w,h,flags=struct.unpack("<IHHI",image.read(12))
                    self.assertEqual((w,h,flags),(320,80,0x02000000+320*80*2))
                    image.seek(addr)
                    face = image.read(w*h*2)
                    if slot == words[5]:
                        self.assertEqual(face,expected)
                    else:
                        self.assertEqual(face[:2],struct.pack("<H",0xffe9))
                        for y in range(3,h-3):
                            a,b = (y*w+3)*2,((y+1)*w-3)*2
                            self.assertEqual(face[a:b],expected[a:b])
                image.seek(HOME_WALLPAPER)
                size, w, h, flag, checksum = struct.unpack("<IHHBH", image.read(11))
                self.assertEqual((size,w,h,flag), (307200,320,480,0))
                pixels = image.read(size)
                # Compare native nibble expansion independently of the compiler's RGB565 lookup.
                color = render_page(project, "home").getpixel((314, 390))
                r,g,b = [17*(v >> 4) for v in color]
                expected = ((r>>3)<<11) | ((g>>2)<<5) | (b>>3)
                self.assertEqual(struct.unpack_from("<H", pixels, 2*(390*320+314))[0], expected)
                from touch_cards import crc16
                self.assertEqual(crc16(pixels), checksum)


if __name__ == "__main__":
    unittest.main()
