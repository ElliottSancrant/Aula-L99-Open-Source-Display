import {PAGE, COMMAND, TEXT_WORDS, valueAddress, bounded} from './protocol.js';
import {gb2312} from './font.js';
import {localPage} from '../model.js';

const PAGES = [1, 24, 29];
const COOKIE = 0x5354;
const HOST_ACTIONS = new Set(['counter', 'event', 'url', 'steam', 'discord', 'app', 'focus', 'media']);
// Glyph advances from stock 20-pixel LCD font 3, ASCII space through tilde.
const WIDTHS = '0604060a09110d030505080a0506030809090a0a0b0a090a090903050a0a0a08120d0a0c0b09090c0b03090c090d0b0d0a0e0b0a0c0b0c110c0c0b050705090b050909090a09080b0904060a040f090a090a070908090b100a0b090502050a'
  .match(/../g).map(n => parseInt(n, 16));

function word(bytes, offset = 0) { return (bytes[offset] << 8) | bytes[offset + 1]; }
function same(a, b) { return a?.length === b.length && b.every((byte, i) => byte === a[i]); }

export function lcdText(value, availableWidth) {
  const bytes = new Uint8Array(TEXT_WORDS * 2);
  const printable = String(value).slice(0, 200).trim().replace(/\s+/gu, ' ');
  let width = 0, index = 0;
  for (const char of printable) {
    const ascii = char.charCodeAt(0);
    if (ascii < 32 || ascii === 127) continue;
    const code = ascii < 127 ? ascii : gb2312(char) ?? 63;
    const wide = code > 255;
    width += wide ? 20 : WIDTHS[code - 32];
    if (index + (wide ? 2 : 1) > bytes.length - 2 || width > availableWidth) break;
    if (wide) bytes[index++] = code >>> 8;
    bytes[index++] = code & 255;
  }
  return bytes;
}

function clock(format, now) {
  const pad = n => String(n).padStart(2, '0');
  if (format === 'date') return [now.getFullYear(), pad(now.getMonth() + 1), pad(now.getDate())].join('-');
  const parts = [now.getHours(), now.getMinutes()];
  if (format === 'HH:mm:ss') parts.push(now.getSeconds());
  return parts.map(pad).join(':');
}

export class Session {
  constructor(project, signature, readValue) {
    this.project = project;
    this.signature = signature;
    this.readValue = readValue;
    this.pendingFiles = new Map();
    this.counters = new Map();
    this.page = undefined;
    this.reset();
  }

  reset() {
    this.pendingTouch = undefined;
    this.ignoredTouch = undefined;
    this.sent = new Map();
    this.unchecked = new Set();
    this.cursor = 0;
    this.writesSinceCheck = 0;
  }

  async value(widget, now, pollFiles) {
    const {type, target} = widget.source;
    if (type === 'clock') return clock(target, now);
    if (type === 'counter') return String(this.counters.get(target) || 0);
    if (type !== 'text' && type !== 'json') return 'Desktop only';
    if (!this.readValue) return 'Choose file';
    // A slow local provider gets at most one outstanding request per widget.
    if (!this.pendingFiles.has(widget)) {
      const task = Promise.resolve().then(() => this.readValue(structuredClone(widget), pollFiles))
        .then(v => typeof v === 'string' ? v : 'Unavailable', () => 'Unavailable')
        .finally(() => this.pendingFiles.delete(widget));
      this.pendingFiles.set(widget, task);
    }
    return bounded(this.pendingFiles.get(widget), 700, 'File read timed out').catch(() => 'Unavailable');
  }

  async values(screen, pageIndex, widgets) {
    const now = new Date();
    const pollFiles = new Map(); // Fields bound to the same feed can share one file snapshot.
    const slots = widgets.map((widget, index) => ({widget, index})).filter(s => s.widget.type === 'value');
    if (!slots.length) return;
    const items = await Promise.all(slots.map(async ({widget, index}) =>
      [valueAddress(pageIndex, index), lcdText(await this.value(widget, now, pollFiles), widget.w - 16)]));
    const values = new Map(items);
    const ordered = items.slice(this.cursor).concat(items.slice(0, this.cursor));
    const changed = ordered.find(([addr, data]) => !same(this.sent.get(addr), data));
    const check = [...this.unchecked].find(addr => same(this.sent.get(addr), values.get(addr)));
    if (check !== undefined && (!changed || this.writesSinceCheck >= items.length)) {
      if (!same(await screen.read(check, TEXT_WORDS), values.get(check))) this.sent.delete(check);
      this.unchecked.delete(check);
      this.writesSinceCheck = 0;
    } else if (changed) {
      const [addr, data] = changed;
      await screen.setValue(addr, data);
      this.sent.set(addr, data);
      this.unchecked.add(addr);
      this.writesSinceCheck++;
      this.cursor = (items.indexOf(changed) + 1) % items.length;
    }
  }

  async poll(screen) {
    const page = word(await screen.read(PAGE, 1));
    const firstPoll = this.page === undefined;
    if (this.page !== page) {
      this.reset();
      this.page = page;
    }
    const pageIndex = PAGES.indexOf(page);
    const design = this.project.pages[pageIndex];
    if (!design) return {status: page === 26 ? 'Connected · idle clock' : 'Connected · built-in page'};
    if (localPage(design)) return {status: 'Connected · ' + design.name, pageId: design.id};
    const box = await screen.read(COMMAND, 4);
    if (word(box, 4) !== this.signature[0] || word(box, 6) !== this.signature[1]) {
      this.reset();
      return {status: 'Waiting for the matching installed project. Tap a Studio button or the Home background.'};
    }
    const command = word(box), cookie = word(box, 2);
    const widget = design.widgets[command - (0x5100 + pageIndex * 32)];
    const current = cookie === COOKIE && HOST_ACTIONS.has(widget?.action?.type)
      ? widget : undefined;
    const cleared = command === 0 && cookie === 0;
    const confirmed = this.pendingTouch && this.pendingTouch !== current && (cleared || current);
    const ready = confirmed ? this.pendingTouch : undefined;
    const oldTouch = firstPoll || (current !== undefined && this.ignoredTouch === current);
    this.ignoredTouch = oldTouch ? current : undefined;
    this.pendingTouch = undefined;
    if (current) {
      await screen.clearTouch();
      if (!oldTouch) this.pendingTouch = current;
    } else if (!ready && cleared) {
      await this.values(screen, pageIndex, design.widgets);
    }
    return {status: 'Connected · ' + design.name, ready, pageId: design.id};
  }

  dispatch(widget, page) {
    const {type, target} = widget.action;
    const event = {type: 'unsupported', page, widget: widget.id, label: widget.label, target};
    if (type === 'counter') {
      const value = (this.counters.get(target) || 0) + 1;
      this.counters.set(target, value);
      return {...event, type, value};
    }
    if (type === 'event' && widget.type === 'button') {
      if (target === 'codex.threads.next' || target === 'codex.threads.previous') {
        this.cursor = 0;
        this.writesSinceCheck = 0;
      }
      return {...event, type};
    }
    if (type === 'url' || type === 'discord' || type === 'steam') {
      const url = type === 'steam' ? 'https://store.steampowered.com/app/' + target + '/' :
        (target || 'https://discord.com/channels/@me');
      return {...event, type: 'link', url};
    }
    return event;
  }
}
