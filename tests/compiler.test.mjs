import assert from 'node:assert/strict';
import {test} from 'node:test';
import {touchRegions, pageRecords, resourceWriter, valueBox} from '../studio/web_studio/compiler/records.js';
import {readFactorySlices, readFactoryImage} from '../studio/web_studio/compiler/factory.js';
import {encodePageBackground} from '../studio/web_studio/compiler/background.js';
import {crc16} from '../studio/web_studio/device/protocol.js';
import {factoryMenuSources, factoryReturns} from '../studio/web_studio/compiler/factory-menu.js';

const factoryGrid = Uint8Array.from([3,0,255,255,14,7,0,19,0,80,0,0,0,255,255,0,0,0,0]);
function addFactoryTimers(image) {
  const view = new DataView(image.buffer);
  for (const page of [2,3]) {
    const display = page === 2 ? 0x2215b : 0x2226f;
    const entry = 0x21dd0 + 12*page;
    view.setUint32(entry, display, true);
    view.setUint16(entry + 4, 19 + factoryGrid.length, true);
    image.set(factoryGrid, display + 19);
  }
  for (const bank of [0,1])
    view.setUint32(0x622a84 + (569*bank + 454)*12 + 8, 0xff000000, true);
}

test('every screen pixel has exactly one binding and the top active button wins', () => {
  const widgets = [
    {type:'button', x:1, y:0, w:240, h:400, action:{type:'native', target:'gif'}},
    {type:'label', x:0, y:0, w:320, h:480},
    {type:'button', x:30, y:10, w:5, h:190, action:{type:'app', target:'notes'}},
    {type:'button', x:10, y:8, w:60, h:30, action:{type:'none'}}
  ];
  const cells = new Int8Array(320 * 480).fill(-2);
  for (const {index, x, right, y, bottom} of touchRegions(widgets)) {
    for (let py = y; py < bottom; py++) for (let px = x; px < right; px++) {
      const pos = py * 320 + px;
      assert.equal(cells[pos], -2);
      cells[pos] = index ?? -1;
    }
  }
  for (let py = 0; py < 480; py++) for (let px = 0; px < 320; px++) {
    const expected = px >= 30 && px < 35 && py >= 10 && py < 200 ? 2 :
      px >= 1 && px < 241 && py < 400 ? 0 : -1;
    assert.equal(cells[py * 320 + px], expected);
  }
});

test('full-screen host button writes command, cookie and both signature words', () => {
  const page = {widgets:[{type:'button', x:0, y:0, w:320, h:480, action:{type:'app',target:'notes'}}]};
  const {touches} = pageRecords(2, page, new Map(), [0xabcd, 0xfedc]);
  assert.equal(Buffer.from(touches).toString('hex'),
    '0b802e000000003f01df01ffffffffffff00064051010654530206cdab0306dcfe' + 'ffff'.repeat(8));
});

test('native value rectangle stays inside small and edge-aligned widgets', () => {
  assert.deepEqual(valueBox({x:288, y:436, w:32, h:44}), [296,452,311,473]);
});

test('the bottom Home button on an offline tools page uses only a native hit area', () => {
  const page = {widgets:[{type:'button', x:12, y:430, w:296, h:48, action:{type:'page',target:'home'}}]};
  const {touches} = pageRecords(1, page, new Map([['home',1]]), [0xabcd,0xfedc]);
  assert.equal(Buffer.from(touches).toString('hex'), '0180100c00ae013301dd012000ffffffff0100');
});

test('Factory menu uses the vendor Home records and a signed return for each source page', () => {
  const factoryButton = {type:'button', x:0, y:0, w:320, h:480,
    action:{type:'native', target:'factory-menu'}};
  const page = {widgets:[factoryButton]};
  const signature = [0x1234, 0x5678];
  const sources = factoryMenuSources([{widgets:[factoryButton, factoryButton]}, page]);
  assert.deepEqual(sources, [0, 1]);
  assert.deepEqual(factoryReturns([1]), [{index:1,label:'BACK',rect:[24,354,295,381]}]);
  const image = new Uint8Array(14 * 1024 * 1024);
  const view = new DataView(image.buffer);
  const slot = n => 0x21dd0 + n * 12, bg = n => 0x5c008e + n * 12;
  const icon = (bank, i) => 0x622a84 + 12 * (bank * 569 + i);
  view.setUint32(0x174, 0xa355ec, true);
  view.setUint32(0x20, 0x5c008e, true);
  view.setUint32(0x24, 30, true);
  for (const n of [24,29]) {
    view.setUint16(bg(n) + 4, 320, true);
    view.setUint16(bg(n) + 6, 480, true);
    view.setUint32(bg(n) + 8, 0x10000000, true);
  }
  for (const bank of [0,1]) for (const index of [365,366,367,368,450,453])
    view.setUint32(icon(bank,index) + 8, 0xff000000, true);
  const oldDisplay = Uint8Array.from({length:204}, (_, i) => (3 * i + 7) & 255);
  oldDisplay.set(factoryGrid,14);
  addFactoryTimers(image);
  const oldTouches = Uint8Array.from({length:266}, (_, i) => (5 * i + 9) & 255);
  image.set(oldDisplay, 0x21f85); image.set(oldTouches, 0x22051);
  view.setUint32(slot(1), 0x21f85, true); view.setUint16(slot(1) + 4, 204, true);
  view.setUint32(slot(1) + 6, 0x22051, true); view.setUint16(slot(1) + 10, 266, true);

  const writer = resourceWriter(image, sources);
  for (const index of [0,1]) {
    const records = pageRecords(index, page, new Map(), signature);
    const tap = new DataView(records.touches.buffer);
    assert.equal(tap.getUint16(0,true), 0x800b);
    assert.deepEqual([6,8,12,14].map(n => tap.getUint16(3 + n*2,true)), [29,0,...signature]);
    writer.writePage(index, new Uint8Array(320 * 480 * 2), records);
  }
  writer.writeFactoryMenu(signature);
  writer.finish();
  const d = view.getUint32(slot(29), true), t = view.getUint32(slot(29)+6, true);
  assert.equal(view.getUint16(slot(29)+4, true), 204 + 19);
  assert.equal(view.getUint16(slot(29)+10, true), 266 + 49 * 2);
  const relocated = oldDisplay.slice();
  new DataView(relocated.buffer).setUint16(25,454,true);
  assert.deepEqual(image.slice(d,d+204), relocated);
  assert.deepEqual(image.slice(t,t+266), oldTouches);
  assert.deepEqual([0,1,2,3].map(n=>view.getUint16(d+204+5+2*n, true)), [7,24,354,453]);
  for (let i=0; i<2; i++) {
    const a = t+266+i*49;
    const words = [0,1,2,3,6,8,12,14].map(n => view.getUint16(a+3+2*n,true));
    assert.equal(view.getUint16(a,true), 0x800b);
    assert.deepEqual(words, [...(i ? [164,354,295,381,24] : [24,354,155,381,1]), 0, ...signature]);
  }
  const art = view.getUint32(icon(0,453), true);
  assert.equal(art, view.getUint32(icon(1,453), true));
  assert.equal(view.getUint16(icon(0,453)+4,true),272);
  assert.equal(view.getUint16(icon(0,453)+6,true),28);
  assert.equal(view.getUint16(art,true),0xf579);
  assert.equal(view.getUint16(art + 2 * (272 + 1),true),0xf234);
  assert.equal(view.getUint16(art + 2 * 135,true),0);
  assert.ok(image.slice(art, art + 272*28*2).includes(255));
  const start = view.getUint32(bg(29), true);
  const len = view.getUint32(bg(29)+8, true) & 0xffffff;
  assert.ok(unpackBackground(image.subarray(start,start+len)).every(color => color === 0));
});

function unpackBackground(bytes) {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const word = at => view.getUint16(at, true);
  assert.equal(word(0), 0x544c);
  assert.equal(bytes[7], 3);
  assert.equal(view.getUint32(8, true), bytes.length);
  const raster = [];
  let data = 12 + bytes[6] * 516;
  for (let i = 0; i < bytes[6]; i++) {
    const table = 12 + 516 * i;
    const length = view.getUint32(table, true) & 0xffffff;
    const end = data + length, mode = bytes[table + 3];
    assert.ok(mode === 0 || mode === 1);
    while (data < end) {
      const count = mode === 1 ? bytes[data++] + 1 : 1;
      const color = word(table + 4 + 2 * bytes[data++]);
      for (let j = 0; j < count; j++) raster.push(color);
    }
    assert.equal(data, end);
  }
  assert.equal(data, bytes.length);
  assert.equal(raster.length, word(2) * word(4));
  return raster;
}

test('LT page art round-trips palette changes and long runs', () => {
  const pixels = new Uint8Array(2 * 1024);
  const expected = [];
  for (let i = 0; i < 1024; i++) {
    const color = i < 512 ? i : 0xfff;
    pixels[2*i] = color & 255;
    pixels[2*i+1] = 0xf0 | (color >>> 8);
    const r = color >>> 8, g = (color >>> 4) & 15, b = color & 15;
    expected.push((Math.floor(r*31/15 + .5) << 11) | (((g << 2) | (g >>> 2)) << 5) |
      Math.floor(b*31/15 + .5));
  }
  const encoded = encodePageBackground(pixels, 32, 32);
  assert.equal(encoded[6], 3);
  assert.deepEqual(unpackBackground(encoded), expected);
});

test('fine-grained artwork exceeding the chunk-count limit still covers the full page', () => {
  const pixels = new Uint8Array(320 * 480 * 2);
  for (let i = 0; i < pixels.length / 2; i++) {
    pixels[2*i] = i & 255;
    pixels[2*i+1] = 0xf0 | ((i >>> 8) & 15);
  }
  const encoded = encodePageBackground(pixels, 320, 480);
  assert.equal(encoded[6], 1);
  const decoded = unpackBackground(encoded);
  assert.equal(decoded[0xfff], 0xffff);
  assert.equal(decoded[0xf00], 0xf800);
  assert.equal(decoded[0x0f0], 0x07e0);
  assert.equal(decoded[0x00f], 0x001f);
});

test('Home live values use a checked wallpaper; secondary art uses native background descriptors', () => {
  const wallpaper = 0x04180000;
  const image = new Uint8Array(wallpaper + 0x60001);
  const view = new DataView(image.buffer);
  view.setUint32(0x174, 0xa355ec, true);
  view.setUint32(0x20, 0x5c008e, true);
  view.setUint32(0x24, 30, true);
  const bg = page => 0x5c008e + page * 12;
  const icon = (bank, index) => 0x622a84 + 12 * (569 * bank + index);
  addFactoryTimers(image);
  for (const page of [1, 24, 29]) {
    view.setUint16(bg(page) + 4, 320, true);
    view.setUint16(bg(page) + 6, 480, true);
    view.setUint32(bg(page) + 8, 0x10000000, true);
  }
  for (const bank of [0, 1]) {
    view.setUint32(icon(bank, 450) + 8, 0xff000000, true);
    image[icon(bank, 0)] = 0x5a + bank;
    image[icon(bank, 451)] = 0xa5;
  }
  image[wallpaper - 1] = 0x58;
  image[wallpaper + 0x60000] = 0x59;
  const writer = resourceWriter(image), pixels = new Uint8Array(320 * 480 * 2);
  for (let i = 0; i < pixels.length; i += 2) pixels[i + 1] = 0xff; // red
  const live = {type:'value', x:8, y:8, w:160, h:75};
  const records = (index, widgets) => pageRecords(index, {widgets}, new Map(), [1,2]);
  const home = records(0, [live]), tools = records(1, []), third = records(2, [live]);
  writer.writePage(0, pixels, home);
  writer.writePage(1, pixels, tools);
  writer.writePage(2, pixels, third);
  writer.finish();

  assert.equal(home.display[0], 3);
  assert.deepEqual([tools.display.length, third.display[0]], [0, 1]);
  assert.equal(view.getUint32(bg(1) + 8, true), 0x10000000);
  for (const page of [24,29]) {
    const offset = view.getUint32(bg(page), true), info = view.getUint32(bg(page) + 8, true);
    assert.equal(info >>> 24, 3);
    const colors = unpackBackground(image.subarray(offset, offset + (info & 0xffffff)));
    assert.ok(colors.every(color => color === 0xf800));
  }
  assert.equal(view.getUint32(wallpaper, true), pixels.length);
  assert.equal(view.getUint16(wallpaper+4, true), 320);
  assert.equal(view.getUint16(wallpaper+6, true), 480);
  assert.equal(view.getUint8(wallpaper+8), 0);
  const raw = image.subarray(wallpaper+11, wallpaper+11+pixels.length);
  assert.equal(view.getUint16(wallpaper+9, true), crc16(raw));
  assert.deepEqual([...raw.slice(0,4)], [0,0xf8,0,0xf8]);
  assert.deepEqual([image[wallpaper-1], image[wallpaper+0x60000]], [0x58,0x59]);
  for (const bank of [0,1]) {
    const base = icon(bank,0);
    assert.equal(image[icon(bank,454)],0x5a + bank);
    assert.equal(image[icon(bank,451)],0xa5);
    assert.deepEqual([view.getUint16(base+4,true),view.getUint16(base+6,true),
      view.getUint32(base+8,true),view.getUint16(view.getUint32(base,true),true)], [1,1,0x02000002,0]);
  }
});

test('bad ZIP, missing file and out-of-bounds requested slices fail before expansion', async () => {
  const bad = new Blob([new Uint8Array(100)]);
  await assert.rejects(readFactoryImage(null), /Choose/);
  await assert.rejects(readFactoryImage(bad), /not the supported/);
  await assert.rejects(readFactorySlices(bad, [{offset:194946047, size:2}]), /outside/);
});
