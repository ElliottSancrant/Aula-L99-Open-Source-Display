// Normal-mode L99 LCD registers used by Studio. This transport has no flash commands.
export const PAGE = 0x7000;
export const COMMAND = 0x0600;
export const TEXT_WORDS = 20;
export const USB_FILTER = Object.freeze({usbVendorId: 0xeeef, usbProductId: 0x268a});
const FIRST_VALUE = 0x0800;
const drainingPorts = new WeakMap();

export function draining(port) { return drainingPorts.get(port); }

function finishInBackground(port, promise) {
  const cleanup = promise.catch(() => {}).finally(() => {
    if (drainingPorts.get(port) === cleanup) drainingPorts.delete(port);
  });
  drainingPorts.set(port, cleanup);
}

export function valueAddress(page, slot) {
  return FIRST_VALUE + (page * 32 + slot) * TEXT_WORDS;
}

function valueSlot(addr) {
  return Number.isInteger(addr) && addr >= FIRST_VALUE && addr <= valueAddress(2, 31) &&
    (addr - FIRST_VALUE) % TEXT_WORDS === 0;
}

export function crc16(bytes) {
  let crc = 0xffff;
  for (const byte of bytes) {
    crc ^= byte;
    for (let i = 0; i < 8; i++) crc = (crc >>> 1) ^ ((crc & 1) ? 0xa001 : 0);
  }
  return crc;
}

export function frame(body) {
  const crc = crc16(body);
  return Uint8Array.of(0x5a, 0xa5, body.length + 2, ...body, crc & 255, crc >>> 8);
}

export function delay(ms, signal) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(signal.reason);
    const timer = setTimeout(() => { signal?.removeEventListener('abort', abort); resolve(); }, ms);
    function abort() { clearTimeout(timer); reject(signal.reason); }
    signal?.addEventListener('abort', abort, {once: true});
  });
}

export async function bounded(promise, ms, message, signal) {
  let timer;
  let abort;
  const interrupt = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error(message)), ms);
    abort = () => reject(signal.reason);
    if (signal?.aborted) abort();
    else signal?.addEventListener('abort', abort, {once: true});
  });
  try { return await Promise.race([promise, interrupt]); }
  finally { clearTimeout(timer); signal?.removeEventListener('abort', abort); }
}

class Screen {
  constructor(reader, writer, signal) {
    this.reader = reader;
    this.writer = writer;
    this.signal = signal;
    this.nextTransfer = 0;
    this.buffer = new Uint8Array();
  }

  async send(body) {
    const remaining = this.nextTransfer - performance.now();
    if (remaining > 0) await delay(remaining, this.signal);
    this.signal.throwIfAborted();
    await bounded(this.writer.write(frame(body)), 5000, 'The L99 USB write timed out.', this.signal);
    this.nextTransfer = performance.now() + 180;
  }

  async bytes(count, deadline) {
    while (this.buffer.length < count) {
      this.signal.throwIfAborted();
      const remaining = deadline - performance.now();
      if (remaining <= 0) throw new Error('The L99 display did not reply in normal wired mode.');
      const {value, done} = await bounded(this.reader.read(), remaining,
        'The L99 display did not reply in normal wired mode.', this.signal);
      if (done) throw new Error('The L99 closed its display connection.');
      if (!value?.length || value.length > 4096) throw new Error('Unexpected L99 USB data.');
      const combined = new Uint8Array(this.buffer.length + value.length);
      combined.set(this.buffer);
      combined.set(value, this.buffer.length);
      this.buffer = combined;
    }
    const result = this.buffer.slice(0, count);
    this.buffer = this.buffer.subarray(count);
    return result;
  }

  async read(addr, count) {
    if (!((addr === PAGE && count === 1) || (addr === COMMAND && count === 4) ||
          (valueSlot(addr) && count === TEXT_WORDS))) throw new Error('Invalid Studio read.');
    const request = Uint8Array.of(3, addr >>> 8, addr & 255, 0, count);
    await this.send(request);
    const deadline = performance.now() + 1500;
    while (true) {
      const [a, b, size] = await this.bytes(3, deadline);
      if (a !== 0x5a || b !== 0xa5 || size < 3 || size > 64) throw new Error('Unexpected L99 reply header.');
      const packet = await this.bytes(size, deadline);
      const reply = packet.subarray(0, -2);
      if (crc16(reply) !== (packet[size - 2] | packet[size - 1] << 8)) throw new Error('L99 reply checksum failed.');
      if ((reply[0] === 0x10 || reply[0] === 3) && reply[1] === 0xff && reply.length === 2) continue;
      if (reply.length !== request.length + count * 2 || !request.every((b, i) => reply[i] === b)) {
        throw new Error('The L99 replied to a different display request.');
      }
      this.nextTransfer = performance.now() + 180;
      return reply.subarray(request.length);
    }
  }

  async clearTouch() {
    await this.send(Uint8Array.of(0x10, COMMAND >>> 8, COMMAND & 255, 0, 0, 0, 0));
  }

  async setValue(addr, bytes) {
    if (!valueSlot(addr) || !(bytes instanceof Uint8Array) || bytes.length !== TEXT_WORDS * 2) {
      throw new Error('Invalid Studio value field.');
    }
    await this.send(Uint8Array.of(0x10, addr >>> 8, addr & 255, ...bytes));
  }
}

// The tested desktop transport closes the port between polls, with DTR/RTS low.
export async function withScreen(port, signal, use) {
  signal.throwIfAborted();
  if (draining(port)) throw new Error('The previous serial request is still closing. Reconnect the keyboard.');
  const opening = port.open({baudRate: 115200, dataBits: 8, stopBits: 1, parity: 'none',
    flowControl: 'none', bufferSize: 4096});
  try {
    await bounded(opening, 5000, 'The browser timed out opening the L99 port. Reconnect the keyboard.', signal);
  } catch (error) {
    // Web Serial has no cancellation for open(). Close a late success before allowing reuse.
    finishInBackground(port, opening.then(() => port.close()));
    throw error;
  }
  let reader, writer, failed = false;
  try {
    signal.throwIfAborted();
    await bounded(port.setSignals({dataTerminalReady: false, requestToSend: false}),
      3000, 'Could not configure the L99 serial control lines.', signal);
    reader = port.readable.getReader();
    writer = port.writable.getWriter();
    return await use(new Screen(reader, writer, signal));
  } catch (error) {
    failed = true;
    throw error;
  } finally {
    if (failed) {
      // Break a timed-out stream operation before releasing its lock.
      await bounded(Promise.allSettled([reader?.cancel(), writer?.abort()]),
        1500, 'Timed out stopping the serial streams.').catch(() => {});
    }
    reader?.releaseLock();
    writer?.releaseLock();
    const closing = port.close();
    try { await bounded(closing, 5000, 'The browser could not close the L99 port. Reconnect the keyboard.'); }
    catch (error) { finishInBackground(port, closing); throw error; }
  }
}
