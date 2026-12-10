// Read AULA's original screen assets as data. Only selected, bounded ranges
// from the screen package are retained; executable code is never loaded.
export const STOCK_SIZE = 127599044;
export const STOCK_HASH = '4cb3fa5c77eea973a2b62ca61873f071692694f4c9a1832507fe2c8c9ba582b4';
const SCREEN_PACKAGE_SIZE = 194946048;
const RESOURCE_OFFSET = 0x03fdd1b4;
const MIB = 1024 * 1024;

export async function sha256(bytes) {
  if (!globalThis.crypto?.subtle) throw new Error('Open Studio over HTTPS or localhost to verify the resource file.');
  const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
  return Array.from(digest, byte => byte.toString(16).padStart(2, '0')).join('');
}

async function viewSlice(file, begin, size) {
  if (begin < 0 || size < 0 || begin + size > file.size) throw new Error('The factory ZIP is incomplete.');
  return new DataView(await file.slice(begin, begin + size).arrayBuffer());
}

async function screenMember(file) {
  if (file.size < 22 || file.size > 64 * MIB) throw new Error('Choose the original AULA May 2026 reset ZIP.');
  const tailSize = Math.min(file.size, 65557);
  const tail = await viewSlice(file, file.size - tailSize, tailSize);
  let end = tailSize - 22;
  while (end >= 0) {
    if (tail.getUint32(end, true) === 0x06054b50 && end + 22 + tail.getUint16(end + 20, true) === tailSize) break;
    end--;
  }
  if (end < 0) throw new Error('The selection is not the supported AULA ZIP or factory BIN.');
  const count = tail.getUint16(end + 10, true);
  const dirSize = tail.getUint32(end + 12, true);
  const dirStart = tail.getUint32(end + 16, true);
  if (tail.getUint32(end + 4, true) !== 0 || tail.getUint16(end + 8, true) !== count ||
      count > 64 || dirSize > 131072 || dirStart + dirSize > file.size - tailSize + end) {
    throw new Error('Unexpected directory in the factory ZIP.');
  }
  const dir = await viewSlice(file, dirStart, dirSize);
  let pos = 0, total = 0, member = null;
  for (let index = 0; index < count; index++) {
    if (pos + 46 > dirSize || dir.getUint32(pos, true) !== 0x02014b50) throw new Error('Invalid factory ZIP directory.');
    const size = dir.getUint32(pos + 24, true);
    total += size;
    if (size === SCREEN_PACKAGE_SIZE) {
      if (member) throw new Error('The ZIP contains multiple screen packages.');
      member = {
        flags: dir.getUint16(pos + 8, true), method: dir.getUint16(pos + 10, true),
        compressedSize: dir.getUint32(pos + 20, true), localOffset: dir.getUint32(pos + 42, true)
      };
    }
    pos += 46 + dir.getUint16(pos + 28, true) + dir.getUint16(pos + 30, true) + dir.getUint16(pos + 32, true);
  }
  if (!member || pos !== dirSize || total > 256 * MIB) throw new Error('Choose the supported L99 May 2026 reset ZIP.');
  const local = await viewSlice(file, member.localOffset, 30);
  if (local.getUint32(0, true) !== 0x04034b50 || (member.flags & 1) ||
      local.getUint16(6,true) !== member.flags || local.getUint16(8,true) !== member.method ||
      ![0, 8].includes(member.method)) throw new Error('Unsupported factory ZIP entry.');
  const offset = member.localOffset + 30 + local.getUint16(26,true) + local.getUint16(28,true);
  if (offset + member.compressedSize > dirStart) throw new Error('Truncated screen package in the factory ZIP.');
  return {payload:file.slice(offset, offset + member.compressedSize), method:member.method};
}

function limitedStream(blob) {
  let offset = 0;
  return new ReadableStream({
    async pull(controller) {
      if (offset === blob.size) { controller.close(); return; }
      const bytes = new Uint8Array(await blob.slice(offset, offset + 65536).arrayBuffer());
      offset += bytes.length;
      controller.enqueue(bytes);
    }
  });
}

/**
 * Return requested uncompressed executable ranges in input order. Consumers
 * must verify each result against their own trusted content fingerprint.
 */
export async function readFactorySlices(file, ranges, {onProgress} = {}) {
  if (!Array.isArray(ranges) || ranges.length < 1 || ranges.length > 128) throw new Error('Invalid screen package ranges.');
  let allocation = 0;
  for (const {offset, size} of ranges) {
    if (!Number.isSafeInteger(offset) || !Number.isSafeInteger(size) || offset < 0 || size < 1 ||
        offset + size > SCREEN_PACKAGE_SIZE) throw new Error('A requested resource lies outside the screen package.');
    allocation += size;
  }
  if (allocation > SCREEN_PACKAGE_SIZE) throw new Error('The selected resource ranges exceed the package size.');
  const {payload, method} = await screenMember(file);
  const outputs = ranges.map(r => new Uint8Array(r.size));
  let stream = limitedStream(payload);
  if (method === 8) {
    let inflate;
    try { inflate = new DecompressionStream('deflate-raw'); }
    catch { throw new Error('This browser cannot expand the factory ZIP. Use a current browser or choose the original factory BIN.'); }
    stream = stream.pipeThrough(inflate);
  }
  const reader = stream.getReader();
  let produced = 0, lastPercent = -1;
  try {
    for (;;) {
      const {done, value} = await reader.read();
      if (done) break;
      const end = produced + value.length;
      if (end > SCREEN_PACKAGE_SIZE) throw new Error('The decompressed screen package exceeds its expected size.');
      for (let i = 0; i < ranges.length; i++) {
        const {offset, size} = ranges[i];
        const first = Math.max(produced, offset);
        const last = Math.min(end, offset + size);
        if (first < last) outputs[i].set(value.subarray(first - produced, last - produced), first - offset);
      }
      produced = end;
      const percent = Math.floor(produced * 100 / SCREEN_PACKAGE_SIZE);
      if (percent !== lastPercent) { lastPercent = percent; onProgress?.(percent, 'Reading the factory ZIP'); }
    }
  } catch (error) {
    await reader.cancel().catch(() => {});
    throw error;
  } finally {
    reader.releaseLock();
  }
  if (produced !== SCREEN_PACKAGE_SIZE) throw new Error('The factory screen package is incomplete.');
  return outputs;
}

export async function readFactoryImage(file, {onProgress} = {}) {
  if (!file || !Number.isSafeInteger(file.size) || typeof file.slice !== 'function') {
    throw new Error('Choose the factory resource BIN or the AULA May 2026 reset ZIP.');
  }
  onProgress?.(0, 'Reading the factory resources');
  const data = file.size === STOCK_SIZE ? new Uint8Array(await file.arrayBuffer()) :
    (await readFactorySlices(file, [{offset:RESOURCE_OFFSET, size:STOCK_SIZE}],
       {onProgress:(p, label) => onProgress?.(Math.floor(p * .9), label)}))[0];
  onProgress?.(92, 'Verifying the factory fingerprint');
  if (await sha256(data) !== STOCK_HASH) throw new Error('The resource fingerprint does not match the supported AULA factory image.');
  onProgress?.(100, 'Factory resources verified');
  return data;
}
