// Only these double-byte positions belong to GB2312, the stock LCD text encoding.
const rows = new Map([
  [0xa2, [[0xb1, 0xe2], [0xe5, 0xee], [0xf1, 0xfc]]],
  [0xa4, [[0xa1, 0xf3]]], [0xa5, [[0xa1, 0xf6]]],
  [0xa6, [[0xa1, 0xb8], [0xc1, 0xd8]]], [0xa7, [[0xa1, 0xc1], [0xd1, 0xf1]]],
  [0xa8, [[0xa1, 0xba], [0xc5, 0xe9]]], [0xa9, [[0xa4, 0xef]]],
  [0xd7, [[0xa1, 0xf9]]],
]);
let glyphs;

export function gb2312(char) {
  if (!glyphs) {
    const decoder = new TextDecoder('gbk');
    const table = new Map();
    const bytes = new Uint8Array(2);
    for (let row = 0xa1; row <= 0xf7; row++) {
      if (row >= 0xaa && row < 0xb0) continue;
      bytes[0] = row;
      for (const [first, last] of rows.get(row) || [[0xa1, 0xfe]]) {
        for (let col = first; col <= last; col++) {
          bytes[1] = col;
          const code = (row << 8) | col;
          // Two punctuation entries changed between GB2312 and GBK.
          const glyph = code === 0xa1a4 ? '・' : code === 0xa1aa ? '―' : decoder.decode(bytes);
          table.set(glyph, code);
        }
      }
    }
    table.set("·", 0xa1a4); // Stock glyph for the centered separator.
    glyphs = table;
  }
  return glyphs.get(char);
}
