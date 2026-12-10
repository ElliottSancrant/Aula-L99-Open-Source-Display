import {encodePageBackground, writeHomeWallpaper} from './background.js';
import {localPage} from '../model.js';
import {RETURN_STRIP, factoryReturns, returnStripPixels} from './factory-menu.js';

// Resource format used by the verified May 2026 L99 screen layout.
export const WIDTH = 320, HEIGHT = 480;
export const PAGE_NUMBERS = [1, 24, 29];
const PAGE_TABLE = 0x21dd0;
const BACKGROUND_TABLE = 0x5c008e;
const ICON_TABLE = 0x622a84;
const FACTORY_GRID_ICON = 454;
const PRESS_PAIRS = [[365,17],[436,7],[456,22],[22,4],[44,3],[255,2],[270,5],
  [290,5],[514,3],[541,4],[555,2]].flatMap(([start,count]) =>
    Array.from({length:count}, (_,i) => start+2*i));
const ART_OFFSET = 0xa355ec;
const COMMAND = 0x0600, COOKIE = 0x5354, NONE = 0xffff;
const NATIVE = {
  settings:4, display:16, lighting:17, music:18, stats:19, memo:20, keypad:21,
  calculator:22, touchpad:23
};

function leWords(words) {
  return words.flatMap(n => [n & 255, n >>> 8]);
}

function displayRecord(kind, bytes) {
  return [...leWords([kind, NONE]), bytes.length, ...bytes];
}

function touchRecord(kind, words) {
  return [...leWords([kind]), words.length * 2, ...leWords(words)];
}

function boundaries(numbers) {
  return [...new Set(numbers)].sort((a, b) => a - b);
}

// The controller needs disjoint hit rectangles. Cut horizontal strips at the
// edges of buttons, then merge same-action runs across matching strips.
export function touchRegions(widgets) {
  const active = widgets.map((w, i) => ({...w, index:i}))
    .filter(w => w.action && w.action.type !== 'none');
  const ys = boundaries([0, HEIGHT, ...active.flatMap(w => [w.y, w.y + w.h])]);
  const regions = [];
  let previous = new Map();
  for (let row = 0; row < ys.length - 1; row++) {
    const y = ys[row], bottom = ys[row + 1];
    const band = active.filter(w => w.y <= y && y < w.y + w.h);
    const xs = boundaries([0, WIDTH, ...band.flatMap(w => [w.x, w.x + w.w])]);
    const runs = [];
    for (let col = 0; col < xs.length - 1; col++) {
      const x = xs[col], right = xs[col + 1];
      const index = band.findLast(w => w.x <= x && x < w.x + w.w)?.index ?? null;
      const last = runs.at(-1);
      if (last && last.index === index) last.right = right;
      else runs.push({index, x, right});
    }
    const current = new Map();
    for (const run of runs) {
      const key = [run.index, run.x, run.right].join(',');
      const region = previous.get(key) || {...run, y, bottom};
      if (!previous.has(key)) regions.push(region);
      region.bottom = bottom;
      current.set(key, region);
    }
    previous = current;
  }
  return regions;
}

export function valueBox({x, y, w, h, textAlign, label}) {
  const inset = Math.min(8, Math.floor((w - 1) / 2));
  const bottom = textAlign === 'center' && !label.trim()
    ? y + Math.floor((h - 22) / 2) + 21
    : y + h - 1 - Math.min(6, Math.max(0, h - 22));
  return [x + inset, Math.max(y, bottom - 21), x + w - 1 - inset, bottom];
}

function signedTap(rect, destination, command, signature) {
  const words = [...rect, NONE, NONE, destination, COMMAND, command,
    COMMAND + 1, command ? COOKIE : 0, COMMAND + 2, signature[0], COMMAND + 3, signature[1]];
  while (words.length < 23) words.push(NONE);
  return touchRecord(0x800b, words);
}

export function pageRecords(pageIndex, page, pageNumbers, signature) {
  const display = pageIndex === 0 ? displayRecord(3, leWords([7, 0, 0, 450, NONE, 0, 0])) : [];
  page.widgets.forEach((widget, i) => {
    if (widget.type !== 'value') return;
    const address = 0x0800 + (pageIndex * 32 + i) * 20;
    const alignment = widget.textAlign === 'center' ? 1 : 0;
    display.push(...displayRecord(1, [...leWords([address, 20, ...valueBox(widget)]),
      20, 20, 3, 0, alignment, 0, 0, 0, 255, 255, 0, 1]));
  });
  const touches = [];
  const localOnly = localPage(page);
  const regions = touchRegions(page.widgets).sort((a,b) => Number(a.index === null)-Number(b.index === null));
  const active = regions.some(region => region.index !== null);
  for (const {index, x, y, right, bottom} of regions) {
    if (index === null && (localOnly || (pageIndex && active))) continue;
    const rect = [x, y, right - 1, bottom - 1];
    const action = index === null ? {type:'none'} : page.widgets[index].action;
    if (action.type === 'native' && action.target === 'factory-menu') {
      touches.push(...signedTap(rect, 29, 0, signature));
    } else if (action.type === 'native') {
      const gif = action.target === 'gif';
      touches.push(...touchRecord(gif ? 0xc001 : 0x8001,
        [...rect, gif ? 0x60 : 0x20, NONE, NONE, gif ? NONE : NATIVE[action.target]]));
    } else if (action.type === 'page') {
      const target = pageNumbers.get(action.target);
      touches.push(...(pageIndex && target === PAGE_NUMBERS[0] ? touchRecord(0x8001, [...rect, 0x20, NONE, NONE, target]) :
        signedTap(rect, target, 0, signature)));
    } else {
      const command = index === null ? 0 : 0x5100 + pageIndex * 32 + index;
      touches.push(...signedTap(rect, NONE, command, signature));
    }
  }
  if (touches.length > 65535) throw new Error('Too many overlapping touch areas on “' + page.name + '”.');
  return {display:Uint8Array.from(display), touches:Uint8Array.from(touches),
    hasValues:page.widgets.some(widget => widget.type === 'value'),
    liveBoxes:page.widgets.filter(w => w.type === 'value').map(valueBox)};
}

export function resourceWriter(image, factorySources = []) {
  const view = new DataView(image.buffer, image.byteOffset, image.byteLength);
  // Keep the original Home display and touches before installing Studio's custom Home.
  let stockDisplay, stockTouches;
  if (factorySources.length) {
    const home = PAGE_TABLE + 12;
    const display = view.getUint32(home, true), touches = view.getUint32(home + 6, true);
    const dlen = view.getUint16(home + 4, true), tlen = view.getUint16(home + 10, true);
    if (dlen !== 204 || tlen !== 266) throw new Error('The verified factory Home menu is unavailable.');
    stockDisplay = image.slice(display, display + dlen);
    stockTouches = image.slice(touches, touches + tlen);
  }
  let cursor = view.getUint32(0x174, true);
  let hasSecondaryPage = false;
  let nextPressPair = 0;
  if (cursor !== ART_OFFSET) throw new Error('Unexpected factory artwork boundary.');
  function append(data, reserved = data.length) {
    const start = Math.ceil(cursor / 4) * 4;
    const end = start + reserved;
    if (data.length > reserved || end > 0x4000000 || image.subarray(start, end).some(Boolean)) {
      throw new Error('The new data exceeds the available factory allocation.');
    }
    image.set(data, start);
    cursor = end;
    return start;
  }
  function checkPage(number) {
    const page = PAGE_TABLE + 12 * number;
    if (number !== 1 && (view.getUint16(page + 4, true) || view.getUint16(page + 10, true)))
      throw new Error('The selected screen page slot is already in use.');
  }
  function writeRecords(number, display, touches) {
    const page = PAGE_TABLE + 12 * number;
    view.setUint32(page, append(display), true);
    view.setUint16(page + 4, display.length, true);
    view.setUint32(page + 6, append(touches), true);
    view.setUint16(page + 10, touches.length, true);
  }
  function writeIcon(index, pixels, width, height) {
    const art = append(pixels);
    for (let bank = 0; bank < 2; bank++) {
      const descriptor = ICON_TABLE + 12 * (569 * bank + index);
      if (view.getUint32(descriptor + 4, true) !== 0 ||
          view.getUint32(descriptor + 8, true) !== 0xff000000)
        throw new Error('The selected screen artwork slot is already in use.');
      view.setUint32(descriptor, art, true);
      view.setUint16(descriptor + 4, width, true);
      view.setUint16(descriptor + 6, height, true);
      view.setUint32(descriptor + 8, 0x02000000 | pixels.length, true);
    }
  }
  function writeBackground(number, pixels) {
    const descriptor = BACKGROUND_TABLE + 12 * number;
    if (view.getUint32(0x20, true) !== BACKGROUND_TABLE || view.getUint32(0x24, true) !== 30 ||
        view.getUint16(descriptor + 4, true) !== WIDTH || view.getUint16(descriptor + 6, true) !== HEIGHT ||
        view.getUint32(descriptor + 8, true) !== 0x10000000)
      throw new Error('The selected native page background slot is unavailable.');
    const background = encodePageBackground(pixels, WIDTH, HEIGHT);
    // Reserve a full raster so records have the same offsets on desktop and web.
    view.setUint32(descriptor, append(background, pixels.length), true);
    view.setUint32(descriptor + 8, 0x03000000 | background.length, true);
  }
  function buttonFeedback(touches, pixels, liveBoxes) {
    const rows = [];
    for (let at=0; at<touches.length; at+=3+touches[at+2]) {
      const original = touches.slice(at,at+3+touches[at+2]);
      const bytes = new DataView(original.buffer,original.byteOffset,original.byteLength);
      const word = n => bytes.getUint16(3+2*n,true);
      const assignment = bytes.getUint16(0,true) === 0x800b;
      const [left,top,right,bottom] = [word(0),word(1),word(2),word(3)];
      let textY = bottom+1;
      for (const [x,y,r,b] of liveBoxes)
        if (x<=right && left<=r && y<=bottom && top<=b) textY=Math.min(textY,Math.max(top,y));
      if ((assignment && word(6)===NONE && word(8)===0) || textY===top || nextPressPair===PRESS_PAIRS.length) {
        rows.push(...original);
        continue;
      }
      const w=right-left+1, h=textY-top, slot=PRESS_PAIRS[nextPressPair++];
      const face = new Uint8Array(w*h*2);
      for (let y=0; y<h; y++) {
        const start=((top+y)*WIDTH+left)*2;
        face.set(pixels.subarray(start,start+w*2),y*w*2);
      }
      writeIcon(slot,face,w,h);
      const data = new DataView(face.buffer), thickness=Math.min(3,Math.ceil(Math.min(w,h)/2));
      for (let y=0; y<h; y++) for (let x=0; x<w; x++)
        if (Math.min(x,y,w-1-x,h-1-y)<thickness) data.setUint16((y*w+x)*2,0xffe9,true);
      writeIcon(slot+1,face,w,h);
      const pressed = original.slice(), config = new DataView(pressed.buffer);
      config.setUint16(9,textY-1,true);
      const offset = assignment ? 11 : 13;
      config.setUint16(offset,slot,true);
      config.setUint16(offset+2,slot+1,true);
      rows.push(...pressed);
      if (textY<=bottom) {
        bytes.setUint16(5,textY,true);
        rows.push(...original);
      }
    }
    return rows.length<=65535 ? Uint8Array.from(rows) : touches;
  }
  return {
    writePage(index, pixels, {display, touches, hasValues, liveBoxes=[]}) {
      const number = PAGE_NUMBERS[index];
      checkPage(number);
      if (pixels.length !== WIDTH * HEIGHT * 2) throw new Error('Unexpected screen artwork dimensions.');
      if (index === 0) {
        writeIcon(450, pixels, WIDTH, HEIGHT);
        if (hasValues) writeHomeWallpaper(image, pixels, WIDTH, HEIGHT);
      } else {
        writeBackground(number, pixels);
        hasSecondaryPage = true;
      }
      const controls = buttonFeedback(touches, pixels, liveBoxes);
      writeRecords(number, display, controls);
    },
    writeFactoryMenu(signature) {
      if (!stockDisplay || !stockTouches) throw new Error('Choose a Factory menu button first.');
      checkPage(29);
      const buttons = factoryReturns(factorySources);
      writeBackground(29, new Uint8Array(WIDTH * HEIGHT * 2));
      writeIcon(453, returnStripPixels(buttons), RETURN_STRIP.width, RETURN_STRIP.height);
      const overlay = displayRecord(3, leWords([7, RETURN_STRIP.x, RETURN_STRIP.y, 453, NONE, 0, 0]));
      const back = buttons.flatMap(({index, rect}) => signedTap(rect, PAGE_NUMBERS[index], 0, signature));
      writeRecords(29, Uint8Array.of(...stockDisplay, ...overlay), Uint8Array.of(...stockTouches, ...back));
    },
    finish() {
      if (hasSecondaryPage || factorySources.length) {
        // Preserve each language's menu art while making incidental icon-zero draws transparent.
        const blank = append(new Uint8Array(2));
        for (const bank of [0, 1]) {
          const first = ICON_TABLE + 12 * 569 * bank, grid = first + 12 * FACTORY_GRID_ICON;
          if (view.getUint32(grid + 4, true) || view.getUint32(grid + 8, true) !== 0xff000000)
            throw new Error('The reserved factory grid icon is occupied.');
          image.copyWithin(grid, first, first + 12);
          view.setUint32(first, blank, true);
          view.setUint16(first + 4, 1, true);
          view.setUint16(first + 6, 1, true);
          view.setUint32(first + 8, 0x02000002, true);
        }
        const gridRecord = displayRecord(3, leWords([7,19,80,0,NONE,0,0]));
        const references = [[2,19], [3,19]];
        if (factorySources.length) references.push([29,14]);
        for (const [page, offset] of references) {
          const entry = PAGE_TABLE + 12 * page, start = view.getUint32(entry, true) + offset;
          if (offset + gridRecord.length > view.getUint16(entry + 4, true) ||
              !gridRecord.every((byte, i) => image[start + i] === byte))
            throw new Error('Unexpected factory grid display record.');
          view.setUint16(start + 11, FACTORY_GRID_ICON, true);
        }
      }
      view.setUint32(0x174, cursor, true);
    }
  };
}
