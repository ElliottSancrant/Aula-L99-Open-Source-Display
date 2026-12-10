// Portable format 1. Keep defaults and canonical output in sync with studio_model.py.
const nativeTools = new Set("settings display lighting music stats memo keypad calculator touchpad gif factory-menu".split(" "));
const mediaControls = new Set("mute volumedown volumeup next previous playpause".split(" "));
const icons = new Set("chat gamepad calculator clock music keyboard bolt settings grid monitor folder activity external globe layers terminal home sun moon play note arrow heart headphones sliders".split(" "));
const pngPrefix = "data:image/png;base64,";
const maxImageBytes = 2 * 1024 * 1024;

export function localPage(page) {
  return page.widgets.every(w => w.type !== 'value' &&
    ['none', 'native', 'page'].includes(w.action?.type ?? 'none'));
}

function requireValue(ok, message) {
  if (!ok) throw new Error(message);
}

function object(value, field) {
  requireValue(value !== null && typeof value === "object" && !Array.isArray(value), field + " must be an object.");
  return value;
}

function text(value, field, limit, optional = false) {
  requireValue(typeof value === "string" && [...value].length <= limit && (optional || value.trim()),
    field + " needs text of at most " + limit + " characters.");
  requireValue(!/[\u0000-\u001f\u007f\ud800-\udfff]/u.test(value), field + " contains an unsupported character.");
  return value;
}

function id(value, field) {
  requireValue(typeof value === "string" && /^[A-Za-z0-9_-]{1,64}$/.test(value), field + " needs a valid ID.");
  return value;
}

function color(value) {
  requireValue(typeof value === "string" && /^#[0-9a-fA-F]{6}$/.test(value), "Choose a six-digit hex color.");
  return value.toLowerCase();
}

function integer(value, label, min, max) {
  requireValue(Number.isInteger(value) && value >= min && value <= max, label + " must be between " + min + " and " + max + ".");
  return value;
}

function named(value, label) {
  return text(value, label, 80).trim();
}

function binding(value) {
  const name = named(value, "Connection name");
  requireValue(!/[/\\:]/.test(name), "Give the connection a name. Choose its file in desktop Studio.");
  return name;
}

function action(raw) {
  object(raw, "Button action");
  const type = raw.type;
  let target = text(raw.target === undefined ? "" : raw.target, "Button target", 2048, true).trim();
  switch (type) {
    case "none": target = ""; break;
    case "native": requireValue(nativeTools.has(target), "Choose a built-in L99 tool."); break;
    case "page": id(target, "Destination page"); break;
    case "app": case "focus": target = binding(target); break;
    case "event": case "counter": target = named(target, "Action name"); break;
    case "media": requireValue(mediaControls.has(target), "Choose a media control."); break;
    case "steam":
      requireValue(/^[1-9][0-9]{0,9}$/.test(target) && Number(target) <= 4294967295, "Enter a numeric Steam game ID.");
      break;
    case "discord":
      requireValue(!target || /^https:\/\/discord\.com\/channels\/(?:@me|[0-9]{1,20})(?:\/[0-9]{1,20}){0,2}\/?$/.test(target), "Choose a Discord channel link.");
      break;
    case "url": {
      let url;
      try { url = new URL(target); } catch { /* Report the field below. */ }
      const authority = /^https?:\/\/([^/?#]+)/i.exec(target)?.[1];
      requireValue(authority && !authority.includes("@") && !/[\s\\]/.test(target) && url?.hostname,
        "Enter an http or https address without credentials or spaces.");
      break;
    }
    default: throw new Error("Choose a supported button action.");
  }
  return {type, target};
}

function source(raw) {
  object(raw, "Live value source");
  const {type} = raw;
  let target = raw.target === undefined ? "" : raw.target;
  if (type === "clock") {
    requireValue(["", "HH:mm", "HH:mm:ss", "date"].includes(target), "Choose a clock format.");
    return {type, target: target || "HH:mm"};
  }
  if (type === "counter") return {type, target: named(target, "Counter name")};
  requireValue(["text", "json", "running"].includes(type), "Choose a supported live value.");
  target = binding(target);
  if (type !== "json") return {type, target};
  const key = text(raw.key === undefined ? "" : raw.key, "JSON field", 180, true).trim();
  requireValue(!key || key.split(".").every(Boolean), "Separate JSON field names with single dots.");
  return {type, target, key};
}

const crcTable = Uint32Array.from({length: 256}, (_, value) => {
  for (let bit = 0; bit < 8; bit++) value = (value >>> 1) ^ ((value & 1) ? 0xedb88320 : 0);
  return value >>> 0;
});

export function crc32(bytes, previous = 0) {
  let crc = ~previous;
  for (let i = 0; i < bytes.length; i++) crc = crcTable[(crc ^ bytes[i]) & 255] ^ (crc >>> 8);
  return ~crc >>> 0;
}

function png(value) {
  const bad = "Choose a valid, still PNG of up to 2 MiB and four megapixels.";
  requireValue(typeof value === "string" && value.startsWith(pngPrefix) &&
    value.length - pngPrefix.length <= 4 * Math.ceil(maxImageBytes / 3), bad);
  const encoded = value.slice(pngPrefix.length);
  requireValue(encoded.length % 4 === 0 && !/[^A-Za-z0-9+/=]/.test(encoded), bad);
  let bytes;
  try { bytes = Uint8Array.from(atob(encoded), c => c.charCodeAt(0)); } catch { throw new Error(bad); }
  const view = new DataView(bytes.buffer);
  requireValue(bytes.length >= 45 && bytes.length <= maxImageBytes &&
    view.getUint32(0) === 0x89504e47 && view.getUint32(4) === 0x0d0a1a0a, bad);
  let hasData = false;
  for (let p = 8; p + 12 <= bytes.length;) {
    const length = view.getUint32(p);
    const end = p + 8 + length;
    requireValue(end + 4 <= bytes.length && crc32(bytes.subarray(p + 4, end)) === view.getUint32(end), bad);
    const chunk = view.getUint32(p + 4);
    if (p === 8) {
      requireValue(chunk === 0x49484452 && length === 13, bad);
      const pixels = view.getUint32(p + 8) * view.getUint32(p + 12);
      requireValue(pixels > 0 && pixels <= 4_000_000, bad);
    }
    requireValue(chunk !== 0x6163544c, bad); // acTL marks animated PNG.
    if (chunk === 0x49444154) hasData = true;
    if (chunk === 0x49454e44) {
      requireValue(hasData && !length, bad);
      return value;
    }
    p = end + 4;
  }
  throw new Error(bad);
}

function widget(raw) {
  object(raw, "Widget");
  const {type} = raw;
  requireValue(["label", "button", "value", "image"].includes(type), "Choose a supported widget type.");
  const x = integer(raw.x, "Left", 0, 319), y = integer(raw.y, "Top", 0, 479);
  const result = {
    id: id(raw.id, "Widget"), type, x, y, w: integer(raw.w, "Width", 1, 320-x),
    h: integer(raw.h, "Height", 1, 480-y),
    label: text(raw.label === undefined ? "" : raw.label, "Label", 200, true),
    size: integer(raw.size === undefined ? 20 : raw.size, "Font size", 8, 72),
    color: color(raw.color === undefined ? "#26333f" : raw.color),
    textColor: color(raw.textColor === undefined ? "#ffffff" : raw.textColor),
  };
  if (raw.icon) {
    requireValue(icons.has(raw.icon), "Choose a Studio icon.");
    result.icon = raw.icon;
  }
  if (type === "button") {
    result.action = action(raw.action);
  }
  if (type === "value") {
    requireValue(result.w >= 32 && result.h >= 44, "A live value needs at least 32 × 44 pixels.");
    result.source = source(raw.source);
    if (Object.hasOwn(raw, "action")) {
      const tap = action(raw.action);
      const slot = /^codex\.threads\.open\.([0-2])$/.exec(tap.target)?.[1];
      const field = /^threads\.([0-2])\.(name|status)$/.exec(result.source.key)?.[1];
      requireValue(tap.type === "page" || (tap.type === "event" && result.source.type === "json" &&
        result.source.target === "Codex status" && slot !== undefined && slot === field),
        "Choose a page or the matching Codex thread for this live value.");
      result.action = tap;
    }
  }
  if (type === "image") result.image = png(raw.image);
  if ((type === "button" || type === "value") && Object.hasOwn(raw, "textAlign")) {
    requireValue(raw.textAlign === "center", "Choose a supported text alignment.");
    result.textAlign = "center";
  }
  return result;
}

export function requiredBindings(project) {
  const connections = new Map();
  for (const page of project.pages) for (const w of page.widgets) {
    const definition = w.source || w.action || {};
    const kind = ["running", "focus"].includes(definition.type) ? "app" : definition.type;
    if (!["app", "json", "text"].includes(kind)) continue;
    const name = definition.target;
    requireValue(!connections.has(name) || connections.get(name) === kind, "Use different names for connections of different types.");
    connections.set(name, kind);
  }
  return Object.fromEntries(connections);
}

export function validateProject(raw) {
  object(raw, "Project");
  requireValue(raw.version === 1, "Open an L99 Studio format 1 project.");
  requireValue(Array.isArray(raw.pages) && raw.pages.length > 0 && raw.pages.length <= 3, "Create one to three pages.");
  const name = text(raw.name, "Project name", 100);
  const ids = new Set();
  const pages = raw.pages.map(p => {
    object(p, "Page");
    const pageId = id(p.id, "Page");
    requireValue(!ids.has(pageId), "Use a unique ID for every page.");
    ids.add(pageId);
    requireValue(Array.isArray(p.widgets) && p.widgets.length <= 32, "Use at most 32 widgets on a page.");
    const widgets = p.widgets.map(widget);
    requireValue(new Set(widgets.map(w => w.id)).size === widgets.length, "Use unique widget IDs on each page.");
    return {id: pageId, name: text(p.name, "Page name", 80),
      background: color(p.background === undefined ? "#10161f" : p.background), widgets};
  });
  for (const page of pages) for (const w of page.widgets) {
    if (w.action?.type === "page") requireValue(ids.has(w.action.target), "Choose an existing destination page.");
    if (w.action?.type === "native" && w.action.target === "factory-menu")
      requireValue(pages.length <= 2, "The factory menu needs one display page. Use up to two custom pages with it.");
  }
  const project = {version: 1, name, pages};
  requiredBindings(project);
  return project;
}

function sorted(value) {
  if (Array.isArray(value)) return value.map(sorted);
  if (!value || typeof value !== "object") return value;
  return Object.fromEntries(Object.keys(value).sort().map(key => [key, sorted(value[key])]));
}

export async function projectDigest(project) {
  const bytes = new TextEncoder().encode(JSON.stringify(sorted(validateProject(project))));
  const sha = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(sha), b => b.toString(16).padStart(2, "0")).join("");
}

export async function projectSignature(project) {
  const hash = await projectDigest(project);
  return [0, 4].map(i => parseInt(hash.slice(i, i + 4), 16) || 1);
}
