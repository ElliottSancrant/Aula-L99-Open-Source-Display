import {crc16} from '../device/protocol.js';

// LT stores one RGB565 palette of up to 256 colors per chunk and up to 255 chunks.
const PALETTE_BYTES = 256 * 2;
const CHUNK_HEADER = 4 + PALETTE_BYTES;
const HOME_WALLPAPER = 0x04180000;
const WALLPAPER_HEADER = 11;

function colors565(pixels, reduced = false) {
  const colors = new Uint16Array(pixels.length / 2);
  for (let i = 0; i < colors.length; i++) {
    const r = pixels[2 * i + 1] & 15;
    const g = pixels[2 * i] >>> 4;
    const b = pixels[2 * i] & 15;
    if (reduced) {
      const r3 = r >>> 1, g3 = g >>> 1, b2 = b >>> 2;
      const red = (r3 << 2) | (r3 >>> 1);
      const green = (g3 << 3) | g3;
      const blue = (b2 << 3) | (b2 << 1) | (b2 >>> 1);
      colors[i] = (red << 11) | (green << 5) | blue;
    } else {
      const red = (r << 1) | (r >>> 3);
      const green = (g << 2) | (g >>> 2);
      const blue = (b << 1) | (b >>> 3);
      colors[i] = (red << 11) | (green << 5) | blue;
    }
  }
  return colors;
}

// Return raw palette indices once run encoding would use more space.
function encodeIndices(raw) {
  const packed = new Uint8Array(raw.length);
  let length = 0;
  for (let at = 0; at < raw.length;) {
    if (length + 2 > raw.length) return {data: raw, mode: 0};
    const color = raw[at];
    const limit = Math.min(at + 256, raw.length);
    let end = at + 1;
    while (end < limit && raw[end] === color) end++;
    packed[length++] = end - at - 1;
    packed[length++] = color;
    at = end;
  }
  return {data: packed.subarray(0, length), mode: 1};
}

function splitColors(colors) {
  const chunks = [];
  const indices = new Uint8Array(colors.length);
  for (let start = 0; start < colors.length;) {
    if (chunks.length === 255) return null;
    const palette = new Map();
    let end = start;
    for (; end < colors.length; end++) {
      const color = colors[end];
      let index = palette.get(color);
      if (index === undefined) {
        if (palette.size === 256) break;
        index = palette.size;
        palette.set(color, index);
      }
      indices[end] = index;
    }
    chunks.push({palette, ...encodeIndices(indices.subarray(start, end))});
    start = end;
  }
  return chunks;
}

export function encodePageBackground(pixels, width, height) {
  let chunks = splitColors(colors565(pixels));
  // High-entropy photos can exceed the one-byte chunk count. RGB332 always fits one palette.
  if (!chunks) chunks = splitColors(colors565(pixels, true));
  const tablesEnd = 12 + chunks.length * CHUNK_HEADER;
  const size = chunks.reduce((n, chunk) => n + chunk.data.length, tablesEnd);
  const bytes = new Uint8Array(size);
  const view = new DataView(bytes.buffer);
  bytes.set([0x4c, 0x54]); // LT
  view.setUint16(2, width, true);
  view.setUint16(4, height, true);
  bytes[6] = chunks.length;
  bytes[7] = 3;
  view.setUint32(8, size, true);
  let header = 12, payload = tablesEnd;
  for (const chunk of chunks) {
    view.setUint32(header, chunk.data.length | (chunk.mode << 24), true);
    for (const [color, index] of chunk.palette) view.setUint16(header + 4 + index * 2, color, true);
    bytes.set(chunk.data, payload);
    payload += chunk.data.length;
    header += CHUNK_HEADER;
  }
  return bytes;
}

export function writeHomeWallpaper(image, pixels, width, height) {
  const size = width * height * 2;
  const slot = image.subarray(HOME_WALLPAPER, HOME_WALLPAPER + WALLPAPER_HEADER + size);
  if (slot.length !== WALLPAPER_HEADER + size || slot.some(Boolean))
    throw new Error('The expected empty Home wallpaper slot is unavailable.');
  const view = new DataView(slot.buffer, slot.byteOffset, slot.byteLength);
  view.setUint32(0, size, true);
  view.setUint16(4, width, true);
  view.setUint16(6, height, true);
  colors565(pixels).forEach((word, i) => view.setUint16(WALLPAPER_HEADER + 2 * i, word, true));
  view.setUint16(9, crc16(slot.subarray(WALLPAPER_HEADER)), true);
}
