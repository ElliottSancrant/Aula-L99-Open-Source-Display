import {validateProject, projectSignature} from '../model.js';
import {readFactoryImage, sha256, STOCK_HASH} from './factory.js';
import {pageRecords, resourceWriter, PAGE_NUMBERS} from './records.js';
import {renderPage} from './artwork.js';
import {factoryMenuSources} from './factory-menu.js';

export {readFactorySlices, readFactoryImage, STOCK_HASH, STOCK_SIZE} from './factory.js';
const RESOURCE_NAME = 'UartTFT-II_Flash.bin';

function result(image, sha256, pages) {
  return {
    blob:new Blob([image], {type:'application/octet-stream'}),
    filename:RESOURCE_NAME, sha256, pages, size:image.length
  };
}

/** Compile a project inside the browser using the owner's verified factory input. */
export async function buildResources(project, file, {onProgress} = {}) {
  const normal = validateProject(project);
  const signature = await projectSignature(normal);
  const image = await readFactoryImage(file, {
    onProgress:(percent, label) => onProgress?.(Math.floor(percent * .55), label)
  });
  const factorySources = factoryMenuSources(normal.pages);
  const writer = resourceWriter(image, factorySources);
  const numbers = new Map(normal.pages.map((p, i) => [p.id, PAGE_NUMBERS[i]]));
  for (let i = 0; i < normal.pages.length; i++) {
    const page = normal.pages[i];
    onProgress?.(55 + Math.floor(i * 36 / normal.pages.length), 'Drawing ' + page.name);
    const records = pageRecords(i, page, numbers, signature);
    writer.writePage(i, await renderPage(page), records);
  }
  if (factorySources.length) writer.writeFactoryMenu(signature);
  writer.finish();
  onProgress?.(92, 'Verifying the compiled screen file');
  const compiled = result(image, await sha256(image), normal.pages.length);
  onProgress?.(100, 'Screen file ready');
  return compiled;
}

/** Return the byte-for-byte original screen resource from a supported source. */
export async function restoreResources(file, {onProgress} = {}) {
  const image = await readFactoryImage(file, {onProgress});
  return result(image, STOCK_HASH, 0);
}
