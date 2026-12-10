import {validateProject} from "./model.js";

function openStore() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open("l99-studio-web", 1);
    request.onupgradeneeded = () => request.result.createObjectStore("projects");
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
    request.onblocked = () => reject(new Error("Close other Studio tabs and try saving again."));
  });
}

async function access(mode, operation) {
  const database = await openStore();
  try {
    return await new Promise((resolve, reject) => {
      const transaction = database.transaction("projects", mode);
      const result = operation(transaction.objectStore("projects"));
      transaction.oncomplete = () => resolve(result.result);
      transaction.onabort = transaction.onerror = () => reject(transaction.error || result.error);
    });
  } finally {
    database.close();
  }
}

export async function loadProject() {
  const value = await access("readonly", store => store.get("current"));
  return value === undefined ? null : validateProject(value);
}

export async function saveProject(project) {
  const normalized = validateProject(project);
  await access("readwrite", store => store.put(normalized, "current"));
  return normalized;
}
