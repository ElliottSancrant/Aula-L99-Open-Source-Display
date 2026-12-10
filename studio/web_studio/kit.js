import {buildResources, readFactorySlices, restoreResources} from "./compiler/index.js";
import {crc32} from "./model.js";
import {loadAsset} from "./assets.js";

// ZIP32, stored or raw-deflated entries. Only trusted manifest names are used.
// Process one Blob at a time so the 122 MiB screen image needn't be copied to compute its CRC.
async function zipEntry(file) {
  let crc = 0;
  let compressor;
  try { compressor = new CompressionStream("deflate-raw"); } catch { /* Stored ZIP works too. */ }
  const checked = file.stream().pipeThrough(new TransformStream({
    transform(chunk, controller) {
      crc = crc32(chunk, crc);
      controller.enqueue(chunk);
    },
  }));
  if (compressor) {
    const body = await new Response(checked.pipeThrough(compressor)).blob();
    return {method: 8, crc, body};
  }
  await checked.pipeTo(new WritableStream({write() {}}));
  return {method: 0, crc, body: file};
}

async function pack(files, onProgress) {
  const records = [], directory = [];
  let offset = 0, centralSize = 0;
  for (const [index, [path, file]] of files.entries()) {
    onProgress(72 + Math.floor(27 * index / files.length), "Packaging " + path);
    const {method, crc, body} = await zipEntry(file);
    const name = new TextEncoder().encode(path);
    const local = new Uint8Array(30 + name.length);
    const header = new DataView(local.buffer);
    header.setUint32(0, 0x04034b50, true);
    header.setUint16(4, 20, true);
    header.setUint16(8, method, true);
    header.setUint16(12, 0x21, true); // 1980-01-01, earliest ZIP date
    header.setUint32(14, crc, true);
    header.setUint32(18, body.size, true);
    header.setUint32(22, file.size, true);
    header.setUint16(26, name.length, true);
    local.set(name, 30);
    const central = new Uint8Array(46 + name.length);
    const info = new DataView(central.buffer);
    info.setUint32(0, 0x02014b50, true);
    info.setUint16(4, 20, true);
    central.set(local.subarray(4, 30), 6);
    info.setUint32(42, offset, true);
    central.set(name, 46);
    records.push(local, body);
    directory.push(central);
    offset += local.length + body.size;
    centralSize += central.length;
  }
  const end = new Uint8Array(22), tail = new DataView(end.buffer);
  tail.setUint32(0, 0x06054b50, true);
  tail.setUint16(8, files.length, true);
  tail.setUint16(10, files.length, true);
  tail.setUint32(12, centralSize, true);
  tail.setUint32(16, offset, true);
  return new Blob([...records, ...directory, end], {type: "application/zip"});
}

export async function buildInstallKit(project, file, {onProgress = () => {}, stock = false} = {}) {
  if (!file || !/\.zip$/i.test(file.name)) throw new Error("Choose the original AULA May 2026 ZIP to prepare an install kit.");
  const progress = (percent, message) => onProgress(Math.round(percent * 0.55), message);
  const image = stock ? await restoreResources(file, {onProgress: progress}) :
    await buildResources(project, file, {onProgress: progress});
  onProgress(56, "Reading AULA’s resource editor from your archive");
  const entries = Object.entries(await loadAsset("vendorFiles"));
  const slices = await readFactorySlices(file, entries.map(([, row]) => row));
  const files = [];
  for (const [i, [name, row]] of entries.entries()) {
    const bytes = slices[i];
    const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
    const hex = Array.from(digest, x => x.toString(16).padStart(2, "0")).join("");
    if (hex !== row.sha256 || bytes.length !== row.size) throw new Error("AULA file failed verification: " + name);
    files.push([name, new Blob([bytes])]);
  }
  files.push(["UartTFT-II_Flash.bin", image.blob]);
  const archive = await pack(files, onProgress);
  onProgress(100, "Install kit ready");
  return archive;
}
