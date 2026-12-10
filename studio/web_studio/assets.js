const files = {
  templates: "templates.json",
  icons: "icons.json",
  vendorFiles: "vendor-files.json",
};
const requests = new Map();

async function fetchAsset(name) {
  const url = new URL("./data/" + files[name], document.baseURI);
  if (url.protocol === "file:")
    throw new Error("Extract the complete L99 Studio ZIP, then open index.html from that folder.");
  const response = await fetch(url, { mode: "same-origin" });
  if (!response.ok) throw new Error("Studio could not load " + files[name] + ". Reload and try again.");
  return response.json();
}

export function loadAsset(name) {
  if (!Object.hasOwn(files, name)) throw new Error("Unknown Studio asset.");
  const packaged = globalThis.L99StudioAssets?.[name];
  if (packaged !== undefined) return Promise.resolve(packaged);
  if (!requests.has(name)) {
    requests.set(name, fetchAsset(name).catch(error => {
      requests.delete(name);
      throw error;
    }));
  }
  return requests.get(name);
}
