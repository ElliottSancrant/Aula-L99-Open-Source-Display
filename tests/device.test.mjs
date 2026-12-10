import test from 'node:test';
import assert from 'node:assert/strict';
import {Session, lcdText} from '../studio/web_studio/device/runtime.js';
import {COMMAND, PAGE, USB_FILTER, withScreen, valueAddress, frame, draining} from '../studio/web_studio/device/protocol.js';
import {connectDevice} from '../studio/web_studio/device/index.js';
import {projectSignature, validateProject} from '../studio/web_studio/model.js';

const words = (...values) => Uint8Array.from(values.flatMap(v => [v >>> 8, v & 255]));
const sig = [0xaa11, 0xbeef];
function widget(type, id, definition) {
  const w = {id, type, label: id, x: 0, y: 0, w: 200, h: 50};
  return {...w, [type === 'value' ? 'source' : 'action']: definition};
}
const project = validateProject({version: 1, name: 'Test board', pages: [
  {id: 'home', name: 'Home', widgets: [
    widget('button', 'increment', {type: 'counter', target: 'Score'}),
    widget('value', 'score', {type: 'counter', target: 'Score'}),
    widget('button', 'tag', {type: 'event', target: 'Game mark'}),
    widget('button', 'music', {type: 'media', target: 'mute'}),
    widget('button', 'steam', {type: 'steam', target: '400'}),
    widget('button', 'chat', {type: 'discord', target: ''}),
  ]},
  {id: 'more', name: 'More', widgets: [widget('value', 'date', {type: 'clock', target: 'date'})]},
]});

class FakeScreen {
  constructor() {
    this.page = 1;
    this.box = words(0, 0, ...sig);
    this.values = new Map();
    this.reads = [];
    this.writes = [];
    this.hold = false;
  }
  touch(index) { this.box = words(0x5100 + index, 0x5354, ...sig); }
  async read(addr, count) {
    this.reads.push([addr, count]);
    if (addr === PAGE) return words(this.page);
    if (addr === COMMAND) return this.box;
    return this.values.get(addr) || new Uint8Array(count * 2);
  }
  async clearTouch() {
    this.writes.push(COMMAND);
    if (!this.hold) this.box = words(0, 0, ...sig);
  }
  async setValue(addr, bytes) { this.writes.push(addr); this.values.set(addr, bytes); }
}

test('idle, stock and nonmatching layouts receive only permitted reads', async () => {
  const state = new Session(project, sig);
  const screen = new FakeScreen();
  for (const p of [26, 21, 29]) {
    screen.page = p;
    await state.poll(screen);
  }
  assert.deepEqual(screen.reads, [[PAGE, 1], [PAGE, 1], [PAGE, 1]]);
  screen.page = 1;
  screen.box = words(0x5100, 0x5354, sig[0], 0xf);
  const result = await state.poll(screen);
  assert.match(result.status, /matching installed project/);
  assert.deepEqual(screen.writes, []);
  assert.equal(result.ready, undefined);
});

test('a held touch dispatches only after a later poll confirms clear, once', async () => {
  const state = new Session(project, sig);
  const screen = new FakeScreen();
  await state.poll(screen);
  assert.deepEqual(screen.writes, [valueAddress(0, 1)]);
  screen.touch(0);
  screen.hold = true;
  for (let i = 0; i < 4; i++) assert.equal((await state.poll(screen)).ready, undefined);
  screen.hold = false;
  assert.equal((await state.poll(screen)).ready, undefined);
  const {ready, pageId} = await state.poll(screen);
  assert.deepEqual(state.dispatch(ready, pageId), {
    type: 'counter', target: 'Score', value: 1, label: 'increment', page: 'home', widget: 'increment'});
  assert.equal((await state.poll(screen)).ready, undefined);
  assert.equal(screen.values.get(valueAddress(0, 1))[0], 49);
  screen.page = 26;
  await state.poll(screen);
  screen.page = 1;
  await state.poll(screen);
  assert.equal(screen.values.get(valueAddress(0, 1))[0], 49);
});

test('stale pre-connect actions, unknown replacement cookies and page changes are discarded', async () => {
  const state = new Session(project, sig), screen = new FakeScreen();
  screen.touch(0);
  await state.poll(screen);
  assert.equal((await state.poll(screen)).ready, undefined);
  screen.touch(0);
  await state.poll(screen);
  screen.box = words(42, 43, ...sig);
  assert.equal((await state.poll(screen)).ready, undefined);
  screen.touch(2);
  await state.poll(screen);
  screen.page = 24;
  assert.equal((await state.poll(screen)).ready, undefined);
  screen.page = 1;
  assert.equal((await state.poll(screen)).ready, undefined);
});

test('a newer valid touch confirms the prior action and each event names its widget', async () => {
  const state = new Session(project, sig), screen = new FakeScreen();
  await state.poll(screen);
  screen.touch(5);
  await state.poll(screen);
  screen.touch(2);
  let result = await state.poll(screen);
  assert.deepEqual(state.dispatch(result.ready, result.pageId), {
    type: 'link', label: 'chat', target: '', widget: 'chat', page: 'home', url: 'https://discord.com/channels/@me'});
  result = await state.poll(screen);
  assert.equal(state.dispatch(result.ready, result.pageId).type, 'event');
  assert.equal(state.dispatch(project.pages[0].widgets[3], 'home').type, 'unsupported');
  assert.equal(state.dispatch(project.pages[0].widgets[4], 'home').url, 'https://store.steampowered.com/app/400/');
});

test('one field operation per poll, with separate readback and mismatch repair', async () => {
  const widgets = Array.from({length: 6}, (_, i) => widget('value', 'v' + i, {type: 'counter', target: 'score'}));
  const state = new Session({pages: [{id: 'home', name: 'Home', widgets}]}, sig), screen = new FakeScreen();
  for (let i = 0; i < widgets.length; i++) {
    await state.poll(screen);
    assert.equal(screen.writes.length, i + 1);
    assert.equal(screen.writes[i], valueAddress(0, i));
  }
  screen.values.delete(valueAddress(0, 0));
  screen.writes.length = screen.reads.length = 0;
  await state.poll(screen);
  assert.deepEqual(screen.reads, [[PAGE, 1], [COMMAND, 4], [valueAddress(0, 0), 20]]);
  assert.deepEqual(screen.writes, []);
  await state.poll(screen);
  assert.deepEqual(screen.writes, [valueAddress(0, 0)]);
});

test('files are read only on matching visible pages and encoded into fixed-size display fields', async () => {
  const widgets = ['text', 'json', 'running'].map(t => widget('value', t, {type: t, target: t}));
  const calls = [];
  const state = new Session({pages: [{id: 'home', name: 'Home', widgets}]}, sig,
    async w => { calls.push(w.id); if (w.id === 'json') throw new Error('Lost permission'); return 'Score\n42'; });
  const screen = new FakeScreen();
  screen.box = words(0, 0, 0, 0);
  await state.poll(screen);
  assert.deepEqual(calls, []);
  screen.box = words(0, 0, ...sig);
  await state.poll(screen);
  assert.deepEqual(calls.sort(), ['json', 'text']);
  await state.poll(screen);
  await state.poll(screen);
  const rendered = Array.from(screen.values.values(), bytes => new TextDecoder().decode(bytes).replace(/\0+$/, ''));
  assert.deepEqual(rendered, ['Score 42', 'Unavailable', 'Desktop only']);
  assert.equal(lcdText('ABC', 13)[1], 0);
  assert.deepEqual([...lcdText('猫A', 100).subarray(0, 4)], [0xc3, 0xa8, 65, 0]);
  assert.deepEqual([...lcdText('猫A', 19).subarray(0, 2)], [0, 0]);
  assert.deepEqual([...lcdText('🐱A', 100).subarray(0, 3)], [63, 65, 0]);
  assert.deepEqual([...lcdText('・―', 100).subarray(0, 4)], [0xa1, 0xa4, 0xa1, 0xaa]);
  assert.deepEqual([...lcdText('1·2', 100).subarray(0, 5)], [49, 0xa1, 0xa4, 50, 0]);
});

test('a visible poll gives file widgets a shared snapshot cache and the next poll gets a fresh cache', async () => {
  const widgets = ['name', 'status'].map(key => widget('value', key, {type: 'json', target: 'Codex status', key}));
  let revision = 0;
  const observed = [];
  const state = new Session({pages: [{id: 'home', name: 'Home', widgets}]}, sig, async (w, cache) => {
    if (!cache.has(w.source.target)) cache.set(w.source.target, ++revision);
    const text = w.source.key + cache.get(w.source.target);
    observed.push(text);
    return text;
  });
  const screen = new FakeScreen();
  for (let i = 1; i <= 2; i++) {
    await state.poll(screen);
    assert.equal(i, revision);
    assert.deepEqual(observed.splice(0), ['name' + i, 'status' + i]);
    assert.equal(screen.writes.length, i);
  }
});

class FakePort {
  constructor(handle = () => Uint8Array.from(Buffer.from('5aa50903700000010001b330', 'hex'))) {
    this.handle = handle;
    this.opens = this.closes = 0;
    this.frames = [];
  }
  getInfo() { return {...USB_FILTER}; }
  async open(options) {
    this.opens++;
    assert.deepEqual(options, {baudRate: 115200, dataBits: 8, stopBits: 1, parity: 'none',
      flowControl: 'none', bufferSize: 4096});
    this.readable = new ReadableStream({start: controller => { this.input = controller; }});
    this.writable = new WritableStream({write: bytes => {
      this.frames.push(new Uint8Array(bytes));
      const reply = this.handle(bytes);
      if (reply?.length) {
        this.input.enqueue(reply.subarray(0, 2));
        this.input.enqueue(reply.subarray(2));
      }
    }});
  }
  async setSignals(flags) { assert.deepEqual(flags, {dataTerminalReady: false, requestToSend: false}); }
  async close() {
    assert.equal(this.readable.locked || this.writable.locked, false);
    this.closes++;
  }
}

test('strict normal-mode framing accepts fragmented captured reply and unexpected ACK before reply', async () => {
  const pageReply = Uint8Array.from(Buffer.from('5aa50903700000010001b330', 'hex'));
  const port = new FakePort(() => Uint8Array.of(...frame([0x10, 0xff]), ...pageReply));
  await withScreen(port, new AbortController().signal, async screen => {
    assert.deepEqual(await screen.read(PAGE, 1), words(1));
    await assert.rejects(screen.read(0xffff, 1), /Invalid Studio read/);
    await assert.rejects(screen.setValue(PAGE, new Uint8Array(40)), /Invalid Studio value/);
  });
  assert.equal(port.frames.length, 1);
  assert.deepEqual(port.frames[0], frame([3, 0x70, 0, 0, 1]));
  assert.equal(port.closes, 1);
});

test('malformed reply, wrong echo, device silence and in-flight abort release stream locks', async () => {
  const invalid = [
    [Uint8Array.of(0, 0, 4), /header/],
    [Uint8Array.from(Buffer.from('5aa50903700000010001b331', 'hex')), /checksum/],
    [frame([3, 0x70, 1, 0, 1, 0, 1]), /different/],
    [null, /did not reply/],
  ];
  for (const [reply, error] of invalid) {
    const port = new FakePort(() => reply);
    await assert.rejects(withScreen(port, new AbortController().signal, s => s.read(PAGE, 1)), error);
    assert.equal(port.opens, port.closes);
    assert.equal(port.frames.length, 1);
  }
  const controller = new AbortController();
  const port = new FakePort(() => { queueMicrotask(() => controller.abort(new Error('Stop now'))); });
  await assert.rejects(withScreen(port, controller.signal, s => s.read(PAGE, 1)), /Stop now/);
  assert.equal(port.closes, 1);
});

test('cancel during an outstanding port.open closes its eventual success and prevents racing a second open', async () => {
  let finishOpen;
  const port = {close: async () => { port.closed = true; }, open: () => new Promise(resolve => { finishOpen = resolve; })};
  const controller = new AbortController();
  const first = withScreen(port, controller.signal, () => assert.fail('late open cannot poll'));
  controller.abort(new Error('Canceled during open'));
  await assert.rejects(first, /Canceled during open/);
  await assert.rejects(withScreen(port, new AbortController().signal, () => {}), /still closing/);
  finishOpen();
  await draining(port);
  assert.equal(port.closed, true);
  assert.equal(draining(port), undefined);
});

test('normal entry point requires user selection, checks USB identity, probes and stops promptly', async t => {
  let selected = new FakePort(), chooser = 0;
  const serial = new EventTarget();
  serial.requestPort = async options => { chooser++; assert.deepEqual(options, {filters: [USB_FILTER]}); return selected; };
  Object.defineProperty(globalThis, 'isSecureContext', {value: true, configurable: true});
  Object.defineProperty(navigator, 'serial', {value: serial, configurable: true});
  let busyInAnotherTab = true, held = false;
  Object.defineProperty(navigator, 'locks', {value: {request: async (name, options, callback) => {
    assert.equal(name, 'l99-studio-display');
    assert.equal(options.ifAvailable, true);
    if (busyInAnotherTab) return callback(null);
    held = true;
    try { return await callback({name}); }
    finally { held = false; }
  }}, configurable: true});
  t.after(() => { delete globalThis.isSecureContext; delete navigator.serial; delete navigator.locks; });
  selected.getInfo = () => ({usbVendorId: 1, usbProductId: 2});
  await assert.rejects(connectDevice(project), /Select the AULA/);
  assert.equal(selected.opens, 0);
  const signature = await projectSignature(project);
  selected = new FakePort(bytes => {
    const query = bytes.slice(3, -2);
    return frame([...query, ...(query[1] === 0x70 ? words(1) : words(0, 0, ...signature))]);
  });
  await assert.rejects(connectDevice(project), /Another Studio tab/);
  assert.equal(selected.opens, 0);
  busyInAnotherTab = false;
  const states = [];
  const connecting = connectDevice(project, {onStatus: s => states.push(s)});
  assert.equal(chooser, 3, 'requestPort must run before the first await');
  const handle = await connecting;
  await assert.rejects(connectDevice(project), /Disconnect the current/);
  assert.equal(handle.connected, true);
  assert.equal(handle.status, 'Connected · Home');
  assert.equal(selected.frames.length, 3);
  assert.equal(held, true, 'keep Web Lock between serial polls');
  await handle.disconnect();
  assert.equal(handle.connected, false);
  assert.equal(states.at(-1), 'Disconnected');
  assert.equal(selected.closes, selected.opens);
  await handle.closed;
  assert.equal(held, false);
});
