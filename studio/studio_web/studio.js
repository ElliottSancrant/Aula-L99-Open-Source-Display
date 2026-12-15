"use strict";

// The downloadable desktop app uses its loopback API. The static browser
// edition installs this adapter before loading the shared layout editor.
const browserHost = window.L99BrowserHost;
const desktopApiVersion = 1;
const desktopBuildFormat = 6;
const restartDesktopMessage =
  "The editor and desktop app are different versions. In the project menu, export your design and choose Quit Studio. Then open the updated L99 Studio.exe.";

const $ = (id) => document.getElementById(id);
const copy = (value) => structuredClone(value);
const bound = (v, low, high) => Math.min(high, Math.max(low, v));
const uid = () =>
  "w-" +
  Array.from(crypto.getRandomValues(new Uint8Array(8)), (byte) =>
    byte.toString(16).padStart(2, "0"),
  ).join("");
const typeName = { button: "Button", label: "Text", image: "Image", value: "Live value" };
const typeGlyph = { button: "tap", label: "text", image: "picture", value: "activity" };
const nativeTools = {
  calculator: "Calculator",
  keypad: "Keypad",
  music: "Music",
  stats: "System stats",
  memo: "Memo",
  touchpad: "Touchpad",
  settings: "Settings",
  display: "Display",
  lighting: "Lighting",
  gif: "GIF player",
};
const nativeIcons = {
  "factory-menu": "grid",
  calculator: "calculator",
  keypad: "keyboard",
  music: "headphones",
  stats: "activity",
  memo: "note",
  touchpad: "monitor",
  settings: "settings",
  display: "sun",
  lighting: "bolt",
  gif: "play",
};
function factoryMenuSources() {
  return project.pages.filter((p) => p.widgets.some((w) =>
    w.type === "button" && w.action.type === "native" && w.action.target === "factory-menu"));
}
function editablePageLimit() {
  return factoryMenuSources().length ? 2 : 3;
}
const actionNames = {
  none: "No action",
  page: "Go to page",
  native: "Built-in keyboard tool",
  discord: "Open Discord",
  steam: "Launch a Steam game",
  app: "Launch a desktop app",
  focus: "Focus a running app",
  url: "Open a website",
  counter: "Increase a counter",
  media: "Control media",
  event: "Publish an app event",
};
const mediaNames = {
  playpause: "Play / pause",
  next: "Next track",
  previous: "Previous track",
  mute: "Mute / unmute",
  volumeup: "Volume up",
  volumedown: "Volume down",
};
const sourceNames = {
  clock: "Computer clock",
  running: "App running",
  text: "Text file",
  json: "JSON field",
  counter: "Counter",
};
const palette = { button: "#735ab0", label: "#252131", image: "#383345", value: "#40394f" };
let state = {},
  project = null,
  saved = "",
  pageId = "",
  selected = null;
let playing = false,
  previewNative = "",
  zoom = null,
  scale = 1,
  previewPage = null;
let counters = new Map();
let codex, codexPreview, desktopCodexPreview;
function codexPage(p) {
  return p.widgets.some((w) => codex.isCodexField(w.source));
}
function hasLiveCodexPreview() {
  return playing && (browserHost ? browserHost.hasCodexFeed() : Boolean(desktopCodexPreview));
}
function beginCodexPreview() {
  codexPreview.reset();
  browserHost?.clearPreviewValues();
  const bound =
    !browserHost && state.projectDigest && bindingBase === state.projectDigest &&
    state.bindings?.["Codex status"] && !dirty();
  desktopCodexPreview = bound
    ? { digest: state.projectDigest, fetched: 0, pending: false, feed: null }
    : null;
}
function codexPreviewValue(w) {
  if (!hasLiveCodexPreview()) return codexPreview.value(w.source, codex.sampleCodexFeed());
  if (browserHost) return browserHost.previewValue(w, codexPreview);
  const snapshot = desktopCodexPreview;
  if (!snapshot.pending && Date.now() - snapshot.fetched >= 2000) {
    snapshot.pending = true;
    api("codex-preview")
      .then((result) => {
        snapshot.feed = result.projectDigest === snapshot.digest ? result.feed : null;
      })
      .catch(() => { snapshot.feed = null; })
      .finally(() => {
        snapshot.fetched = Date.now();
        snapshot.pending = false;
      });
  }
  if (!snapshot.fetched) return w.source.key === "summary" ? "Reading feed…" : "";
  return codexPreview.value(w.source, snapshot.feed);
}
// A shared JSON file contains design only. This provenance is local to the tab.
let bindingBase = null;
let projectLineage = uid();
let past = [],
  future = [],
  drag = null,
  busy = false,
  modalName = "";
let artworkId = null,
  expireToast = 0,
  expirePreview = 0;
let glyphs = {},
  widgetIcons = [];

const uiGlyphs = {
  plus: [
    [
      [12, 5],
      [12, 19],
    ],
    [
      [5, 12],
      [19, 12],
    ],
  ],
  minus: [
    [
      [5, 12],
      [19, 12],
    ],
  ],
  chevronDown: [
    [
      [6, 9],
      [12, 15],
      [18, 9],
    ],
  ],
  chevronRight: [
    [
      [9, 5],
      [16, 12],
      [9, 19],
    ],
  ],
  close: [
    [
      [5, 5],
      [19, 19],
    ],
    [
      [19, 5],
      [5, 19],
    ],
  ],
  save: [
    [
      [4, 3],
      [17, 3],
      [21, 7],
      [21, 21],
      [3, 21],
      [3, 4],
      [4, 3],
    ],
    [
      [7, 3],
      [7, 10],
      [16, 10],
      [16, 3],
    ],
    [
      [7, 21],
      [7, 14],
      [17, 14],
      [17, 21],
    ],
  ],
  cursor: [
    [
      [4, 2],
      [20, 13],
      [12, 14],
      [8, 21],
      [4, 2],
    ],
  ],
  tap: [
    [
      [7, 12],
      [7, 5],
      [8, 4],
      [10, 5],
      [10, 11],
      [11, 8],
      [13, 8],
      [14, 10],
      [16, 9],
      [18, 11],
      [20, 11],
      [21, 13],
      [20, 20],
      [17, 22],
      [12, 22],
      [8, 18],
      [4, 13],
      [4, 12],
      [6, 11],
      [7, 12],
    ],
  ],
  text: [
    [
      [3, 4],
      [21, 4],
    ],
    [
      [12, 4],
      [12, 20],
    ],
    [
      [8, 20],
      [16, 20],
    ],
  ],
  picture: [
    [
      [3, 3],
      [21, 3],
      [21, 21],
      [3, 21],
      [3, 3],
    ],
    [
      [3, 17],
      [9, 11],
      [13, 15],
      [16, 12],
      [21, 17],
    ],
    [
      [15, 7],
      [16, 7],
    ],
  ],
  plug: [
    [
      [8, 2],
      [8, 7],
    ],
    [
      [16, 2],
      [16, 7],
    ],
    [
      [5, 7],
      [19, 7],
      [19, 11],
      [17, 15],
      [14, 16],
      [10, 16],
      [7, 14],
      [5, 11],
      [5, 7],
    ],
    [
      [12, 16],
      [12, 22],
    ],
  ],
  layout: [
    [
      [3, 3],
      [21, 3],
      [21, 21],
      [3, 21],
      [3, 3],
    ],
    [
      [3, 9],
      [21, 9],
    ],
    [
      [9, 9],
      [9, 21],
    ],
  ],
  dots: [
    [
      [5, 5],
      [5.3, 5],
    ],
    [
      [12, 5],
      [12.3, 5],
    ],
    [
      [19, 5],
      [19.3, 5],
    ],
    [
      [5, 12],
      [5.3, 12],
    ],
    [
      [12, 12],
      [12.3, 12],
    ],
    [
      [19, 12],
      [19.3, 12],
    ],
    [
      [5, 19],
      [5.3, 19],
    ],
    [
      [12, 19],
      [12.3, 19],
    ],
    [
      [19, 19],
      [19.3, 19],
    ],
  ],
  undo: [
    [
      [8, 5],
      [3, 10],
      [8, 15],
    ],
    [
      [3, 10],
      [14, 10],
      [18, 12],
      [20, 15],
      [20, 19],
    ],
  ],
  redo: [
    [
      [16, 5],
      [21, 10],
      [16, 15],
    ],
    [
      [21, 10],
      [10, 10],
      [6, 12],
      [4, 15],
      [4, 19],
    ],
  ],
  trash: [
    [
      [3, 6],
      [21, 6],
    ],
    [
      [8, 6],
      [8, 3],
      [16, 3],
      [16, 6],
    ],
    [
      [6, 6],
      [7, 21],
      [17, 21],
      [18, 6],
    ],
    [
      [10, 10],
      [10, 17],
    ],
    [
      [14, 10],
      [14, 17],
    ],
  ],
  duplicate: [
    [
      [8, 8],
      [21, 8],
      [21, 21],
      [8, 21],
      [8, 8],
    ],
    [
      [16, 5],
      [16, 3],
      [3, 3],
      [3, 16],
      [5, 16],
    ],
  ],
  page: [
    [
      [5, 2],
      [15, 2],
      [20, 7],
      [20, 22],
      [5, 22],
      [5, 2],
    ],
    [
      [15, 2],
      [15, 8],
      [20, 8],
    ],
  ],
  upload: [
    [
      [12, 16],
      [12, 3],
    ],
    [
      [7, 8],
      [12, 3],
      [17, 8],
    ],
    [
      [3, 16],
      [3, 21],
      [21, 21],
      [21, 16],
    ],
  ],
  download: [
    [
      [12, 3],
      [12, 16],
    ],
    [
      [7, 11],
      [12, 16],
      [17, 11],
    ],
    [
      [3, 16],
      [3, 21],
      [21, 21],
      [21, 16],
    ],
  ],
  edit: [
    [
      [4, 15],
      [16, 3],
      [21, 8],
      [9, 20],
      [3, 21],
      [4, 15],
    ],
    [
      [13, 6],
      [18, 11],
    ],
  ],
  noIcon: [
    [
      [4, 20],
      [20, 4],
    ],
  ],
  front: [
    [
      [5, 20],
      [5, 6],
      [19, 6],
    ],
    [
      [10, 12],
      [15, 7],
      [20, 12],
    ],
  ],
  back: [
    [
      [5, 4],
      [5, 18],
      [19, 18],
    ],
    [
      [10, 12],
      [15, 17],
      [20, 12],
    ],
  ],
};

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}
function icon(name, size = 18) {
  const canvas = element("canvas", "symbol");
  const ratio = Math.max(2, window.devicePixelRatio || 1);
  canvas.width = canvas.height = Math.round(size * ratio);
  canvas.style.width = canvas.style.height = size + "px";
  canvas.setAttribute("aria-hidden", "true");
  const ctx = canvas.getContext("2d");
  ctx.scale(canvas.width / 24, canvas.height / 24);
  ctx.strokeStyle = "#fff";
  ctx.lineWidth = 1.8;
  ctx.lineCap = ctx.lineJoin = "round";
  for (const line of glyphs[name] || uiGlyphs[name] || []) {
    ctx.beginPath();
    line.forEach(([x, y], n) => (n ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
    ctx.stroke();
  }
  // An alpha mask follows the foreground color of its button, also on hover.
  const mask = "url(" + canvas.toDataURL() + ")";
  const holder = element("span", "glyph");
  Object.assign(holder.style, {
    display: "inline-block",
    width: size + "px",
    height: size + "px",
    flex: "none",
    backgroundColor: "currentColor",
    maskImage: mask,
    webkitMaskImage: mask,
    maskSize: "100% 100%",
    webkitMaskSize: "100% 100%",
  });
  holder.setAttribute("aria-hidden", "true");
  return holder;
}
const iconCache = new Map();
function ico(name, size = 18) {
  const key = name + ":" + size;
  if (!iconCache.has(key)) iconCache.set(key, icon(name, size));
  return iconCache.get(key).cloneNode(false);
}
function hydrateIcons(root = document) {
  root
    .querySelectorAll("[data-icon]")
    .forEach((n) => n.replaceChildren(ico(n.dataset.icon, n.closest("button") ? 16 : 17)));
}
function button(label, callback, className = "small-button", glyph) {
  const b = element("button", className);
  b.type = "button";
  if (glyph) b.append(ico(glyph, 16));
  b.append(document.createTextNode(label));
  b.addEventListener("click", callback);
  return b;
}
function iconButton(label, glyph, fn) {
  const b = element("button", "icon-button");
  b.title = label;
  b.setAttribute("aria-label", label);
  b.append(ico(glyph, 16));
  b.onclick = fn;
  return b;
}
function notify(message, error = false) {
  clearTimeout(expireToast);
  $("toast").textContent = message;
  $("toast").classList.toggle("error", error);
  $("toast").hidden = false;
  expireToast = setTimeout(() => ($("toast").hidden = true), error ? 7500 : 3000);
}
function previewMessage(text) {
  clearTimeout(expirePreview);
  $("preview-status").textContent = text;
  $("preview-status").hidden = false;
  expirePreview = setTimeout(() => ($("preview-status").hidden = true), 4200);
}
async function api(path, payload) {
  if (browserHost) return browserHost.api(path, payload);
  if (["build", "updater", "folder"].includes(path) && state.buildFormat !== desktopBuildFormat)
    throw new Error(restartDesktopMessage);
  if (payload !== undefined && state.projectDigest && state.desktopApiVersion !== desktopApiVersion &&
      path !== "quit" && !(path === "companion" && payload.enabled === false))
    throw new Error(restartDesktopMessage);
  let response;
  try {
    response = await fetch("/api/" + path, {
      method: payload === undefined ? "GET" : "POST",
      cache: "no-store",
      headers: { "Content-Type": "application/json", "X-L99-Studio": "1" },
      body: payload === undefined ? undefined : JSON.stringify(payload),
    });
  } catch {
    throw new Error(
      "Studio could not reach its local companion. Reopen the desktop app and try again.",
    );
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok || data.error)
    throw new Error(data.error || "Studio could not finish this operation.");
  return data;
}
function page() {
  return project.pages.find((p) => p.id === pageId) || project.pages[0];
}
function current() {
  return page().widgets.find((w) => w.id === selected);
}
function dirty() {
  return project && JSON.stringify(project) !== saved;
}
function snapshot() {
  return { project: copy(project), pageId, selected, bindingBase, projectLineage };
}
function withLocalBindings(payload) {
  return bindingBase && bindingBase === state.projectDigest
    ? { ...payload, baseProjectDigest: bindingBase }
    : payload;
}
function checkpoint() {
  past.push(snapshot());
  if (past.length > 40) past.shift();
  future = [];
}
function mutate(fn) {
  if (playing) return;
  finishDrag(false);
  checkpoint();
  fn();
  render();
}
function undo(redo = false) {
  finishDrag(false);
  const from = redo ? future : past,
    to = redo ? past : future;
  if (!from.length || playing) return;
  to.push(snapshot());
  const last = from.pop();
  if (last.projectLineage !== projectLineage) browserHost?.replaceProject();
  projectLineage = last.projectLineage;
  project = last.project;
  pageId = last.pageId;
  selected = last.selected;
  bindingBase = last.bindingBase;
  render();
}
function switchPage(id) {
  finishDrag(false);
  pageId = id;
  selected = null;
  previewNative = "";
  $("preview-status").hidden = true;
  render();
}
function setPreview(value) {
  if (playing === value) return;
  finishDrag(false);
  if (value) {
    previewPage = pageId;
    counters = new Map();
    beginCodexPreview();
  } else {
    pageId = previewPage || pageId;
    previewNative = "";
    $("preview-status").hidden = true;
  }
  playing = value;
  render();
}
function fit() {
  if (!project) return;
  const box = $("artboard-space").getBoundingClientRect();
  const fitted = Math.min((box.width - 30) / 336, (box.height - 16) / 496, 1.5);
  scale = zoom === null ? Math.max(0.2, fitted) : zoom;
  $("device-shell").style.transform = "translate(-50%,-50%) scale(" + scale + ")";
  $("lcd").style.setProperty("--guide-width", 1 / scale + "px");
  $("zoom-fit").textContent = Math.round(scale * 100) + "%";
}
function updateChrome() {
  $("project-title").textContent = project.name;
  $("save-state").textContent = dirty() ? "Unsaved changes" : "Saved locally";
  $("undo").disabled = playing || !past.length;
  $("redo").disabled = playing || !future.length;
  $("stage-label").textContent = page().name;
  $("mode-label").textContent = playing ? "Touch preview" : "Design canvas";
  if (codexPage(page()) && !hasLiveCodexPreview())
    $("mode-label").textContent += " · Sample threads";
  $("selection-label").textContent = playing
    ? "Tap a button to try its action"
    : current()
      ? "Arrow keys to nudge · Delete to remove"
      : "Select a widget to edit";
  $("edit-mode").setAttribute("aria-pressed", String(!playing));
  $("play-mode").setAttribute("aria-pressed", String(playing));
  $("stage").classList.toggle("preview", playing);
  const pageLimit = editablePageLimit();
  $("add-page").disabled = playing || project.pages.length >= pageLimit;
  $("add-page").title =
    project.pages.length < pageLimit ? "Add page" :
      pageLimit === 2 ? "Factory menu uses the third screen page" : "The L99 supports three Studio pages";
  document
    .querySelectorAll("[data-add],#add-integration")
    .forEach((b) => (b.disabled = playing || page().widgets.length >= 32));
  $("device-label").textContent = state.device?.label || "No keyboard detected";
  document.title = project.name + " · L99 Studio";
}
function rowList(container, rows) {
  container.replaceChildren(...rows);
}
function renderLists() {
  rowList(
    $("pages"),
    project.pages.map((p, i) => {
      const b = element("button", "page-row" + (pageId === p.id ? " active" : ""));
      b.type = "button";
      b.onclick = () => switchPage(p.id);
      b.setAttribute("aria-current", String(pageId === p.id));
      b.append(
        ico(i ? "page" : "home", 16),
        element("span", "label", p.name),
        element("span", "page-index", String(i + 1).padStart(2, "0")),
      );
      return b;
    }),
  );
  $("layer-count").textContent = String(page().widgets.length);
  const layers = [...page().widgets].reverse().map((w) => {
    const b = element("button", "layer-row" + (w.id === selected ? " active" : ""));
    b.disabled = playing;
    b.onclick = () => {
      selected = w.id;
      render();
    };
    const color = element("i", "layer-swatch");
    color.style.background = w.color;
    b.append(
      ico(w.icon || typeGlyph[w.type], 15),
      element("span", "label", w.label || typeName[w.type]),
      color,
    );
    return b;
  });
  if (!layers.length) layers.push(element("p", "empty", "Add a widget from the library."));
  rowList($("layers"), layers);
}
function valuePreview(w) {
  if (codex.isCodexField(w.source)) return codexPreviewValue(w);
  if (browserHost && playing && ["json", "text"].includes(w.source.type))
    return browserHost.previewValue(w);
  if (w.source.type === "counter") return String(counters.get(w.source.target) || 0);
  if (w.source.type === "clock") {
    const now = new Date(),
      n = (v) => String(v).padStart(2, "0");
    if (w.source.target === "date")
      return [now.getFullYear(), n(now.getMonth() + 1), n(now.getDate())].join("-");
    return (
      n(now.getHours()) +
      ":" +
      n(now.getMinutes()) +
      (w.source.target === "HH:mm:ss" ? ":" + n(now.getSeconds()) : "")
    );
  }
  return w.source.type === "running"
    ? "App status"
    : w.source.type === "json"
      ? w.source.key || "JSON value"
      : "Text value";
}
function previewAction(w) {
  const a = w.action;
  if (!a || a.type === "none") return;
  if (w.type === "value" && a.type === "event" && codex.threadSlot(a.target) !== null) {
    const name = valuePreview({ ...w, source: { ...w.source, key: "threads." + codex.threadSlot(a.target) + ".name" } });
    previewMessage(name ? "Preview · Focus " + name + " in Windows Terminal" : "Preview · Empty thread row");
    return;
  }
  if (a.type === "event" && codexPage(page()) && codexPreview.move(a.target)) {
    browserHost?.clearPreviewValues();
    renderCanvas();
    return;
  }
  if (a.type === "page") {
    switchPage(a.target);
    return;
  }
  if (a.type === "native") {
    previewNative = a.target;
    renderCanvas();
    return;
  }
  if (a.type === "counter") {
    const value = (counters.get(a.target) || 0) + 1;
    counters.set(a.target, value);
    renderCanvas();
    previewMessage(a.target + " · " + value);
    return;
  }
  const text = {
    steam: "Launch Steam game " + a.target,
    app: "Launch " + a.target,
    focus: "Bring " + a.target + " to the front if it is running",
    discord: a.target ? "Open Discord channel" : "Open Discord",
    url: "Open " + a.target,
    media: mediaNames[a.target],
    event: "Publish event " + a.target,
  };
  previewMessage("Preview · " + text[a.type]);
}
const textMeasure = document.createElement("canvas").getContext("2d");
function centeredButtonIcon(w) {
  const side = Math.min(24, w.w - 4, w.h - 4);
  if (side <= 0) return null;
  let x = (w.w - side) / 2;
  if (w.label) {
    textMeasure.font = 'bold ' + w.size + 'px "Segoe UI", Arial, sans-serif';
    const labelLeft = (w.w - textMeasure.measureText(w.label).width) / 2;
    if (labelLeft < 4 + side + 4) return null;
    x = 4;
  }
  const glyph = ico(w.icon, side);
  glyph.style.left = x + "px";
  return glyph;
}
function widgetNode(w) {
  const outer = element(
    "div",
    "widget widget-" + w.type + (!playing && w.id === selected ? " selected" : ""),
  );
  outer.dataset.id = w.id;
  outer.setAttribute("aria-label", w.label || typeName[w.type]);
  Object.assign(outer.style, {
    left: w.x + "px",
    top: w.y + "px",
    width: w.w + "px",
    height: w.h + "px",
  });
  const face = element("div", "widget-face");
  Object.assign(face.style, {
    color: w.textColor,
    background: w.color,
    fontSize: w.size + "px",
    borderRadius: Math.min(12, w.w / 2, w.h / 2) + "px",
  });
  const title = element("span", "widget-title", w.label);
  if (w.type === "button") {
    if (w.textAlign === "center") {
      face.classList.add("center-text");
      const glyph = w.icon && centeredButtonIcon(w);
      if (glyph) face.append(glyph);
    } else {
      face.style.flexDirection = w.h >= 70 ? "column" : "row";
      if (w.icon) face.append(ico(w.icon, 24));
    }
    face.append(title);
  } else if (w.type === "value") {
    if (w.textAlign === "center") {
      face.classList.add("center-text");
      if (!w.label.trim()) face.classList.add("value-only");
    }
    const line = element("span", "value-line", valuePreview(w));
    line.dataset.live = w.id;
    face.append(title, line);
  } else if (w.type === "image") {
    const img = element("img");
    img.alt = w.label || "Image";
    img.draggable = false;
    img.src = w.image;
    face.append(img);
  } else face.append(title);
  outer.append(face);
  if (!playing && w.id === selected) {
    for (const corner of ["nw", "ne", "sw", "se"]) {
      const handle = element("i", "resize-handle " + corner);
      handle.dataset.corner = corner;
      outer.append(handle);
    }
  }
  if (playing && w.action) {
    outer.dataset.inactive = String(w.action.type === "none");
    outer.tabIndex = 0;
    outer.setAttribute("role", "button");
    outer.onclick = () => previewAction(w);
    outer.onkeydown = (e) => {
      if (["Enter", " "].includes(e.key)) {
        e.preventDefault();
        previewAction(w);
      }
    };
  }
  return outer;
}
function renderCanvas() {
  const lcd = $("lcd");
  lcd.style.backgroundColor = page().background;
  lcd.replaceChildren(...page().widgets.map(widgetNode));
  if (playing && previewNative) {
    const screen = element("div", "focus-native");
    if (previewNative === "factory-menu") {
      screen.append(
        ico("grid", 38),
        element("strong", "", "Factory menu"),
        element("small", "", "The installed keyboard shows AULA’s original artwork and touch controls."),
      );
      const sources = factoryMenuSources();
      for (const source of sources) {
        const label = sources.length === 1 ? "Back" : source === project.pages[0] ? "Home" : "Page 2";
        const back = button(label, () => switchPage(source.id), "secondary");
        back.title = "Return to " + source.name;
        screen.append(back);
      }
      lcd.replaceChildren(screen);
      return;
    }
    screen.append(
      ico("keyboard", 38),
      element("strong", "", nativeTools[previewNative]),
      element("small", "", "Built-in keyboard tool"),
      button(
        "Back to design",
        () => {
          previewNative = "";
          renderCanvas();
        },
        "secondary",
      ),
    );
    lcd.append(screen);
  }
}
function render() {
  if (!project) return;
  if (!project.pages.some((p) => p.id === pageId)) pageId = project.pages[0].id;
  if (drag && (playing || drag.w !== current())) finishDrag(false);
  if (!current()) selected = null;
  updateChrome();
  renderLists();
  renderCanvas();
  renderInspector();
  fit();
}

function group(parent, title) {
  const s = element("section", "inspector-section");
  if (title) s.append(element("h3", "", title));
  parent.append(s);
  return s;
}
function field(parent, label, input) {
  const wrap = element("div", "form-row");
  const l = element("label", "", label);
  input.id ||= uid();
  l.htmlFor = input.id;
  wrap.append(l, input);
  parent.append(wrap);
  return input;
}
function textField(parent, label, value, fn, max = 200, placeholder = "") {
  const input = element("input", "text-input");
  input.type = "text";
  input.maxLength = max;
  input.value = value ?? "";
  input.placeholder = placeholder;
  input.onchange = () => fn(input.value);
  field(parent, label, input);
  return input;
}
function choose(parent, label, items, value, fn) {
  const select = element("select");
  for (const [key, name] of Object.entries(items)) {
    const o = element("option", "", name);
    o.value = key;
    select.append(o);
  }
  select.value = value;
  select.onchange = () => fn(select.value);
  field(parent, label, select);
  return select;
}
function colorField(parent, label, value, fn) {
  const wrap = element("div", "form-row"),
    control = element("div", "color-control"),
    input = element("input");
  const l = element("label", "", label);
  input.type = "color";
  input.id = uid();
  l.htmlFor = input.id;
  input.value = value;
  input.onchange = () => fn(input.value);
  control.append(input, element("span", "", value.toUpperCase()));
  wrap.append(l, control);
  parent.append(wrap);
}
function numeric(group, k, value, min, max, fn) {
  const l = element("label", "number-field");
  const input = element("input");
  const names = { x: "Left position", y: "Top position", w: "Width", h: "Height" };
  input.type = "number";
  input.min = min;
  input.max = max;
  input.step = 1;
  input.value = value;
  input.setAttribute("aria-label", names[k] || k);
  input.dataset.coord = k;
  input.onchange = () => fn(bound(Math.round(Number(input.value) || 0), min, max));
  l.append(element("span", "", k.toUpperCase()), input);
  group.append(l);
}
function minSize(w) {
  return w.type === "value" ? [32, 44] : [1, 1];
}
function suggestedTarget(kind, w) {
  if (["app", "focus"].includes(kind) && ["app", "focus"].includes(w.action.type))
    return w.action.target;
  return (
    {
      none: "",
      page: project.pages.find((p) => p.id !== pageId)?.id || pageId,
      native: "calculator",
      url: "https://example.com",
      app: "My app",
      focus: "My app",
      steam: "620",
      discord: "",
      counter: "Score",
      media: "playpause",
      event: "My event",
    }[kind] ?? ""
  );
}
function setReference(w, type, target) {
  w.action = { type, target };
  if (type === "native" && !w.icon) w.icon = nativeIcons[target];
}
function bindingEditor(parent, kind, name, usage) {
  if (browserHost) {
    browserHost.bindingEditor(parent, kind, name, usage);
    return;
  }
  const label = bindingBase === state.projectDigest && bindingBase ? state.bindings?.[name] : null;
  if (label) parent.append(element("p", "quiet", "On this computer · " + label));
  const b = button(
    usage === "focus"
      ? (label ? "Change executable…" : "Choose executable…")
      : label ? "Change local file…" : "Choose local " + (kind === "app" ? "app…" : "file…"),
    async () => {
      await run(async () => {
        state = await api("bind", withLocalBindings({ project, kind, target: name }));
        bindingBase = state.projectDigest || null;
        project = copy(state.project);
        saved = JSON.stringify(project);
        render();
        if (modalName === "codex-guide") codexGuide();
        notify(state.message || "Connection updated.");
      });
    },
    "wide-button",
    "folder",
  );
  b.disabled = !name;
  parent.append(b);
}
function actionEditor(parent, w) {
  choose(parent, "On tap", actionNames, w.action.type, (value) =>
    mutate(() => setReference(w, value, suggestedTarget(value, w))),
  );
  const { type, target } = w.action;
  const change = (value) =>
    mutate(() => {
      w.action.target = value;
    });
  if (type === "page") {
    choose(
      parent,
      "Destination",
      Object.fromEntries(project.pages.map((p) => [p.id, p.name])),
      target,
      change,
    );
  } else if (type === "native") {
    const tools = project.pages.length < 3 ? { ...nativeTools, "factory-menu": "Factory menu" } : nativeTools;
    choose(parent, "Keyboard tool", tools, target, (value) =>
      mutate(() => {
        if (value === "factory-menu" && (!w.icon || w.icon === nativeIcons[target])) w.icon = "grid";
        w.action.target = value;
      }),
    );
    if (target === "factory-menu")
      parent.append(element("p", "quiet", "Opens AULA’s original Home menu on the keyboard. Its return strip leads back to your Studio pages."));
  } else if (type === "url")
    textField(parent, "Website address", target, change, 2048, "https://…");
  else if (type === "steam") textField(parent, "Steam app ID", target, change, 10, "620");
  else if (type === "discord")
    textField(parent, "Channel link (optional)", target, change, 2048, "Discord Home");
  else if (type === "media") choose(parent, "Media key", mediaNames, target, change);
  else if (type === "counter") textField(parent, "Counter name", target, change, 80, "Score");
  else if (type === "event") {
    textField(parent, "Event name", target, change, 80, "My event");
    parent.append(
      element(
        "p",
        "quiet",
        browserHost
          ? "Each tap appears in Keyboard activity. You can export the session’s event log."
          : "Each tap adds this named event to the local studio-events.jsonl file for your software to read.",
      ),
    );
  } else if (type === "app" || type === "focus") {
    textField(parent, "Connection name", target, change, 80, "My app");
    if (type === "focus")
      parent.append(element("p", "quiet", "Choose the Windows .exe that owns the window. A tap brings an open window forward, including a minimized one. A closed app stays closed."));
    bindingEditor(parent, "app", target, type);
  }
  if (["url", "app", "focus", "steam", "discord", "media", "counter", "event"].includes(type))
    parent.append(
      element(
        "p",
        "quiet",
        browserHost
          ? browserHost.actionHint(type)
          : "Runs on your computer with the Studio companion.",
      ),
    );
}
function setLiveSource(w, source) {
  w.source = source;
  if (w.action?.type === "event") {
    const slot = /^threads\.([0-2])\./.exec(source.key);
    if (!codex.isCodexField(source) || !slot || Number(slot[1]) !== codex.threadSlot(w.action.target))
      delete w.action;
  }
}

function sourceEditor(parent, w) {
  choose(parent, "Read from", sourceNames, w.source.type, (value) =>
    mutate(() => {
      const source = {
        type: value,
        target:
          value === "clock"
            ? "HH:mm"
            : value === "running"
              ? "My app"
              : value === "counter"
                ? "Score"
                : "Game data",
      };
      if (value === "json") source.key = "score";
      setLiveSource(w, source);
    }),
  );
  const { type, target } = w.source;
  if (type === "clock")
    choose(
      parent,
      "Format",
      { "HH:mm": "24-hour time", "HH:mm:ss": "Time with seconds", date: "Date" },
      target || "HH:mm",
      (v) => mutate(() => (w.source.target = v)),
    );
  else if (type === "counter") {
    textField(
      parent,
      "Counter name",
      target,
      (v) => mutate(() => (w.source.target = v)),
      80,
      "Score",
    );
  } else {
    textField(parent, "Connection name", target,
      (v) => mutate(() => setLiveSource(w, { ...w.source, target: v })), 80);
    if (type === "json" && target === "Codex status") {
      const fields = { summary: "Page & attention count" };
      for (let i = 0; i < 3; i++) {
        fields["threads." + i + ".name"] = "Thread " + (i + 1) + " · Name";
        fields["threads." + i + ".status"] = "Thread " + (i + 1) + " · Status";
      }
      fields.custom = "Custom JSON field";
      const selectedField = codex.isCodexField(w.source) ? w.source.key : "custom";
      choose(parent, "Show", fields, selectedField, (key) =>
        mutate(() => setLiveSource(w, { ...w.source, key: key === "custom" ? "updatedAt" : key })),
      );
    }
    if (type === "json" && !codex.isCodexField(w.source))
      textField(
        parent,
        "JSON field",
        w.source.key || "",
        (v) => mutate(() => (w.source.key = v)),
        180,
        "player.score",
      );
    bindingEditor(parent, type === "running" ? "app" : type, target);
    if (!browserHost && (type === "text" || type === "json"))
      parent.append(
        element(
          "p",
          "quiet",
          "Choose a file your app or game updates. The companion reads its latest value.",
        ),
      );
  }
}

function hasCodexThreadRows(p) {
  return p.widgets.some((item) =>
    item.type === "value" && item.action?.type === "event" && codex.threadSlot(item.action.target) !== null);
}

function codexTouchEditor(parent, w) {
  if (w.action?.type === "event") {
    parent.append(element("p", "quiet", "Tap this row to focus the thread in Windows Terminal. Use the Windows companion."));
    return;
  }
  if (w.action?.type === "page") {
    parent.append(
      element("p", "quiet", "Opens " + project.pages.find((p) => p.id === w.action.target).name + "."),
      button("Remove page link", () => mutate(() => delete w.action), "wide-button"),
    );
    return;
  }
  const origin = page();
  const existing = project.pages.find((p) => p !== origin && hasCodexThreadRows(p));
  const create = button(existing ? "Link to Codex threads" : "Add Codex threads page", () => run(async () => {
    const threadPage = existing ?? copy((await api("templates")).codex.pages[0]);
    mutate(() => {
      if (!existing) {
        threadPage.id = uid();
        threadPage.widgets.find((item) => item.id === "title").w = 224;
        const back = makeWidget("button");
        Object.assign(back, { label: "Back", x: 240, y: 6, w: 68, h: 45, size: 16,
          action: { type: "page", target: origin.id } });
        threadPage.widgets.push(back);
        project.pages.push(threadPage);
      }
      w.action = { type: "page", target: threadPage.id };
    });
  }), "wide-button", "page");
  create.disabled = !existing && project.pages.length >= editablePageLimit();
  parent.append(create);
  if (create.disabled) parent.append(element("p", "quiet", "Free a screen page to add the thread list."));
}

function renderInspector() {
  const pane = $("inspector-content");
  pane.replaceChildren();
  if (playing) {
    const s = group(pane, "Touch preview");
    let help = browserHost
      ? "Tap a button to try it. Clocks, counters and your chosen file feeds update here. App actions are simulated."
      : "Tap a button to follow its action. The clock and counters update in this preview. App launches and external data are simulated.";
    if (codexPage(page())) {
      help = hasLiveCodexPreview()
        ? "Preview is reading your chosen Codex feed. Use Next and Previous to page through its threads."
        : "Sample threads show how the dashboard looks. Tap Next or Previous to try its controls. Connect a Codex feed to see your threads.";
    }
    s.append(element("p", "quiet", help));
    s.append(button("Return to editing", () => setPreview(false), "wide-button", "edit"));
    return;
  }
  const w = current();
  const showCodexGuide =
    !w || codex.isCodexField(w.source) || w.action?.target?.startsWith("codex.threads.");
  if (codexPage(page()) && showCodexGuide) {
    const guide = group(pane, "Codex Companion");
    guide.append(button("Connect Codex feed…", codexGuide, "wide-button", "plug"));
  }
  if (!w) {
    const s = group(pane);
    const summary = element("div", "selection-summary"),
      box = element("span", "type-box");
    box.append(ico("page"));
    const t = element("div");
    t.append(element("strong", "", page().name), element("small", "", "Page properties"));
    summary.append(box, t);
    s.append(summary);
    const props = group(pane, "Page");
    textField(
      props,
      "Name",
      page().name,
      (v) => {
        if (v.trim()) mutate(() => (page().name = v.trim()));
        else render();
      },
      80,
    );
    colorField(props, "Background", page().background, (v) =>
      mutate(() => (page().background = v)),
    );
    const body = group(pane, "Canvas");
    body.append(element("p", "quiet", "320 × 480 pixels · Portrait"));
    if (page() !== project.pages[0])
      body.append(button("Delete page", deletePage, "wide-button", "trash"));
    return;
  }
  const top = group(pane);
  const summary = element("div", "selection-summary");
  const box = element("span", "type-box");
  box.append(ico(typeGlyph[w.type], 20));
  const t = element("div");
  t.append(
    element("strong", "", typeName[w.type]),
    element("small", "", page().name + " / Widget"),
  );
  summary.append(
    box,
    t,
    iconButton("Show page properties", "close", () => {
      selected = null;
      render();
    }),
  );
  top.append(summary);
  const content = group(pane, "Content");
  textField(
    content,
    w.type === "image" ? "Image label" : w.type === "value" ? "Caption" : "Text",
    w.label,
    (v) => mutate(() => (w.label = v)),
  );
  if (w.type === "button" || w.type === "value") {
    const label = element("label", "checkline");
    const checkbox = element("input");
    checkbox.type = "checkbox";
    checkbox.checked = w.textAlign === "center";
    checkbox.onchange = () => mutate(() => {
      if (checkbox.checked) w.textAlign = "center";
      else delete w.textAlign;
    });
    label.append(checkbox, document.createTextNode("Center text"));
    content.append(label);
  }
  if (w.type === "image")
    content.append(button("Replace image…", () => beginImage(w.id), "wide-button", "picture"));
  if (w.type === "button") actionEditor(group(pane, "Touch action"), w);
  if (w.type === "value") {
    if (w.action || (codex.isCodexField(w.source) && !hasCodexThreadRows(page())))
      codexTouchEditor(group(pane, "Touch action"), w);
    sourceEditor(group(pane, "Live data"), w);
  }
  const pos = group(pane, "Position & size"),
    grid = element("div", "field-quad");
  pos.append(grid);
  const [mw, mh] = minSize(w);
  numeric(grid, "x", w.x, 0, 320 - w.w, (v) => mutate(() => (w.x = v)));
  numeric(grid, "y", w.y, 0, 480 - w.h, (v) => mutate(() => (w.y = v)));
  numeric(grid, "w", w.w, mw, 320 - w.x, (v) => mutate(() => (w.w = v)));
  numeric(grid, "h", w.h, mh, 480 - w.y, (v) => mutate(() => (w.h = v)));
  const appearance = group(pane, "Appearance"),
    pair = element("div", "field-pair");
  appearance.append(pair);
  colorField(pair, "Fill", w.color, (v) => mutate(() => (w.color = v)));
  if (w.type !== "image") {
    colorField(pair, "Text", w.textColor, (v) => mutate(() => (w.textColor = v)));
    const input = element("input");
    input.type = "number";
    input.step = 1;
    input.min = 8;
    input.max = 72;
    input.value = w.size;
    input.onchange = () =>
      mutate(() => (w.size = bound(Math.round(Number(input.value) || 20), 8, 72)));
    field(appearance, "Font size (px)", input);
  }
  if (w.type === "button") {
    choose(
      appearance,
      "Icon",
      Object.fromEntries([
        ["", "None"],
        ...widgetIcons.map((n) => [n, n.charAt(0).toUpperCase() + n.slice(1)]),
      ]),
      w.icon || "",
      (v) =>
        mutate(() => {
          if (v) w.icon = v;
          else delete w.icon;
        }),
    );
  }
  const actions = element("div", "inspector-actions");
  const z = page().widgets.indexOf(w),
    reorder = (offset) =>
      mutate(() => {
        page().widgets.splice(z, 1);
        page().widgets.splice(z + offset, 0, w);
      });
  const up = button("Forward", () => reorder(1), "small-button", "front"),
    down = button("Backward", () => reorder(-1), "small-button", "back");
  up.disabled = z >= page().widgets.length - 1;
  down.disabled = z === 0;
  actions.append(
    up,
    down,
    button("Duplicate", duplicate, "small-button", "duplicate"),
    button("Delete", removeWidget, "danger", "trash"),
  );
  pane.append(actions);
}
function findSpace(w, h) {
  for (let y = 8; y <= 480 - h; y += 8)
    for (let x = 8; x <= 320 - w; x += 8) {
      if (
        !page().widgets.some(
          (a) => x < a.x + a.w + 3 && x + w + 3 > a.x && y < a.y + a.h + 3 && y + h + 3 > a.y,
        )
      )
        return { x, y };
    }
  const offset = (page().widgets.length % 7) * 8;
  return { x: Math.min(24 + offset, 320 - w), y: Math.min(70 + offset, 480 - h) };
}
function makeWidget(type) {
  const [w, h] = { button: [132, 64], label: [160, 40], value: [170, 72], image: [128, 96] }[type];
  const widget = {
    id: uid(),
    type,
    label: { button: "Button", label: "Your text", value: "Local time", image: "Image" }[type],
    ...findSpace(w, h),
    w,
    h,
    color: type === "label" ? page().background : palette[type],
    textColor: "#ffffff",
    size: 18,
  };
  if (type === "button") widget.action = { type: "none", target: "" };
  if (type === "value") widget.source = { type: "clock", target: "HH:mm" };
  return widget;
}
const portableBytes = 23 * 1024 * 1024;
const portableSizeMessage =
  "Portable projects can be up to 23 MiB. Remove an image or replace it with a smaller one, then try again.";
function canUseImage(next, prior) {
  // Older projects can stay open while the user replaces large images one at a time.
  if (prior && next.image.length <= prior.image.length) return true;
  const affected = page();
  const widgets = prior
    ? affected.widgets.map((w) => (w === prior ? next : w))
    : [...affected.widgets, next];
  const pages = project.pages.map((p) => (p === affected ? { ...p, widgets } : p));
  const candidate = JSON.stringify({ ...project, pages }, null, 2);
  if (new Blob([candidate]).size <= portableBytes) return true;
  notify(portableSizeMessage, true);
  return false;
}
function addWidget(type, preset = {}) {
  if (playing || page().widgets.length >= 32) {
    notify("A page can hold up to 32 widgets.", true);
    return;
  }
  if (type === "image" && !preset.image) {
    beginImage(null);
    return;
  }
  const w = Object.assign(makeWidget(type), preset);
  if (type === "image" && !canUseImage(w)) return;
  mutate(() => {
    page().widgets.push(w);
    selected = w.id;
  });
}
function duplicate() {
  const w = current();
  if (!w) return;
  if (page().widgets.length >= 32) {
    notify("A page can hold up to 32 widgets.", true);
    return;
  }
  const n = copy(w);
  n.id = uid();
  n.x = Math.min(w.x + 8, 320 - w.w);
  n.y = Math.min(w.y + 8, 480 - w.h);
  if (n.type === "image" && !canUseImage(n)) return;
  mutate(() => {
    page().widgets.push(n);
    selected = n.id;
  });
}
function removeWidget() {
  const w = current();
  if (w)
    mutate(() => {
      page().widgets = page().widgets.filter((o) => o !== w);
      selected = null;
    });
}
function deletePage() {
  const p = page();
  if (p === project.pages[0]) return;
  confirmation(
    "Delete " + p.name + "?",
    "Its widgets will be removed and buttons that link here will be set to No action.",
    "Delete page",
    () => {
      mutate(() => {
        project.pages = project.pages.filter((o) => o !== p);
        for (const other of project.pages)
          for (const w of other.widgets) {
            if (w.action?.type !== "page" || w.action.target !== p.id) continue;
            if (w.type === "value") delete w.action;
            else w.action = { type: "none", target: "" };
          }
        pageId = project.pages[0].id;
        selected = null;
      });
    },
  );
}
function beginImage(id) {
  artworkId = id;
  $("image-file").value = "";
  $("image-file").click();
}
async function importImage(file) {
  if (!file) return;
  if (
    !["image/png", "image/jpeg", "image/webp"].includes(file.type) ||
    file.size > 18 * 1024 * 1024
  )
    throw Error("Choose a PNG, JPEG or WebP image under 18 MB.");
  const url = URL.createObjectURL(file);
  try {
    const img = new Image();
    img.src = url;
    await img.decode();
    const factor = Math.min(1, 640 / img.width, 960 / img.height),
      canvas = element("canvas");
    canvas.width = Math.max(1, Math.round(img.width * factor));
    canvas.height = Math.max(1, Math.round(img.height * factor));
    canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
    const image = canvas.toDataURL("image/png");
    if (image.length > 2.79e6) throw Error("This image is too large. Choose a smaller image.");
    const w = page().widgets.find((v) => v.id === artworkId);
    if (w) {
      if (canUseImage({ ...w, image }, w)) mutate(() => (w.image = image));
    } else addWidget("image", { image, label: file.name.replace(/\.[^.]+$/, "").slice(0, 200) });
  } finally {
    URL.revokeObjectURL(url);
  }
}
function pointerDown(e) {
  if (playing || drag || e.button !== 0) return;
  const target = e.target.closest(".widget");
  if (!target) {
    selected = null;
    render();
    return;
  }
  e.preventDefault();
  $("lcd").focus({ preventScroll: true });
  const w = page().widgets.find((w) => w.id === target.dataset.id),
    corner = e.target.dataset.corner;
  if (!w) return;
  selected = w.id;
  drag = {
    pid: e.pointerId,
    w,
    corner,
    px: e.clientX,
    py: e.clientY,
    origin: {x: w.x, y: w.y, w: w.w, h: w.h},
    peers: page().widgets.filter(peer => peer !== w),
    touch: e.pointerType === "touch",
    moved: false,
    initial: snapshot(),
  };
  $("lcd").setPointerCapture(e.pointerId);
  render();
}
function pointerMove(e) {
  if (!drag || e.pointerId !== drag.pid) return;
  drag.dx = e.clientX - drag.px;
  drag.dy = e.clientY - drag.py;
  if (!drag.moved && Math.hypot(drag.dx, drag.dy) < 2) return;
  drag.moved = true;
  placeDrag(e.altKey);
}

function paintGuides(guides) {
  const lcd = $("lcd");
  lcd.querySelectorAll(".alignment-guide,.spacing-guide").forEach(line => line.remove());
  for (const guide of guides) {
    const horizontalAxis = guide.axis === "x";
    const line = element("i", guide.gap === undefined ? "alignment-guide" : "spacing-guide");
    line.setAttribute("aria-hidden", "true");
    line.dataset.axis = guide.axis;
    if (guide.gap === undefined) {
      line.dataset.position = guide.position;
      // Keep a boundary guide inside the clipped LCD, including its bottom and right edges.
      const extent = horizontalAxis ? 320 : 480;
      const at = bound(guide.position - 0.5 / scale, 0, extent - 1 / scale);
      line.style[horizontalAxis ? "left" : "top"] = at + "px";
    } else {
      line.dataset.gap = guide.gap;
      line.style.left = (horizontalAxis ? guide.start : guide.cross) + "px";
      line.style.top = (horizontalAxis ? guide.cross : guide.start) + "px";
      line.style[horizontalAxis ? "width" : "height"] = guide.gap + "px";
    }
    lcd.append(line);
  }
}

function placeDrag(bypass) {
  const {w, origin, corner, peers, dx, dy, touch} = drag;
  const {rect, guides} = L99Alignment.placeWidget(origin, dx / scale, dy / scale,
    {corner, peers, min: minSize(w), scale, bypass});
  Object.assign(w, rect);
  const node = $("lcd").querySelector(".widget.selected");
  if (node) {
    if (corner) node.replaceWith(widgetNode(w));
    else {
      node.style.left = w.x + "px";
      node.style.top = w.y + "px";
    }
  }
  paintGuides(guides);
  if (!touch) $("selection-label").textContent = bypass ? "Free placement" : "Hold Alt for free placement";
  document
    .querySelectorAll("[data-coord]")
    .forEach((input) => (input.value = w[input.dataset.coord]));
}

function finishDrag(commit) {
  if (!drag) return;
  const d = drag;
  drag = null;
  if (!commit) Object.assign(d.w, d.origin);
  else if (Object.keys(d.origin).some(key => d.w[key] !== d.origin[key])) {
    past.push(d.initial);
    if (past.length > 40) past.shift();
    future = [];
  }
  const lcd = $("lcd");
  if (lcd.hasPointerCapture(d.pid)) lcd.releasePointerCapture(d.pid);
  paintGuides([]);
}

function pointerEnd(e) {
  if (!drag || e.pointerId !== drag.pid) return;
  if (e.type === "pointerup") pointerMove(e);
  finishDrag(e.type === "pointerup");
  render();
}

function dialog(title, context = "", name = "") {
  modalName = name;
  $("dialog-title").textContent = title;
  $("dialog-context").textContent = context;
  const body = $("dialog-body");
  body.replaceChildren();
  if (!$("dialog").open) $("dialog").showModal();
  return body;
}
function closeDialog() {
  if (!busy) $("dialog").close();
}
function entry(title, subtitle, glyph, fn) {
  const b = element("button", "menu-entry"),
    label = element("span");
  b.type = "button";
  b.append(ico(glyph, 19));
  label.append(element("strong", "", title));
  if (subtitle) label.append(element("small", "", subtitle));
  b.append(label, ico("chevronRight", 13));
  b.onclick = fn;
  return b;
}
function confirmation(title, description, yes, fn, back = closeDialog) {
  const b = dialog(title);
  b.append(element("p", "quiet", description));
  const row = element("div", "dialog-footer");
  row.append(
    button("Cancel", back, "secondary"),
    button(
      yes,
      () => {
        closeDialog();
        fn();
      },
      "primary",
    ),
  );
  b.append(row);
}
async function run(fn) {
  if (busy) return;
  busy = true;
  document.querySelector(".workspace").inert = true;
  document.querySelector(".topbar").inert = true;
  $("dialog").setAttribute("aria-busy", "true");
  $("dialog-close").disabled = true;
  const original = $("dialog-body").querySelector(".dialog-error");
  if (original) original.remove();
  try {
    await fn();
  } catch (e) {
    const msg = e?.message || String(e);
    if ($("dialog").open) $("dialog-body").prepend(element("p", "dialog-error", msg));
    else notify(msg, true);
  } finally {
    busy = false;
    document.querySelector(".workspace").inert = false;
    document.querySelector(".topbar").inert = false;
    $("dialog").removeAttribute("aria-busy");
    $("dialog-close").disabled = false;
  }
}
function resetProject(next, remember = true) {
  finishDrag(false);
  if (remember) checkpoint();
  browserHost?.replaceProject();
  projectLineage = uid();
  project = copy(next);
  bindingBase = null;
  pageId = project.pages[0].id;
  selected = null;
  playing = false;
  previewNative = "";
  zoom = null;
  counters = new Map();
  codexPreview.reset();
  desktopCodexPreview = null;
  render();
  $("dialog").close();
}
async function saveProject(quiet = false) {
  finishDrag(true);
  const result = await api("save", withLocalBindings({ project }));
  state = result;
  bindingBase = state.projectDigest || null;
  project = copy(result.project);
  saved = JSON.stringify(project);
  render();
  if (!quiet)
    notify(browserHost ? "Project saved in this browser." : "Project saved on this computer.");
}
function exportProject() {
  const blob = new Blob([JSON.stringify(project, null, 2)], { type: "application/json" });
  if (blob.size > portableBytes) throw Error(portableSizeMessage);
  const url = URL.createObjectURL(blob);
  const a = element("a");
  a.href = url;
  a.download =
    (project.name.replace(/[<>:"/\\|?*\x00-\x1f]/g, "-").trim() || "L99 project") + ".l99.json";
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 3000);
}
function projectMenu() {
  const body = dialog("Project", "L99 Studio", "project");
  const label = textField(
    body,
    "Project name",
    project.name,
    (v) => {
      if (v.trim()) {
        checkpoint();
        project.name = v.trim();
        render();
      } else label.value = project.name;
    },
    100,
  );
  body.append(element("hr", "menu-divider"));
  const list = element("div", "menu-list");
  list.append(
    entry("New project", "Start blank or use a template", "plus", templateMenu),
    entry("Import project", "Load a shared .l99.json design", "folder", () => {
      $("import-file").value = "";
      $("import-file").click();
    }),
    entry("Export project", "Download an editable project file", "download", () =>
      run(() => {
        exportProject();
        $("dialog").close();
      }),
    ),
    entry(
      "Save project",
      browserHost ? "Keep this design in this browser" : "Keep this design on this computer",
      "save",
      () =>
        run(async () => {
          await saveProject();
          $("dialog").close();
        }),
    ),
  );
  if (browserHost) {
    body.append(list);
    return;
  }
  body.append(
    list,
    element("hr", "menu-divider"),
    button(
      "Quit Studio",
      () => {
        confirmation(
          "Quit L99 Studio?",
          (dirty() ? "Your latest edits have not been saved. " : "") +
            "The local editor and its running companion will close.",
          "Quit Studio",
          () =>
            run(async () => {
              await api("quit", {});
              saved = JSON.stringify(project);
              const pane = dialog("Studio closed");
              pane.append(
                element("p", "quiet", "You can close this tab. Open L99 Studio again to continue."),
              );
              $("dialog-close").hidden = true;
            }),
          projectMenu,
        );
      },
      "secondary",
    ),
  );
}
function templateMenu() {
  run(async () => {
    const templates = await api("templates"),
      body = dialog("New project", "Project templates"),
      list = element("div", "menu-list");
    for (const [key, title, sub, glyph] of [
      ["starter", "Desk setup", "Discord, Steam, a clock and keyboard tools", "layout"],
      ["codex", "Codex Companion", "Thread names, live statuses and attention requests", "terminal"],
      ["game", "Game desk", "Session counter, live game score and media controls", "gamepad"],
      ["stock", "Factory tools", "Editable shortcuts to the L99’s built-in tools", "keyboard"],
      ["blank", "Blank canvas", "One empty Home page", "page"],
    ]) {
      if (!templates[key]) continue;
      list.append(
        entry(title, sub, glyph, () => {
          const swap = () => resetProject(templates[key]);
          if (dirty())
            confirmation(
              "Replace the current design?",
              "Export or save your changes first if you want to keep them. Undo also restores this design during this session.",
              "Use template",
              swap,
              templateMenu,
            );
          else swap();
        }),
      );
    }
    body.append(list);
  });
}
function codexGuide() {
  const body = dialog("Connect Codex", "Codex Companion", "codex-guide");
  const start = setupSection(body, "1. Enable the feed at sign-in",
    "On your Windows PC with Codex CLI, extract the ZIP into a folder you’ll keep. Double-click Enable Codex Feed at sign-in.cmd once. The feed starts in the background immediately and at each Windows sign-in, without an open console.");
  const download = element("a", "small-button", "Download Codex Feed for Windows");
  download.href = "./downloads/L99-Codex-Feed-Windows.zip";
  download.download = "L99-Codex-Feed-Windows.zip";
  const options = element("details", "quiet");
  options.append(
    element("summary", "", "Manual start and startup settings"),
    element("p", "", "For a manual session, open Start Codex Feed.cmd and leave its window open. To turn off automatic startup, open Disable Codex Feed at sign-in.cmd."),
  );
  start.append(download, options);
  const file = setupSection(body, "2. Choose Codex status.json",
    "Choose Codex status.json in the extracted folder. One selection connects every thread field. If this file is already linked, extract updates into the same folder to keep that connection.");
  bindingEditor(file, "json", "Codex status");
  setupSection(body, "3. Open the dashboard",
    browserHost ? "Preview reads your selected file. Install this design from Keyboard setup and connect the keyboard to this tab for live thread updates." :
      "Preview reads the feed for your saved design. Install the design from Keyboard setup, then start its companion for live thread updates.");
}
function newPage() {
  if (project.pages.length >= editablePageLimit()) return;
  const body = dialog("Add a page");
  const input = textField(body, "Page name", "Page " + (project.pages.length + 1), () => {}, 80);
  const l = element("label", "checkline"),
    check = element("input");
  check.type = "checkbox";
  check.checked = page().widgets.length < 32;
  check.disabled = page().widgets.length >= 32;
  l.append(check, document.createTextNode("Add navigation buttons between these pages"));
  body.append(l);
  const row = element("div", "dialog-footer");
  row.append(
    button("Cancel", closeDialog, "secondary"),
    button(
      "Add page",
      () => {
        const name = input.value.trim();
        if (!name) {
          input.focus();
          return;
        }
        const previous = page(),
          next = { id: uid(), name, background: previous.background, widgets: [] };
        mutate(() => {
          if (check.checked) {
            const to = makeWidget("button");
            Object.assign(to, {
              label: name,
              icon: "arrow",
              action: { type: "page", target: next.id },
            });
            previous.widgets.push(to);
          }
          project.pages.push(next);
          pageId = next.id;
          selected = null;
          if (check.checked)
            next.widgets.push({
              ...makeWidget("button"),
              label: previous.name,
              icon: "home",
              x: 12,
              y: 418,
              w: 296,
              h: 50,
              action: { type: "page", target: previous.id },
            });
        });
        closeDialog();
      },
      "primary",
      "plus",
    ),
  );
  body.append(row);
  input.focus();
  input.select();
}
function integrationsMenu() {
  const body = dialog("Add an integration", "Widget library"),
    list = element("div", "menu-list");
  const integrations = [
    ...(project.pages.length < 3 ? [[
      "button", "Factory menu", "Open AULA’s original touchscreen menu", "grid",
      { action: { type: "native", target: "factory-menu" } },
    ]] : []),
    [
      "value", "Codex thread", "Show a thread name or status from the Codex feed", "terminal",
      {label: "Thread status", source: {type: "json", target: "Codex status", key: "threads.0.status"}},
    ],
    [
      "button",
      "Discord",
      "Open Discord or a specific channel",
      "chat",
      { action: { type: "discord", target: "" }, color: "#7757c4" },
    ],
    [
      "button",
      "Steam game",
      "Launch a game by its Steam app ID",
      "gamepad",
      { action: { type: "steam", target: "620" }, color: "#52755e" },
    ],
    [
      "button",
      "Desktop app",
      "Open a program on this computer",
      "terminal",
      { action: { type: "app", target: "My app" } },
    ],
    [
      "button",
      "Focus a running app",
      "Bring an existing Windows app window to the front",
      "monitor",
      { label: "Focus app", action: { type: "focus", target: "My app" } },
    ],
    [
      "button",
      "Website",
      "Open a link in your browser",
      "globe",
      { action: { type: "url", target: "https://example.com" } },
    ],
    [
      "button",
      "Media control",
      "Play, pause, skip or change volume",
      "music",
      { action: { type: "media", target: "playpause" } },
    ],
    [
      "button",
      "Custom event",
      "Publish a named tap for your own software",
      "bolt",
      { action: { type: "event", target: "My event" } },
    ],
    [
      "button",
      "Keyboard tool",
      "Open Calculator or another built-in tool",
      "calculator",
      { action: { type: "native", target: "calculator" } },
    ],
    [
      "value",
      "App status",
      "Show whether a selected program is running",
      "monitor",
      { source: { type: "running", target: "My app" } },
    ],
    [
      "value",
      "Game data",
      "Read a value from a local JSON file",
      "activity",
      { source: { type: "json", target: "Game data", key: "player.score" } },
    ],
    [
      "value",
      "Text feed",
      "Display text maintained by another app",
      "note",
      { source: { type: "text", target: "Text feed" } },
    ],
    ["counter", "Tap counter", "Add a count button and a matching live total", "plus", {}],
  ];
  for (const [type, title, desc, glyph, fields] of integrations) {
    list.append(
      entry(title, browserHost ? browserHost.integrationHint(title, desc) : desc, glyph, () => {
        if (type === "counter") {
          if (page().widgets.length > 30) {
            notify("A counter pair needs two available widget slots.", true);
            return;
          }
          mutate(() => {
            const count = makeWidget("button"),
              name = "Score";
            Object.assign(count, {
              label: "Add point",
              icon: "bolt",
              action: { type: "counter", target: name },
            });
            page().widgets.push(count);
            const total = makeWidget("value");
            Object.assign(total, { label: "Score", source: { type: "counter", target: name } });
            page().widgets.push(total);
            selected = count.id;
          });
        } else
          addWidget(type, {
            label: title,
            ...(type === "button" ? { icon: glyph } : {}),
            ...fields,
          });
        closeDialog();
      }),
    );
  }
  body.append(list);
}
function setupSection(parent, title, description) {
  const s = element("section", "dialog-section");
  s.append(element("h3", "", title), element("p", "quiet", description));
  parent.append(s);
  return s;
}
const factoryUrl =
  "https://www.aulastar.com/uploads/soft/20240621/L99%20reset%20firmware%202026.5.25.zip";
function hardwareDialog() {
  const body = dialog("Keyboard setup", project.name, "hardware");
  if (browserHost) {
    browserHost.hardwareDialog(body, project);
    return;
  }
  body.append(element("div", "device-status", state.device?.label || "No keyboard detected"));
  const f = setupSection(
    body,
    "Factory resources",
    state.firmware?.ready
      ? "Verified AULA resources are ready on this computer."
      : "Import AULA’s May 2026 L99 reset ZIP once. Studio uses its original screen resources and updater.",
  );
  const frow = element("div", "action-row");
  const download = element("a", "small-button", "Get AULA package");
  download.href = factoryUrl;
  download.rel = "noopener noreferrer";
  download.target = "_blank";
  frow.append(
    download,
    button(
      state.firmware?.ready ? "Change file…" : "Select ZIP or BIN…",
      () => operate("firmware", {}),
      "secondary",
      "folder",
    ),
  );
  f.append(frow);
  const s = setupSection(
    body,
    "Build your layout",
    "Create the screen image for this design. You can build while the keyboard is disconnected.",
  );
  const ready = state.build?.ready && !dirty();
  if (ready) {
    const line = element("p", "status-line", "Current build ready");
    line.title = state.build.sha256 || "";
    s.append(line);
  }
  const sr = element("div", "action-row");
  sr.append(
    button(
      ready ? "Rebuild image" : "Build image",
      () => operate("build", { project }),
      "primary",
      "layers",
    ),
  );
  if (ready)
    sr.append(button("Build folder", () => operate("folder", { project }), "secondary", "folder"));
  s.append(sr);
  const deploy = setupSection(
    body,
    "Install on keyboard",
    "Use AULA’s resource updater to install the compiled layout over USB.",
  );
  const deployButton = button("Install layout…", () => installDialog(false), "secondary", "upload");
  deployButton.disabled = !ready;
  deploy.append(deployButton);
  const c = setupSection(
    body,
    "PC companion",
    "Keep Studio running for app buttons, counters and live values. Navigation and built-in tools work on the keyboard.",
  );
  const runtimeStatus = element(
    "p",
    "status-line",
    state.companion?.message ||
      (state.companion?.running ? "Companion running" : "Companion stopped"),
  );
  runtimeStatus.id = "runtime-status";
  c.append(runtimeStatus);
  const running = Boolean(state.companion?.running);
  c.append(
    button(
      running ? "Stop companion" : "Start companion",
      () => {
        if (running) {
          operate("companion", { enabled: false, project });
          return;
        }
        reviewCompanion();
      },
      "secondary",
      running ? "close" : "play",
    ),
  );
  const port = state.companion?.restartPort;
  if (running && port) {
    c.append(
      button("Restart display USB…", () => confirmation(
        "Restart the L99 display on " + port + "?",
        "Wait for any AULA update to finish and close the updater first. Windows will ask for permission to restart the display interface. Studio will restart the companion and reset its session counters. Your layout stays on the keyboard.",
        "Restart display USB",
        () => operate("restart-display", { port, confirmed: true }),
        hardwareDialog,
      ), "secondary"),
    );
  }
  c.append(button("Open events folder", () => operate("events", {}), "small-button", "folder"));
  const restore = setupSection(
    body,
    "Factory layout",
    "Restore AULA’s original screen layout using the same resource updater.",
  );
  restore.append(button("Restore factory layout…", () => installDialog(true), "secondary"));
}
function reviewCompanion() {
  const body = dialog("Start companion?", project.name),
    labels = [];
  for (const p of project.pages)
    for (const w of p.widgets) {
      const a = w.action,
        s = w.source;
      if (a && !["none", "page", "native"].includes(a.type))
        labels.push(
          (w.label || "Button") + " · " + actionNames[a.type] + (a.target ? " · " + a.target : ""),
        );
      if (s)
        labels.push(
          (w.label || "Live value") +
            " · " +
            sourceNames[s.type] +
            (s.target ? " · " + s.target : ""),
        );
    }
  body.append(
    element(
      "p",
      "quiet",
      "These widgets will use this computer when the matching keyboard layout is active.",
    ),
  );
  const list = element("ul", "connection-list");
  for (const name of [...new Set(labels)]) list.append(element("li", "", name));
  if (!labels.length)
    body.append(element("p", "status-line", "This layout only uses built-in screen features."));
  else body.append(list);
  const row = element("div", "dialog-footer");
  row.append(
    button("Back", hardwareDialog, "secondary"),
    button(
      "Start companion",
      () => operate("companion", { enabled: true, project }),
      "primary",
      "play",
    ),
  );
  body.append(row);
}
function installDialog(stock) {
  const body = dialog(
    stock ? "Restore factory layout?" : "Install screen layout?",
    stock ? "Factory resources" : project.name,
  );
  body.append(
    element(
      "p",
      "warning",
      "The resource update replaces the screen layout and photo/GIF slots. Disconnecting power during installation can leave the screen needing recovery.",
    ),
  );
  const list = element("ol", "install-list");
  [
    "Connect the L99 directly by USB and switch it on.",
    "Open the AULA updater below. If you supplied a raw BIN, select HFD_ISP_TOOL_V1.31.exe in the complete AULA resource editor folder when prompted.",
    "Hold Fn and press X, 0, 6 in sequence. Release Fn and check that the keyboard shows Bootloader.",
    "Press Start in AULA’s updater. Keep power and USB connected until verification reaches 100% and shows OK.",
  ].forEach((text) => list.append(element("li", "", text)));
  body.append(list);
  const row = element("div", "dialog-footer");
  row.append(
    button("Back", hardwareDialog, "secondary"),
    button(
      "Open AULA updater",
      () => operate(stock ? "restore" : "updater", stock ? {} : { project }),
      "primary",
      "upload",
    ),
  );
  body.append(row);
}
async function operate(path, payload) {
  await run(async () => {
    const progress = element(
      "p",
      "status-line",
      {
        firmware: "Waiting for your factory file…",
        build: "Building the screen image…",
        companion: "Updating the companion…",
        "restart-display": "Waiting for Windows to restart the display interface…",
        updater: "Preparing the AULA updater…",
        restore: "Preparing the factory layout…",
        folder: "Opening the build folder…",
        events: "Opening the local events folder…",
      }[path],
    );
    $("dialog-body").prepend(progress);
    try {
      if ((path === "build" || (path === "companion" && payload.enabled)) && dirty())
        await saveProject(true);
      const storesProject = path === "build" || (path === "companion" && payload.enabled);
      state = await api(path, storesProject ? withLocalBindings(payload) : payload);
      if (storesProject) bindingBase = state.projectDigest || null;
      render();
      hardwareDialog();
      if (state.message) $("dialog-body").prepend(element("p", "status-line", state.message));
      else if (path === "updater" || path === "restore")
        $("dialog-body").prepend(
          element(
            "p",
            "status-line",
            "AULA updater opened. Enter the bootloader, press Start, and keep USB connected through verification.",
          ),
        );
    } finally {
      progress.remove();
    }
  });
}
function keydown(e) {
  if (drag) {
    if (e.key === "Escape") {
      e.preventDefault();
      finishDrag(false);
      render();
    } else if (e.key === "Alt") {
      e.preventDefault();
      if (drag.moved) placeDrag(true);
    } else if ((e.ctrlKey || e.metaKey) && ["s", "z", "y", "d"].includes(e.key.toLowerCase())) {
      finishDrag(true);
      render();
    } else {
      return;
    }
    if (e.key === "Alt" || e.key === "Escape") return;
  }
  if (busy) return;
  if (
    $("dialog").open ||
    !project ||
    ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)
  )
    return;
  const mod = e.ctrlKey || e.metaKey,
    key = e.key.toLowerCase();
  if (mod && key === "s") {
    e.preventDefault();
    run(() => saveProject());
    return;
  }
  if (playing) {
    if (e.key === "Escape") setPreview(false);
    return;
  }
  if (mod && (key === "z" || key === "y")) {
    e.preventDefault();
    undo(key === "y" || e.shiftKey);
    return;
  }
  if (mod && key === "d") {
    e.preventDefault();
    duplicate();
    return;
  }
  if (e.key === "Delete") {
    e.preventDefault();
    removeWidget();
    return;
  }
  if (e.key === "Escape") {
    selected = null;
    render();
    return;
  }
  const delta = { ArrowUp: [0, -1], ArrowDown: [0, 1], ArrowLeft: [-1, 0], ArrowRight: [1, 0] }[
      e.key
    ],
    w = current();
  if (delta && w) {
    e.preventDefault();
    const amount = e.shiftKey ? 8 : 1;
    mutate(() => {
      w.x = bound(w.x + delta[0] * amount, 0, 320 - w.w);
      w.y = bound(w.y + delta[1] * amount, 0, 480 - w.h);
    });
  }
}
function listen() {
  $("project-menu").onclick = projectMenu;
  $("hardware").onclick = $("device-card").onclick = hardwareDialog;
  $("save-project").onclick = () => run(() => saveProject());
  $("add-page").onclick = newPage;
  $("add-integration").onclick = integrationsMenu;
  $("library-grid").onclick = (e) => {
    const b = e.target.closest("[data-add]");
    if (b) addWidget(b.dataset.add);
  };
  $("edit-mode").onclick = () => setPreview(false);
  $("play-mode").onclick = () => setPreview(true);
  $("undo").onclick = () => undo();
  $("redo").onclick = () => undo(true);
  $("zoom-out").onclick = () => {
    zoom = bound(Math.round(scale * 100 - 10) / 100, 0.25, 2);
    fit();
  };
  $("zoom-in").onclick = () => {
    zoom = bound(Math.round(scale * 100 + 10) / 100, 0.25, 2);
    fit();
  };
  $("zoom-fit").onclick = () => {
    zoom = null;
    fit();
  };
  $("toggle-grid").onclick = () => {
    const hidden = $("stage").classList.toggle("no-grid");
    $("toggle-grid").setAttribute("aria-pressed", String(!hidden));
  };
  $("lcd").onpointerdown = pointerDown;
  $("lcd").onpointermove = pointerMove;
  $("lcd").onpointerup = $("lcd").onpointercancel = $("lcd").onlostpointercapture = pointerEnd;
  document.addEventListener("keyup", (e) => {
    if (drag && e.key === "Alt" && drag.moved) placeDrag(false);
  });
  window.addEventListener("blur", () => {
    if (drag) {
      finishDrag(false);
      render();
    }
  });
  $("dialog-close").onclick = closeDialog;
  $("dialog").addEventListener("cancel", (e) => {
    if (busy) e.preventDefault();
  });
  $("dialog").addEventListener("close", () => (modalName = ""));
  document.addEventListener("keydown", keydown);
  $("image-file").onchange = () => run(() => importImage($("image-file").files[0]));
  $("import-file").onchange = () => {
    const file = $("import-file").files[0];
    if (!file) return;
    run(async () => {
      if (file.size > 32 * 1024 * 1024) throw Error("Choose a Studio JSON project under 32 MB.");
      let raw;
      try {
        raw = JSON.parse(await file.text());
      } catch {
        throw Error("This file is not valid project JSON.");
      }
      const checked = await api("validate", { project: raw });
      resetProject(checked.project);
      notify(
        browserHost
          ? "Design imported. Review its connections before connecting the keyboard."
          : "Design imported. Review its connections before starting the companion.",
      );
    });
  };
  new ResizeObserver(fit).observe($("artboard-space"));
  window.addEventListener("beforeunload", (e) => {
    if (dirty()) {
      e.preventDefault();
      e.returnValue = "";
    }
  });
  setInterval(() => {
    if (!project) return;
    for (const line of $("lcd").querySelectorAll("[data-live]")) {
      const w = page().widgets.find((w) => w.id === line.dataset.live);
      if (w) line.textContent = valuePreview(w);
    }
  }, 1000);
}
async function init() {
  try {
    const [initial, assets, codexModule] = await Promise.all([
      api("state"),
      browserHost ? browserHost.loadIcons() : fetch("/icons.json").then((r) => {
        if (!r.ok) throw Error("Studio icons could not be loaded.");
        return r.json();
      }),
      browserHost ? browserHost.codex : import("./codex.js"),
    ]);
    codex = codexModule;
    codexPreview = new codex.CodexPager();
    state = initial;
    bindingBase = initial.projectDigest || null;
    glyphs = assets;
    widgetIcons = Object.keys(assets).sort();
    project = copy(state.project);
    saved = JSON.stringify(project);
    pageId = project.pages[0].id;
    selected = page().widgets.find((w) => w.type === "button")?.id || null;
    hydrateIcons();
    listen();
    render();
    if (browserHost) {
      browserHost.ready({
        currentProject: () => project,
        exportProject,
        openSetup: hardwareDialog,
        openProjects: projectMenu,
        openTemplates: templateMenu,
        notify,
        onDeviceLabel(label) {
          state.device = { label };
          $("device-label").textContent = label;
        },
        helpDialog: (title) => dialog(title, "L99 Studio", "help"),
      });
      return;
    }
    if (initial.desktopApiVersion !== desktopApiVersion) notify(restartDesktopMessage, true);
    let lastStatus = 0;
    setInterval(async () => {
      if (busy || document.hidden) return;
      if (modalName !== "hardware" && Date.now() - lastStatus < 15000) return;
      lastStatus = Date.now();
      try {
        const fresh = await api("status");
        const previous = state.companion;
        Object.assign(state, fresh);
        $("device-label").textContent = state.device?.label || "No keyboard detected";
        if (modalName === "hardware" && $("dialog").open) {
          if (previous?.running !== state.companion?.running ||
              previous?.restartPort !== state.companion?.restartPort) hardwareDialog();
          else if ($("runtime-status"))
            $("runtime-status").textContent =
              state.companion?.message ||
              (state.companion?.running ? "Companion running" : "Companion stopped");
        }
      } catch {
        /* Keep local design edits when the desktop companion exits. */
      }
    }, 2000);
  } catch (e) {
    const body = dialog("Studio could not open");
    body.append(
      element("p", "quiet", e.message),
      button("Retry", () => location.reload(), "wide-button"),
    );
  }
}
init();
