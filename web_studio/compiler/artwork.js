import {WIDTH, HEIGHT} from './records.js';
import {loadAsset} from '../assets.js';

function icon(ctx, lines, x, y, side) {
  if (!lines) throw new Error('Unknown widget icon.');
  ctx.save();
  ctx.translate(x, y);
  ctx.scale(side / 24, side / 24);
  ctx.lineWidth = 1.8;
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  ctx.beginPath();
  for (const points of lines) {
    ctx.moveTo(...points[0]);
    for (const point of points.slice(1)) ctx.lineTo(...point);
  }
  ctx.stroke();
  ctx.restore();
}

function button(ctx, w, icons) {
  let x = w.w / 2, y = w.h / 2;
  if (w.icon && w.textAlign === 'center') {
    const side = Math.min(24, w.w - 4, w.h - 4);
    const textLeft = (w.w - ctx.measureText(w.label).width) / 2;
    if (side > 0 && (!w.label || 4 + side + 4 <= textLeft)) {
      icon(ctx, icons[w.icon], w.label ? 4 : x - side / 2, y - side / 2, side);
    }
  } else if (w.icon) {
    const side = Math.min(24, Math.max(1, Math.min(w.w, w.h) - 4));
    if (w.h >= 70) {
      const top = (w.h - side - w.size - 8) / 2;
      icon(ctx, icons[w.icon], (w.w - side) / 2, top, side);
      y = top + side + 8 + w.size / 2;
    } else {
      const width = ctx.measureText(w.label).width;
      const left = (w.w - side - 8 - width) / 2;
      icon(ctx, icons[w.icon], left, (w.h - side) / 2, side);
      x = left + side + 8 + width / 2;
    }
  }
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(w.label, x, y);
}

function wrappedLabel(ctx, w) {
  const maxWidth = Math.max(1, w.w - 16);
  const lines = [];
  for (const paragraph of w.label.split('\n')) {
    let line = '';
    for (const word of paragraph.trim().split(/\s+/)) {
      const next = line ? line + ' ' + word : word;
      if (line && ctx.measureText(next).width > maxWidth) {
        lines.push(line);
        line = word;
      } else line = next;
    }
    lines.push(line);
  }
  const spacing = w.size + 2;
  const firstCenter = w.h / 2 - (lines.length - 1) * spacing / 2;
  ctx.textBaseline = 'middle';
  lines.forEach((text, i) => ctx.fillText(text, 8, firstCenter + i * spacing));
}

async function drawImage(ctx, widget) {
  const data = atob(widget.image.slice('data:image/png;base64,'.length));
  const png = new Blob([Uint8Array.from(data, c => c.charCodeAt(0))], {type:'image/png'});
  let bitmap;
  try {
    bitmap = await createImageBitmap(png);
    const scale = Math.min(widget.w / bitmap.width, widget.h / bitmap.height);
    const width = Math.max(1, Math.round(bitmap.width * scale));
    const height = Math.max(1, Math.round(bitmap.height * scale));
    ctx.imageSmoothingQuality = 'high';
    ctx.drawImage(bitmap, Math.floor((widget.w - width) / 2), Math.floor((widget.h - height) / 2), width, height);
  } catch {
    throw new Error('The PNG for “' + widget.label + '” could not be decoded.');
  } finally { bitmap?.close(); }
}

export async function renderPage(page) {
  const canvas = typeof OffscreenCanvas !== 'undefined'
    ? new OffscreenCanvas(WIDTH, HEIGHT) : document.createElement('canvas');
  canvas.width = WIDTH;
  canvas.height = HEIGHT;
  const ctx = canvas.getContext('2d', {alpha:false, willReadFrequently:true});
  if (!ctx) throw new Error('Studio needs a browser with 2D canvas support to draw the screen.');
  ctx.fillStyle = page.background;
  ctx.fillRect(0, 0, WIDTH, HEIGHT);
  const icons = page.widgets.some(w => w.icon) ? await loadAsset('icons') : {};
  for (const widget of page.widgets) {
    const {x, y, w, h, type, size, textColor, color, label} = widget;
    ctx.save();
    ctx.translate(x, y);
    ctx.beginPath();
    ctx.rect(0, 0, w, h);
    ctx.clip();
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.roundRect(0, 0, w, h, Math.min(12, Math.floor(w / 2), Math.floor(h / 2)));
    ctx.fill();
    ctx.fillStyle = textColor;
    ctx.strokeStyle = textColor;
    ctx.font = (type === 'button' ? 'bold ' : '') + size + 'px "Segoe UI", Arial, sans-serif';
    switch (type) {
      case 'button': button(ctx, widget, icons); break;
      case 'label': wrappedLabel(ctx, widget); break;
      case 'image': await drawImage(ctx, widget); break;
      case 'value':
        ctx.textBaseline = 'top';
        ctx.textAlign = widget.textAlign === 'center' ? 'center' : 'left';
        ctx.fillText(label, widget.textAlign === 'center' ? w / 2 : 8, 5);
        break;
    }
    ctx.restore();
  }
  const rgba = ctx.getImageData(0, 0, WIDTH, HEIGHT).data;
  const pixels = new Uint8Array(WIDTH * HEIGHT * 2);
  for (let src = 0, out = 0; src < rgba.length; src += 4, out += 2) {
    pixels[out] = (rgba[src + 1] & 0xf0) | (rgba[src + 2] >> 4);
    pixels[out + 1] = 0xf0 | (rgba[src] >> 4);
  }
  return pixels;
}
