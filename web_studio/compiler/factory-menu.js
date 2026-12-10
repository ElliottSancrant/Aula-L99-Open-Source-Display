// The stock icon grid ends at y=351 and the native volume bar starts at y=383.
export const RETURN_STRIP = {x:24, y:354, width:272, height:28};
const letters = {
  A:[14,17,17,31,17,17,17], B:[30,17,17,30,17,17,30], C:[14,17,16,16,16,17,14],
  E:[31,16,16,30,16,16,31], G:[14,17,16,23,17,17,14], H:[17,17,17,31,17,17,17],
  K:[17,18,20,24,20,18,17], M:[17,27,21,21,17,17,17], O:[14,17,17,17,17,17,14],
  P:[30,17,17,30,16,16,16], '2':[14,17,1,2,4,8,31], ' ':[0,0,0,0,0,0,0],
};

export function factoryMenuSources(pages) {
  const sources = [];
  for (let i = 0; i < pages.length; i++) {
    if (pages[i].widgets.some(w => w.type === 'button' && w.action.type === 'native' &&
      w.action.target === 'factory-menu')) sources.push(i);
  }
  return sources;
}

export function factoryReturns(sources) {
  const {x, y, width, height} = RETURN_STRIP;
  const two = sources.length === 2;
  return sources.map((index, order) => {
    const left = x + order * 140;
    return {index, label:two ? (index === 0 ? 'HOME' : 'PAGE 2') : 'BACK',
      rect:[left, y, left + (two ? 132 : width) - 1, y + height - 1]};
  });
}

export function returnStripPixels(buttons) {
  const {x, width, height} = RETURN_STRIP;
  const pixels = new Uint8Array(width * height * 2);
  const view = new DataView(pixels.buffer);
  const put = (col, row, color) => view.setUint16((row * width + col) * 2, color, true);
  for (const {rect, label} of buttons) {
    const left = rect[0] - x, right = rect[2] - x;
    for (let row = 0; row < height; row++) {
      for (let col = left; col <= right; col++) {
        const edge = row === 0 || row === height - 1 || col === left || col === right;
        put(col, row, edge ? 0xf579 : 0xf234);
      }
    }
    const textWidth = (label.length * 6 - 1) * 3;
    const start = left + Math.floor((right - left + 1 - textWidth) / 2);
    for (let i = 0; i < label.length; i++) {
      const glyph = letters[label[i]];
      for (let row = 0; row < glyph.length; row++) {
        for (let col = 0; col < 5; col++) {
          if (!(glyph[row] & (16 >>> col))) continue;
          const px = start + i * 18 + col * 3, py = 3 + row * 3;
          for (let dy = 0; dy < 3; dy++)
            for (let dx = 0; dx < 3; dx++) put(px + dx, py + dy, 0xffff);
        }
      }
    }
  }
  return pixels;
}
