import { validateProject } from "./model.js";
import { loadProject, saveProject } from "./storage.js";
import { connectDevice } from "./device/index.js";
import * as codex from "./codex.js";
import { loadAsset } from "./assets.js";

const FACTORY_URL =
  "https://www.aulastar.com/uploads/soft/20240621/L99%20reset%20firmware%202026.5.25.zip";
const byId = (id) => document.getElementById(id);
const clone = (value) => structuredClone(value);
const desktopOnly = new Set(["app", "focus", "media", "running"]);
const fileBindings = new Map();
const previewSnapshots = new WeakMap();
let filePreviews = new WeakMap();
const liveCodexPager = new codex.CodexPager();
const events = [];
let templates, saved, shell, loadWarning;
let session,
  connecting = false,
  linkStatus = "",
  projectNumber = 0;
let sessionProject = "",
  sessionProjectName = "",
  setupBody,
  setupTab = "install";
let factoryFile,
  exportType = "kit",
  output,
  generating = false,
  progressText = "",
  buildError = "";

function node(tag, text, className) {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  if (className) item.className = className;
  return item;
}
function button(text, fn, className = "secondary") {
  const b = node("button", text, className);
  b.type = "button";
  b.addEventListener("click", fn);
  return b;
}
function link(text, href, className) {
  const a = node("a", text, className);
  a.href = href;
  a.rel = "noopener noreferrer";
  a.target = "_blank";
  return a;
}
function details(title, text) {
  const d = node("details", undefined, "web-details");
  d.append(node("summary", title), node("p", text));
  return d;
}
function message(error) {
  return error?.message || String(error);
}
function serialAvailable() {
  return window.isSecureContext && typeof navigator.serial?.requestPort === "function";
}
function deviceLabel() {
  if (connecting) return "Connecting…";
  return session?.connected ? "Connected · " + sessionProjectName : "Connect via USB";
}
function webState() {
  return {
    project: clone(saved),
    device: { label: deviceLabel() },
    bindings: {},
    firmware: { ready: !!factoryFile },
    companion: { running: !!session?.connected },
    build: { ready: !!output },
  };
}
async function api(path, payload) {
  if (path === "state") {
    templates = await loadAsset("templates");
    try {
      saved = await loadProject();
    } catch {
      loadWarning =
        "Browser storage is unavailable or the saved project could not be read. Use Project → Export project to keep a copy.";
    }
    saved ??= validateProject(templates.starter);
    return webState();
  }
  if (path === "templates") return clone(templates);
  if (path === "validate") return { project: validateProject(payload.project) };
  if (path === "save") {
    try {
      saved = await saveProject(payload.project);
    } catch (error) {
      throw new Error(message(error) + " You can still export this design from the Project menu.");
    }
    return webState();
  }
  throw new Error("That operation is available in L99 Studio for Windows.");
}

function replaceProject() {
  projectNumber++;
  liveCodexPager.reset();
  filePreviews = new WeakMap();
  fileBindings.clear();
  events.length = 0;
  linkStatus = "";
  buildError = "";
  if (byId("web-link")) byId("web-link").hidden = true;
  if (session) void disconnect();
  clearOutput();
}
function actionHint(type) {
  if (desktopOnly.has(type))
    return "Configure this action in your design, then use the Windows companion to run it.";
  if (type === "counter" || type === "event")
    return "Keep this tab connected while using this widget.";
  return "Tapping the keyboard offers a link in this tab. Click the link to open it.";
}
function integrationHint(title, fallback) {
  return (
    {
      "Desktop app": "Launch with the Windows companion",
      "Focus a running app": "Bring an open window forward with the Windows companion",
      "App status": "Check a process with the Windows companion",
      "Media control": "Send a media key with the Windows companion",
      "Steam game": "Offer the game's Steam link or launch with Windows",
      "Custom event": "See a named touch event in Keyboard activity",
      "Text feed": "Show text from a file you choose",
      "Game data": "Display a field from a game’s JSON file",
    }[title] || fallback
  );
}
function checkFile(file, kind) {
  if (!file) throw new Error("Choose a file.");
  if (kind === "json" && file.size > 524288) throw new Error("Choose a JSON file up to 512 KiB.");
  if (kind === "json" && !/\.json$/i.test(file.name)) throw new Error("Choose a .json file.");
  return file;
}
function bindDataFile(kind, name, parent) {
  if (!name) return;
  const generation = projectNumber;
  const assign = (entry) => {
    if (generation !== projectNumber) return;
    fileBindings.set(name, { ...entry, kind });
    parent.replaceChildren();
    fileControls(parent, kind, name);
  };
  if (typeof window.showOpenFilePicker === "function") {
    window
      .showOpenFilePicker({
        multiple: false,
        types:
          kind === "json"
            ? [{ description: "JSON data", accept: { "application/json": [".json"] } }]
            : [
                {
                  description: "Text data",
                  accept: { "text/plain": [".txt", ".log", ".csv", ".md"] },
                },
              ],
      })
      .then(async ([handle]) => {
        const file = checkFile(await handle.getFile(), kind);
        assign({ handle, name: file.name });
      })
      .catch((e) => {
        if (e.name !== "AbortError") shell.notify(message(e), true);
      });
    return;
  }
  const picker = node("input");
  picker.type = "file";
  picker.accept = kind === "json" ? ".json" : ".txt,.csv,.log,.md,text/plain";
  picker.onchange = () => {
    try {
      if (picker.files[0]) {
        const file = checkFile(picker.files[0], kind);
        assign({ file, name: file.name });
      }
    } catch (e) {
      shell.notify(message(e), true);
    }
  };
  picker.click();
}
function fileControls(parent, kind, name) {
  const binding = fileBindings.get(name);
  const chosen = binding?.kind === kind;
  parent.append(
    node(
      "p",
      chosen
        ? (binding.handle ? "Live file · " : "File snapshot · ") + binding.name
        : "Choose a local " +
            (kind === "json" ? "JSON" : "text") +
            " file for this browser session.",
      "web-hint",
    ),
  );
  parent.append(
    node(
      "p",
      kind === "json"
        ? "JSON files up to 512 KiB. Preview shows the selected field."
        : "Preview shows the last nonempty line of your text file or game log.",
      "web-hint",
    ),
  );
  const pick = button(
    chosen ? "Change file…" : "Choose file…",
    () => bindDataFile(kind, name, parent),
    "wide-button",
  );
  pick.disabled = !name;
  parent.append(pick);
  if (chosen)
    parent.append(
      button(
        "Disconnect file",
        () => {
          fileBindings.delete(name);
          parent.replaceChildren();
          fileControls(parent, kind, name);
        },
        "wide-button",
      ),
    );
  if (typeof window.showOpenFilePicker !== "function")
    parent.append(
      node("p", "This browser reads a snapshot. Choose the file again to refresh it.", "web-hint"),
    );
}
function bindingEditor(parent, kind, name, usage) {
  if (kind === "app") {
    if (usage === "focus") {
      parent.append(
        node("p", "Export this design, then import it in L99 Studio for Windows. Select this button and choose the app’s .exe. Start the Windows companion to use it on the keyboard.", "web-hint"),
        button("Export for Windows Studio…", () => {
          try {
            shell.exportProject();
          } catch (error) {
            shell.notify(message(error), true);
          }
        }, "wide-button"),
      );
      return;
    }
    parent.append(
      node(
        "p",
        "Choose the executable in L99 Studio for Windows. This connection name travels with your project.",
        "web-hint",
      ),
    );
    return;
  }
  const group = node("div");
  parent.append(group);
  fileControls(group, kind, name);
}
async function readBinding(binding) {
  try {
    const file = binding.handle ? await binding.handle.getFile() : binding.file;
    if (binding.kind === "text") {
      const tail = await file.slice(-65536).text();
      const lines = tail.split(/[\r\n\v\f\u001c-\u001e\u0085\u2028\u2029]/);
      return {
        value:
          lines
            .reverse()
            .find((line) => line.trim())
            ?.trim() || "",
      };
    }
    if (file.size > 524288) return { error: "JSON too large" };
    const bytes = await file.arrayBuffer();
    try {
      const text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
      // Retain large integer tokens on engines with JSON.parse source support.
      const value = JSON.parse(text, (_key, item, context) =>
        typeof item === "number" && !Number.isSafeInteger(item) && /^-?\d+$/.test(context?.source)
          ? context.source
          : item,
      );
      return { value };
    } catch {
      return { error: "Invalid data" };
    }
  } catch {
    return { error: "File unavailable" };
  }
}
function bindingSnapshot(binding, pollFiles) {
  // Each hardware poll gets its own cache. A single preview refresh may update several fields.
  if (pollFiles) {
    if (!pollFiles.has(binding)) pollFiles.set(binding, readBinding(binding));
    return pollFiles.get(binding);
  }
  let entry = previewSnapshots.get(binding);
  if (!entry || Date.now() > entry.expires) {
    entry = { expires: Infinity, result: readBinding(binding) };
    entry.result.then(() => {
      entry.expires = Date.now() + 250;
    });
    previewSnapshots.set(binding, entry);
  }
  return entry.result;
}
async function readValue(widget, pager = liveCodexPager, pollFiles) {
  const source = widget.source,
    binding = fileBindings.get(source.target);
  const isThread = codex.isCodexField(source);
  const unbound = () => (isThread ? pager.value(source, null) : "Choose a file");
  if (!binding || binding.kind !== source.type) return unbound();
  const snapshot = await bindingSnapshot(binding, pollFiles);
  if (binding !== fileBindings.get(source.target)) return unbound();
  if (snapshot.error) {
    if (!isThread) return snapshot.error;
    pager.reset();
    return source.key === "summary"
      ? snapshot.error === "File unavailable"
        ? "Feed unavailable"
        : "Invalid feed"
      : "";
  }
  let value = snapshot.value;
  if (isThread) return pager.value(source, value);
  if (source.type === "text") return value;
  for (let key of source.key ? source.key.split(".") : []) {
    if (Array.isArray(value)) {
      if (!/^\d+$/.test(key)) return "Field missing";
      key = String(Number(key));
    }
    if (value === null || typeof value !== "object" || !Object.hasOwn(value, key))
      return "Field missing";
    value = value[key];
  }
  if (value === null) return "null";
  return ["string", "boolean", "number"].includes(typeof value) ? String(value) : "Choose a field";
}

function previewValue(widget, pager) {
  const source = widget.source,
    binding = fileBindings.get(source.target);
  if (!binding || binding.kind !== source.type) return "Choose a file";
  let row = filePreviews.get(widget);
  if (!row || row.binding !== binding || row.key !== source.key) {
    row = { binding, key: source.key, value: "Reading…", updated: 0, pending: false };
    filePreviews.set(widget, row);
  }
  if (!row.pending && Date.now() - row.updated >= 2000) {
    row.pending = true;
    readValue(widget, pager).then((value) => {
      row.value = value.slice(0, 200);
      row.updated = Date.now();
      row.pending = false;
    });
  }
  return row.value;
}

function safeLink(url) {
  try {
    const parsed = new URL(url);
    return ["http:", "https:"].includes(parsed.protocol) && !parsed.username && !parsed.password
      ? parsed
      : null;
  } catch {
    return null;
  }
}
function onEvent(event) {
  const at = new Date().toISOString();
  const row = {
    at,
    type: event.type,
    page: event.page,
    widget: event.widget,
    label: event.label,
    target: event.target,
  };
  if (event.type === "counter") row.value = event.value;
  if (event.type === "link") {
    const url = safeLink(event.url);
    if (!url) return;
    row.url = url.href;
    byId("web-link-title").textContent = event.label || "Keyboard link";
    byId("web-link-host").textContent = url.host;
    byId("web-open-link").href = url.href;
    byId("web-link").hidden = false;
  }
  events.push(row);
  if (events.length > 100) events.shift();
  if (event.type === "event") {
    liveCodexPager.move(event.target);
    window.dispatchEvent(new CustomEvent("l99-widget-event", { detail: clone(row) }));
  }
  if (event.type === "unsupported")
    shell.notify((event.label || "This action") + " runs in L99 Studio for Windows.");
  if (setupTab === "activity" || event.type === "link") refreshSetup();
}
function setStatus(status) {
  linkStatus = String(status);
  shell?.onDeviceLabel(deviceLabel());
  const line = byId("web-session-status");
  if (line) line.textContent = linkStatus;
}
async function connect() {
  if (connecting || session) return;
  const generation = projectNumber;
  let selected;
  try {
    selected = clone(shell.currentProject());
    liveCodexPager.reset();
    connecting = true;
    linkStatus = "Choose the L99 serial port in your browser.";
    // The chooser needs the original click's transient user activation.
    const pending = connectDevice(selected, {
      readValue: (widget, pollFiles) => readValue(widget, liveCodexPager, pollFiles),
      onStatus: (s) => {
        if (generation === projectNumber) setStatus(s);
      },
      onEvent: (e) => {
        if (generation === projectNumber) onEvent(e);
      },
    });
    refreshSetup();
    shell.onDeviceLabel(deviceLabel());
    const opened = await pending;
    if (generation !== projectNumber) {
      await opened.disconnect();
      return;
    }
    session = opened;
    sessionProject = JSON.stringify(selected);
    sessionProjectName = selected.name;
    opened.closed.finally(() => {
      if (session !== opened) return;
      session = null;
      sessionProject = "";
      sessionProjectName = "";
      linkStatus = opened.status || "Disconnected.";
      shell.onDeviceLabel(deviceLabel());
      refreshSetup();
    });
    setStatus(opened.status || "Connected.");
  } catch (error) {
    if (generation === projectNumber) linkStatus = message(error);
  } finally {
    connecting = false;
    shell.onDeviceLabel(deviceLabel());
    refreshSetup();
  }
}
async function disconnect() {
  const current = session;
  if (!current) return;
  try {
    await current.disconnect();
  } catch (error) {
    linkStatus = message(error);
  } finally {
    if (session === current) session = null;
    sessionProject = "";
    sessionProjectName = "";
    shell?.onDeviceLabel(deviceLabel());
    refreshSetup();
  }
}
function showConnection(body, project) {
  body.append(
    node("h3", "Live connection"),
    node(
      "p",
      "Connect the L99 directly by USB and use its normal wired mode. Keep this tab open for live values and keyboard taps.",
      "web-hint",
    ),
  );
  const ready = serialAvailable(),
    status = node("div", undefined, "web-status");
  status.append(
    node(
      "strong",
      session?.connected
        ? "Connected to " + sessionProjectName
        : connecting
          ? "Choosing keyboard"
          : "Keyboard disconnected",
    ),
  );
  const line = node(
    "p",
    linkStatus || "The keyboard must already have the resource image for this project.",
  );
  line.id = "web-session-status";
  status.append(line);
  body.append(status);
  const linkButton = button(
    session ? "Disconnect keyboard" : "Connect keyboard",
    session ? disconnect : connect,
    session ? "secondary" : "primary",
  );
  linkButton.disabled = connecting || (!session && !ready);
  body.append(linkButton);
  if (!ready)
    body.append(
      node(
        "p",
        !window.isSecureContext
          ? "Use the HTTPS version of this page to connect over USB."
          : "This browser supports the editor and layout export. For live USB, open Studio in a desktop browser with Web Serial, such as Chrome or Edge.",
        "web-note",
      ),
    );
  if (session && sessionProject !== JSON.stringify(project))
    body.append(
      node(
        "p",
        "The connection is using the design you started with. After installing your revised layout, disconnect and reconnect to use it.",
        "web-note",
      ),
    );
  body.append(
    details(
      "Using this layout for the first time?",
      "Choose Install layout to download the Windows install kit. Once the updater finishes, open a Studio page on the keyboard and connect it here. Close any desktop companion using the same display port.",
    ),
  );
  body.append(
    button(
      "Install layout",
      () => {
        setupTab = "install";
        refreshSetup();
      },
      "wide-button",
    ),
  );
}
function showActivity(body) {
  body.append(
    node("h3", "Keyboard activity"),
    node("p", "The most recent 100 confirmed actions from this session appear here.", "web-hint"),
  );
  if (!events.length) {
    body.append(
      node(
        "p",
        "Connect a matching layout and tap a browser integration on the keyboard.",
        "web-note",
      ),
    );
    return;
  }
  const list = node("ol", undefined, "web-events");
  for (const event of [...events].reverse()) {
    const row = node("li"),
      time = node("time", new Date(event.at).toLocaleTimeString());
    row.append(
      time,
      node(
        "span",
        event.type === "counter"
          ? event.target + " · " + event.value
          : event.type === "event"
            ? "Event · " + event.target
            : event.label || event.type,
      ),
    );
    if (event.url) row.append(link("Open ↗", event.url));
    list.append(row);
  }
  body.append(
    button(
      "Export activity (.jsonl)",
      () => {
        const data = events.map((e) => JSON.stringify(e)).join("\n") + "\n";
        const url = URL.createObjectURL(new Blob([data], { type: "application/x-ndjson" }));
        const a = node("a");
        a.href = url;
        a.download = "l99-events.jsonl";
        a.click();
        setTimeout(() => URL.revokeObjectURL(url), 30000);
      },
      "secondary",
    ),
    list,
  );
}

const formats = {
  kit: {
    label: "Windows install kit (.zip)",
    action: "Build install kit",
    download: "Download install kit",
  },
  image: {
    label: "Screen resource image (.bin)",
    action: "Build screen image",
    download: "Download screen image",
  },
  stock: {
    label: "Restore factory layout (.zip)",
    action: "Build restore kit",
    download: "Download restore kit",
  },
};
function clearOutput() {
  if (output) URL.revokeObjectURL(output.url);
  output = null;
}
function setProgress(percent, label) {
  progressText = label + " · " + Math.round(percent) + "%";
  const line = byId("web-build-progress");
  if (line) line.textContent = progressText;
}
async function build() {
  if (generating || !factoryFile) return;
  const generation = projectNumber,
    format = exportType,
    file = factoryFile;
  const original = JSON.stringify(shell.currentProject());
  try {
    const p = format === "stock" ? shell.currentProject() : validateProject(shell.currentProject());
    generating = true;
    progressText = "Preparing resources…";
    buildError = "";
    clearOutput();
    refreshSetup();
    let blob;
    if (format === "image") {
      const { buildResources } = await import("./compiler/index.js");
      const result = await buildResources(p, file, { onProgress: setProgress });
      blob = result.blob;
    } else {
      const { buildInstallKit } = await import("./kit.js");
      blob = await buildInstallKit(p, file, { onProgress: setProgress, stock: format === "stock" });
    }
    if (generation !== projectNumber || original !== JSON.stringify(shell.currentProject())) return;
    const stem =
      p.name
        .replace(/[^a-zA-Z0-9_-]+/g, "-")
        .replace(/^-|-$/g, "")
        .slice(0, 48) || "layout";
    output = {
      url: URL.createObjectURL(blob),
      snapshot: original,
      name:
        format === "image"
          ? "UartTFT-II_Flash.bin"
          : format === "stock"
            ? "L99-factory-restore.zip"
            : "L99-" + stem + "-install.zip",
    };
    shell.notify(
      "Your " + (format === "image" ? "screen image" : "Windows kit") + " is ready to download.",
    );
  } catch (error) {
    if (generation === projectNumber) buildError = message(error);
  } finally {
    generating = false;
    progressText = "";
    refreshSetup();
  }
}
function list(items) {
  const steps = node("ol", undefined, "web-help-list");
  for (const text of items) steps.append(node("li", text));
  return steps;
}
function installGuide() {
  const guide = node("details", undefined, "web-details");
  guide.append(
    node("summary", "How to install on your L99"),
    list([
      "Extract the install kit to a folder on Windows. Close any Studio USB session or companion using the keyboard.",
      "Keep the keyboard switched on and directly connected by USB. Open HFD_ISP_TOOL_V1.31.exe from the extracted folder.",
      "Hold Fn and press X, 0, then 6. Release Fn and check that the LCD says Bootloader.",
      "Press Start in AULA’s updater and keep power and USB connected until it reports 100% and OK.",
      "After the keyboard returns to Home, open Connect in this tab to use your live widgets.",
    ]),
  );
  return guide;
}
function showInstall(body) {
  body.append(
    node("h3", "Install a layout"),
    node(
      "p",
      "Build your layout in this browser, then use AULA’s updater on Windows to put it on your L99.",
      "web-hint",
    ),
  );
  const source = node("p", undefined, "web-hint");
  source.append(
    "Start with the ",
    link("original AULA L99 reset ZIP", FACTORY_URL),
    ". Choose the downloaded May 2026 ZIP below.",
  );
  body.append(source);
  const picker = node("input");
  picker.type = "file";
  picker.accept = ".zip,.bin";
  picker.hidden = true;
  picker.onchange = () => {
    if (!picker.files.length) return;
    factoryFile = picker.files[0];
    if (/\.bin$/i.test(factoryFile.name)) exportType = "image";
    clearOutput();
    buildError = "";
    refreshSetup();
  };
  const f = node("div", undefined, "web-file"),
    pick = button(factoryFile ? "Change source…" : "Choose factory ZIP…", () => picker.click());
  pick.disabled = generating;
  f.append(pick, picker, node("span", factoryFile?.name || "No file selected", "web-file-name"));
  body.append(f);
  const label = node("label", "Build format", "web-control"),
    select = node("select");
  for (const [value, format] of Object.entries(formats)) {
    const o = node("option", format.label);
    o.value = value;
    o.selected = exportType === value;
    o.disabled = value !== "image" && factoryFile && !/\.zip$/i.test(factoryFile.name);
    select.append(o);
  }
  select.disabled = generating;
  select.onchange = () => {
    exportType = select.value;
    clearOutput();
    buildError = "";
    refreshSetup();
  };
  label.append(select);
  body.append(label);
  body.append(
    node(
      "p",
      exportType === "stock"
        ? "The restore kit installs AULA’s original screen layout. Installing it replaces your custom layout and can erase saved photos and GIFs."
        : exportType === "image"
          ? "Use the .bin with AULA’s resource-only editor. Choose a Windows install kit for a ready-to-use folder."
          : "The kit includes AULA’s verified resource updater and your screen image. Installing it replaces the current layout and can erase saved photos and GIFs.",
      "web-note",
    ),
  );
  const actions = node("div", undefined, "web-resource-actions"),
    run = button(formats[exportType].action, build, output ? "secondary" : "primary");
  run.disabled = !factoryFile || generating;
  actions.append(run);
  if (output) {
    const download = node("a", formats[exportType].download, "primary");
    download.href = output.url;
    download.download = output.name;
    actions.append(download);
  }
  body.append(actions);
  const line = node("p", buildError || progressText, "web-hint");
  line.id = "web-build-progress";
  line.setAttribute("role", buildError ? "alert" : "status");
  body.append(line);
  const guide = installGuide();
  if (output && exportType !== "image") guide.open = true;
  body.append(guide);
}
function refreshSetup() {
  if (!setupBody?.closest("dialog")?.open || byId("dialog-title").textContent !== "Keyboard setup")
    return;
  const project = shell.currentProject();
  if (output && output.snapshot !== JSON.stringify(project)) clearOutput();
  setupBody.replaceChildren();
  const tabs = node("div", undefined, "web-tabs");
  tabs.setAttribute("aria-label", "Keyboard setup views");
  for (const [key, title] of [
    ["install", "Install layout"],
    ["connect", "Connect"],
    ["activity", "Activity"],
  ]) {
    const tab = button(
      title,
      () => {
        setupTab = key;
        refreshSetup();
      },
      "web-tab",
    );
    tab.setAttribute("aria-pressed", String(setupTab === key));
    tabs.append(tab);
  }
  setupBody.append(tabs);
  if (setupTab === "install") showInstall(setupBody);
  else if (setupTab === "connect") showConnection(setupBody, project);
  else showActivity(setupBody);
  if (setupTab !== "activity" && !byId("web-link").hidden) {
    const pending = node("p", undefined, "web-note");
    pending.append(
      "Keyboard link · ",
      link(byId("web-link-title").textContent, byId("web-open-link").href),
    );
    setupBody.append(pending);
  }
}
function hardwareDialog(body) {
  setupBody = body;
  refreshSetup();
}
function quickStart() {
  const body = shell.helpDialog("Quick start");
  body.append(
    list([
      "Select a tile to edit its label, colors, touch action and size. Drag tiles into place or add one from the Widget library.",
      "Use Pages to create another screen. Give a button a Go to page action to link the screens. Preview lets you test the touch layout.",
      "Save keeps this design in this browser. Choose Project → Export project to share it or keep a backup.",
      "Open Keyboard setup to build a Windows install kit, then connect this tab for live integrations.",
    ]),
  );
  const actions = node("div", undefined, "web-resource-actions");
  actions.append(
    button("Choose a template", shell.openTemplates),
    button(
      "Keyboard setup",
      () => {
        setupTab = "install";
        shell.openSetup();
      },
      "primary",
    ),
  );
  body.append(actions);
}
function ready(api) {
  shell = api;
  shell.onDeviceLabel(deviceLabel());
  byId("hardware").onclick = () => {
    setupTab = "install";
    shell.openSetup();
  };
  byId("device-card").onclick = () => {
    setupTab = "connect";
    shell.openSetup();
  };
  const help = button("?", quickStart, "web-help");
  help.setAttribute("aria-label", "Quick start");
  help.title = "Quick start";
  byId("save-project").before(help);
  byId("web-dismiss-link").onclick = () => {
    byId("web-link").hidden = true;
  };
  if (loadWarning) shell.notify(loadWarning, true);
}
window.L99BrowserHost = Object.freeze({
  api,
  codex,
  loadIcons: () => loadAsset("icons"),
  hasCodexFeed: () => fileBindings.get("Codex status")?.kind === "json",
  clearPreviewValues: () => {
    filePreviews = new WeakMap();
  },
  actionHint,
  integrationHint,
  previewValue,
  bindingEditor,
  replaceProject,
  hardwareDialog,
  ready,
});
const editor = node("script");
editor.src = new URL("./shared/studio.js", document.baseURI).href;
editor.onerror = () => {
  document.body.replaceChildren(
    node("p", "Studio could not load the editor. Reload the page to try again.", "web-note"),
  );
};
document.head.append(editor);
window.addEventListener("pagehide", (event) => {
  if (session) void disconnect();
  if (!event.persisted) clearOutput();
});
