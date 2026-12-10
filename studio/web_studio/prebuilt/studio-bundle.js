// L99 Studio browser sources 9bc45c5e5c7ee4cf07c90dc103af0fdd6673be3429aa2d90198ebd4453fc4c67
(() => {
  var __defProp = Object.defineProperty;
  var __getOwnPropNames = Object.getOwnPropertyNames;
  var __esm = (fn, res, err) => function __init() {
    if (err) throw err[0];
    try {
      return fn && (res = (0, fn[__getOwnPropNames(fn)[0]])(fn = 0)), res;
    } catch (e) {
      throw err = [e], e;
    }
  };
  var __export = (target, all) => {
    for (var name in all)
      __defProp(target, name, { get: all[name], enumerable: true });
  };

  // web_studio/model.js
  function localPage(page) {
    return page.widgets.every((w) => w.type !== "value" && ["none", "native", "page"].includes(w.action?.type ?? "none"));
  }
  function requireValue(ok, message2) {
    if (!ok) throw new Error(message2);
  }
  function object(value, field2) {
    requireValue(value !== null && typeof value === "object" && !Array.isArray(value), field2 + " must be an object.");
    return value;
  }
  function text(value, field2, limit, optional = false) {
    requireValue(
      typeof value === "string" && [...value].length <= limit && (optional || value.trim()),
      field2 + " needs text of at most " + limit + " characters."
    );
    requireValue(!/[\u0000-\u001f\u007f\ud800-\udfff]/u.test(value), field2 + " contains an unsupported character.");
    return value;
  }
  function id(value, field2) {
    requireValue(typeof value === "string" && /^[A-Za-z0-9_-]{1,64}$/.test(value), field2 + " needs a valid ID.");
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
    let target = text(raw.target === void 0 ? "" : raw.target, "Button target", 2048, true).trim();
    switch (type) {
      case "none":
        target = "";
        break;
      case "native":
        requireValue(nativeTools.has(target), "Choose a built-in L99 tool.");
        break;
      case "page":
        id(target, "Destination page");
        break;
      case "app":
      case "focus":
        target = binding(target);
        break;
      case "event":
      case "counter":
        target = named(target, "Action name");
        break;
      case "media":
        requireValue(mediaControls.has(target), "Choose a media control.");
        break;
      case "steam":
        requireValue(/^[1-9][0-9]{0,9}$/.test(target) && Number(target) <= 4294967295, "Enter a numeric Steam game ID.");
        break;
      case "discord":
        requireValue(!target || /^https:\/\/discord\.com\/channels\/(?:@me|[0-9]{1,20})(?:\/[0-9]{1,20}){0,2}\/?$/.test(target), "Choose a Discord channel link.");
        break;
      case "url": {
        let url;
        try {
          url = new URL(target);
        } catch {
        }
        const authority = /^https?:\/\/([^/?#]+)/i.exec(target)?.[1];
        requireValue(
          authority && !authority.includes("@") && !/[\s\\]/.test(target) && url?.hostname,
          "Enter an http or https address without credentials or spaces."
        );
        break;
      }
      default:
        throw new Error("Choose a supported button action.");
    }
    return { type, target };
  }
  function source(raw) {
    object(raw, "Live value source");
    const { type } = raw;
    let target = raw.target === void 0 ? "" : raw.target;
    if (type === "clock") {
      requireValue(["", "HH:mm", "HH:mm:ss", "date"].includes(target), "Choose a clock format.");
      return { type, target: target || "HH:mm" };
    }
    if (type === "counter") return { type, target: named(target, "Counter name") };
    requireValue(["text", "json", "running"].includes(type), "Choose a supported live value.");
    target = binding(target);
    if (type !== "json") return { type, target };
    const key = text(raw.key === void 0 ? "" : raw.key, "JSON field", 180, true).trim();
    requireValue(!key || key.split(".").every(Boolean), "Separate JSON field names with single dots.");
    return { type, target, key };
  }
  function crc32(bytes, previous = 0) {
    let crc = ~previous;
    for (let i = 0; i < bytes.length; i++) crc = crcTable[(crc ^ bytes[i]) & 255] ^ crc >>> 8;
    return ~crc >>> 0;
  }
  function png(value) {
    const bad = "Choose a valid, still PNG of up to 2 MiB and four megapixels.";
    requireValue(typeof value === "string" && value.startsWith(pngPrefix) && value.length - pngPrefix.length <= 4 * Math.ceil(maxImageBytes / 3), bad);
    const encoded = value.slice(pngPrefix.length);
    requireValue(encoded.length % 4 === 0 && !/[^A-Za-z0-9+/=]/.test(encoded), bad);
    let bytes;
    try {
      bytes = Uint8Array.from(atob(encoded), (c) => c.charCodeAt(0));
    } catch {
      throw new Error(bad);
    }
    const view = new DataView(bytes.buffer);
    requireValue(bytes.length >= 45 && bytes.length <= maxImageBytes && view.getUint32(0) === 2303741511 && view.getUint32(4) === 218765834, bad);
    let hasData = false;
    for (let p = 8; p + 12 <= bytes.length; ) {
      const length = view.getUint32(p);
      const end = p + 8 + length;
      requireValue(end + 4 <= bytes.length && crc32(bytes.subarray(p + 4, end)) === view.getUint32(end), bad);
      const chunk = view.getUint32(p + 4);
      if (p === 8) {
        requireValue(chunk === 1229472850 && length === 13, bad);
        const pixels = view.getUint32(p + 8) * view.getUint32(p + 12);
        requireValue(pixels > 0 && pixels <= 4e6, bad);
      }
      requireValue(chunk !== 1633899596, bad);
      if (chunk === 1229209940) hasData = true;
      if (chunk === 1229278788) {
        requireValue(hasData && !length, bad);
        return value;
      }
      p = end + 4;
    }
    throw new Error(bad);
  }
  function widget(raw) {
    object(raw, "Widget");
    const { type } = raw;
    requireValue(["label", "button", "value", "image"].includes(type), "Choose a supported widget type.");
    const x = integer(raw.x, "Left", 0, 319), y = integer(raw.y, "Top", 0, 479);
    const result2 = {
      id: id(raw.id, "Widget"),
      type,
      x,
      y,
      w: integer(raw.w, "Width", 1, 320 - x),
      h: integer(raw.h, "Height", 1, 480 - y),
      label: text(raw.label === void 0 ? "" : raw.label, "Label", 200, true),
      size: integer(raw.size === void 0 ? 20 : raw.size, "Font size", 8, 72),
      color: color(raw.color === void 0 ? "#26333f" : raw.color),
      textColor: color(raw.textColor === void 0 ? "#ffffff" : raw.textColor)
    };
    if (raw.icon) {
      requireValue(icons.has(raw.icon), "Choose a Studio icon.");
      result2.icon = raw.icon;
    }
    if (type === "button") {
      result2.action = action(raw.action);
    }
    if (type === "value") {
      requireValue(result2.w >= 32 && result2.h >= 44, "A live value needs at least 32 × 44 pixels.");
      result2.source = source(raw.source);
      if (Object.hasOwn(raw, "action")) {
        const tap = action(raw.action);
        const slot = /^codex\.threads\.open\.([0-2])$/.exec(tap.target)?.[1];
        const field2 = /^threads\.([0-2])\.(name|status)$/.exec(result2.source.key)?.[1];
        requireValue(
          tap.type === "page" || tap.type === "event" && result2.source.type === "json" && result2.source.target === "Codex status" && slot !== void 0 && slot === field2,
          "Choose a page or the matching Codex thread for this live value."
        );
        result2.action = tap;
      }
    }
    if (type === "image") result2.image = png(raw.image);
    if ((type === "button" || type === "value") && Object.hasOwn(raw, "textAlign")) {
      requireValue(raw.textAlign === "center", "Choose a supported text alignment.");
      result2.textAlign = "center";
    }
    return result2;
  }
  function requiredBindings(project) {
    const connections = /* @__PURE__ */ new Map();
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
  function validateProject(raw) {
    object(raw, "Project");
    requireValue(raw.version === 1, "Open an L99 Studio format 1 project.");
    requireValue(Array.isArray(raw.pages) && raw.pages.length > 0 && raw.pages.length <= 3, "Create one to three pages.");
    const name = text(raw.name, "Project name", 100);
    const ids = /* @__PURE__ */ new Set();
    const pages = raw.pages.map((p) => {
      object(p, "Page");
      const pageId = id(p.id, "Page");
      requireValue(!ids.has(pageId), "Use a unique ID for every page.");
      ids.add(pageId);
      requireValue(Array.isArray(p.widgets) && p.widgets.length <= 32, "Use at most 32 widgets on a page.");
      const widgets = p.widgets.map(widget);
      requireValue(new Set(widgets.map((w) => w.id)).size === widgets.length, "Use unique widget IDs on each page.");
      return {
        id: pageId,
        name: text(p.name, "Page name", 80),
        background: color(p.background === void 0 ? "#10161f" : p.background),
        widgets
      };
    });
    for (const page of pages) for (const w of page.widgets) {
      if (w.action?.type === "page") requireValue(ids.has(w.action.target), "Choose an existing destination page.");
      if (w.action?.type === "native" && w.action.target === "factory-menu")
        requireValue(pages.length <= 2, "The factory menu needs one display page. Use up to two custom pages with it.");
    }
    const project = { version: 1, name, pages };
    requiredBindings(project);
    return project;
  }
  function sorted(value) {
    if (Array.isArray(value)) return value.map(sorted);
    if (!value || typeof value !== "object") return value;
    return Object.fromEntries(Object.keys(value).sort().map((key) => [key, sorted(value[key])]));
  }
  async function projectDigest(project) {
    const bytes = new TextEncoder().encode(JSON.stringify(sorted(validateProject(project))));
    const sha = await crypto.subtle.digest("SHA-256", bytes);
    return Array.from(new Uint8Array(sha), (b) => b.toString(16).padStart(2, "0")).join("");
  }
  async function projectSignature(project) {
    const hash = await projectDigest(project);
    return [0, 4].map((i) => parseInt(hash.slice(i, i + 4), 16) || 1);
  }
  var nativeTools, mediaControls, icons, pngPrefix, maxImageBytes, crcTable;
  var init_model = __esm({
    "web_studio/model.js"() {
      nativeTools = new Set("settings display lighting music stats memo keypad calculator touchpad gif factory-menu".split(" "));
      mediaControls = new Set("mute volumedown volumeup next previous playpause".split(" "));
      icons = new Set("chat gamepad calculator clock music keyboard bolt settings grid monitor folder activity external globe layers terminal home sun moon play note arrow heart headphones sliders".split(" "));
      pngPrefix = "data:image/png;base64,";
      maxImageBytes = 2 * 1024 * 1024;
      crcTable = Uint32Array.from({ length: 256 }, (_, value) => {
        for (let bit = 0; bit < 8; bit++) value = value >>> 1 ^ (value & 1 ? 3988292384 : 0);
        return value >>> 0;
      });
    }
  });

  // web_studio/device/protocol.js
  function draining(port) {
    return drainingPorts.get(port);
  }
  function finishInBackground(port, promise) {
    const cleanup = promise.catch(() => {
    }).finally(() => {
      if (drainingPorts.get(port) === cleanup) drainingPorts.delete(port);
    });
    drainingPorts.set(port, cleanup);
  }
  function valueAddress(page, slot) {
    return FIRST_VALUE + (page * 32 + slot) * TEXT_WORDS;
  }
  function valueSlot(addr) {
    return Number.isInteger(addr) && addr >= FIRST_VALUE && addr <= valueAddress(2, 31) && (addr - FIRST_VALUE) % TEXT_WORDS === 0;
  }
  function crc16(bytes) {
    let crc = 65535;
    for (const byte of bytes) {
      crc ^= byte;
      for (let i = 0; i < 8; i++) crc = crc >>> 1 ^ (crc & 1 ? 40961 : 0);
    }
    return crc;
  }
  function frame(body) {
    const crc = crc16(body);
    return Uint8Array.of(90, 165, body.length + 2, ...body, crc & 255, crc >>> 8);
  }
  function delay(ms, signal) {
    return new Promise((resolve, reject) => {
      if (signal?.aborted) return reject(signal.reason);
      const timer = setTimeout(() => {
        signal?.removeEventListener("abort", abort);
        resolve();
      }, ms);
      function abort() {
        clearTimeout(timer);
        reject(signal.reason);
      }
      signal?.addEventListener("abort", abort, { once: true });
    });
  }
  async function bounded(promise, ms, message2, signal) {
    let timer;
    let abort;
    const interrupt = new Promise((_, reject) => {
      timer = setTimeout(() => reject(new Error(message2)), ms);
      abort = () => reject(signal.reason);
      if (signal?.aborted) abort();
      else signal?.addEventListener("abort", abort, { once: true });
    });
    try {
      return await Promise.race([promise, interrupt]);
    } finally {
      clearTimeout(timer);
      signal?.removeEventListener("abort", abort);
    }
  }
  async function withScreen(port, signal, use) {
    signal.throwIfAborted();
    if (draining(port)) throw new Error("The previous serial request is still closing. Reconnect the keyboard.");
    const opening = port.open({
      baudRate: 115200,
      dataBits: 8,
      stopBits: 1,
      parity: "none",
      flowControl: "none",
      bufferSize: 4096
    });
    try {
      await bounded(opening, 5e3, "The browser timed out opening the L99 port. Reconnect the keyboard.", signal);
    } catch (error) {
      finishInBackground(port, opening.then(() => port.close()));
      throw error;
    }
    let reader, writer, failed = false;
    try {
      signal.throwIfAborted();
      await bounded(
        port.setSignals({ dataTerminalReady: false, requestToSend: false }),
        3e3,
        "Could not configure the L99 serial control lines.",
        signal
      );
      reader = port.readable.getReader();
      writer = port.writable.getWriter();
      return await use(new Screen(reader, writer, signal));
    } catch (error) {
      failed = true;
      throw error;
    } finally {
      if (failed) {
        await bounded(
          Promise.allSettled([reader?.cancel(), writer?.abort()]),
          1500,
          "Timed out stopping the serial streams."
        ).catch(() => {
        });
      }
      reader?.releaseLock();
      writer?.releaseLock();
      const closing = port.close();
      try {
        await bounded(closing, 5e3, "The browser could not close the L99 port. Reconnect the keyboard.");
      } catch (error) {
        finishInBackground(port, closing);
        throw error;
      }
    }
  }
  var PAGE, COMMAND, TEXT_WORDS, USB_FILTER, FIRST_VALUE, drainingPorts, Screen;
  var init_protocol = __esm({
    "web_studio/device/protocol.js"() {
      PAGE = 28672;
      COMMAND = 1536;
      TEXT_WORDS = 20;
      USB_FILTER = Object.freeze({ usbVendorId: 61167, usbProductId: 9866 });
      FIRST_VALUE = 2048;
      drainingPorts = /* @__PURE__ */ new WeakMap();
      Screen = class {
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
          await bounded(this.writer.write(frame(body)), 5e3, "The L99 USB write timed out.", this.signal);
          this.nextTransfer = performance.now() + 180;
        }
        async bytes(count, deadline) {
          while (this.buffer.length < count) {
            this.signal.throwIfAborted();
            const remaining = deadline - performance.now();
            if (remaining <= 0) throw new Error("The L99 display did not reply in normal wired mode.");
            const { value, done } = await bounded(
              this.reader.read(),
              remaining,
              "The L99 display did not reply in normal wired mode.",
              this.signal
            );
            if (done) throw new Error("The L99 closed its display connection.");
            if (!value?.length || value.length > 4096) throw new Error("Unexpected L99 USB data.");
            const combined = new Uint8Array(this.buffer.length + value.length);
            combined.set(this.buffer);
            combined.set(value, this.buffer.length);
            this.buffer = combined;
          }
          const result2 = this.buffer.slice(0, count);
          this.buffer = this.buffer.subarray(count);
          return result2;
        }
        async read(addr, count) {
          if (!(addr === PAGE && count === 1 || addr === COMMAND && count === 4 || valueSlot(addr) && count === TEXT_WORDS)) throw new Error("Invalid Studio read.");
          const request = Uint8Array.of(3, addr >>> 8, addr & 255, 0, count);
          await this.send(request);
          const deadline = performance.now() + 1500;
          while (true) {
            const [a, b, size] = await this.bytes(3, deadline);
            if (a !== 90 || b !== 165 || size < 3 || size > 64) throw new Error("Unexpected L99 reply header.");
            const packet = await this.bytes(size, deadline);
            const reply = packet.subarray(0, -2);
            if (crc16(reply) !== (packet[size - 2] | packet[size - 1] << 8)) throw new Error("L99 reply checksum failed.");
            if ((reply[0] === 16 || reply[0] === 3) && reply[1] === 255 && reply.length === 2) continue;
            if (reply.length !== request.length + count * 2 || !request.every((b2, i) => reply[i] === b2)) {
              throw new Error("The L99 replied to a different display request.");
            }
            this.nextTransfer = performance.now() + 180;
            return reply.subarray(request.length);
          }
        }
        async clearTouch() {
          await this.send(Uint8Array.of(16, COMMAND >>> 8, COMMAND & 255, 0, 0, 0, 0));
        }
        async setValue(addr, bytes) {
          if (!valueSlot(addr) || !(bytes instanceof Uint8Array) || bytes.length !== TEXT_WORDS * 2) {
            throw new Error("Invalid Studio value field.");
          }
          await this.send(Uint8Array.of(16, addr >>> 8, addr & 255, ...bytes));
        }
      };
    }
  });

  // web_studio/assets.js
  async function fetchAsset(name) {
    const url = new URL("./data/" + files[name], document.baseURI);
    if (url.protocol === "file:")
      throw new Error("Extract the complete L99 Studio ZIP, then open index.html from that folder.");
    const response = await fetch(url, { mode: "same-origin" });
    if (!response.ok) throw new Error("Studio could not load " + files[name] + ". Reload and try again.");
    return response.json();
  }
  function loadAsset(name) {
    if (!Object.hasOwn(files, name)) throw new Error("Unknown Studio asset.");
    const packaged = globalThis.L99StudioAssets?.[name];
    if (packaged !== void 0) return Promise.resolve(packaged);
    if (!requests.has(name)) {
      requests.set(name, fetchAsset(name).catch((error) => {
        requests.delete(name);
        throw error;
      }));
    }
    return requests.get(name);
  }
  var files, requests;
  var init_assets = __esm({
    "web_studio/assets.js"() {
      files = {
        templates: "templates.json",
        icons: "icons.json",
        vendorFiles: "vendor-files.json"
      };
      requests = /* @__PURE__ */ new Map();
    }
  });

  // web_studio/compiler/factory.js
  async function sha256(bytes) {
    if (!globalThis.crypto?.subtle) throw new Error("Open Studio over HTTPS or localhost to verify the resource file.");
    const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
    return Array.from(digest, (byte) => byte.toString(16).padStart(2, "0")).join("");
  }
  async function viewSlice(file, begin, size) {
    if (begin < 0 || size < 0 || begin + size > file.size) throw new Error("The factory ZIP is incomplete.");
    return new DataView(await file.slice(begin, begin + size).arrayBuffer());
  }
  async function screenMember(file) {
    if (file.size < 22 || file.size > 64 * MIB) throw new Error("Choose the original AULA May 2026 reset ZIP.");
    const tailSize = Math.min(file.size, 65557);
    const tail = await viewSlice(file, file.size - tailSize, tailSize);
    let end = tailSize - 22;
    while (end >= 0) {
      if (tail.getUint32(end, true) === 101010256 && end + 22 + tail.getUint16(end + 20, true) === tailSize) break;
      end--;
    }
    if (end < 0) throw new Error("The selection is not the supported AULA ZIP or factory BIN.");
    const count = tail.getUint16(end + 10, true);
    const dirSize = tail.getUint32(end + 12, true);
    const dirStart = tail.getUint32(end + 16, true);
    if (tail.getUint32(end + 4, true) !== 0 || tail.getUint16(end + 8, true) !== count || count > 64 || dirSize > 131072 || dirStart + dirSize > file.size - tailSize + end) {
      throw new Error("Unexpected directory in the factory ZIP.");
    }
    const dir = await viewSlice(file, dirStart, dirSize);
    let pos = 0, total = 0, member = null;
    for (let index = 0; index < count; index++) {
      if (pos + 46 > dirSize || dir.getUint32(pos, true) !== 33639248) throw new Error("Invalid factory ZIP directory.");
      const size = dir.getUint32(pos + 24, true);
      total += size;
      if (size === SCREEN_PACKAGE_SIZE) {
        if (member) throw new Error("The ZIP contains multiple screen packages.");
        member = {
          flags: dir.getUint16(pos + 8, true),
          method: dir.getUint16(pos + 10, true),
          compressedSize: dir.getUint32(pos + 20, true),
          localOffset: dir.getUint32(pos + 42, true)
        };
      }
      pos += 46 + dir.getUint16(pos + 28, true) + dir.getUint16(pos + 30, true) + dir.getUint16(pos + 32, true);
    }
    if (!member || pos !== dirSize || total > 256 * MIB) throw new Error("Choose the supported L99 May 2026 reset ZIP.");
    const local = await viewSlice(file, member.localOffset, 30);
    if (local.getUint32(0, true) !== 67324752 || member.flags & 1 || local.getUint16(6, true) !== member.flags || local.getUint16(8, true) !== member.method || ![0, 8].includes(member.method)) throw new Error("Unsupported factory ZIP entry.");
    const offset = member.localOffset + 30 + local.getUint16(26, true) + local.getUint16(28, true);
    if (offset + member.compressedSize > dirStart) throw new Error("Truncated screen package in the factory ZIP.");
    return { payload: file.slice(offset, offset + member.compressedSize), method: member.method };
  }
  function limitedStream(blob) {
    let offset = 0;
    return new ReadableStream({
      async pull(controller) {
        if (offset === blob.size) {
          controller.close();
          return;
        }
        const bytes = new Uint8Array(await blob.slice(offset, offset + 65536).arrayBuffer());
        offset += bytes.length;
        controller.enqueue(bytes);
      }
    });
  }
  async function readFactorySlices(file, ranges, { onProgress } = {}) {
    if (!Array.isArray(ranges) || ranges.length < 1 || ranges.length > 128) throw new Error("Invalid screen package ranges.");
    let allocation = 0;
    for (const { offset, size } of ranges) {
      if (!Number.isSafeInteger(offset) || !Number.isSafeInteger(size) || offset < 0 || size < 1 || offset + size > SCREEN_PACKAGE_SIZE) throw new Error("A requested resource lies outside the screen package.");
      allocation += size;
    }
    if (allocation > SCREEN_PACKAGE_SIZE) throw new Error("The selected resource ranges exceed the package size.");
    const { payload, method } = await screenMember(file);
    const outputs = ranges.map((r) => new Uint8Array(r.size));
    let stream = limitedStream(payload);
    if (method === 8) {
      let inflate;
      try {
        inflate = new DecompressionStream("deflate-raw");
      } catch {
        throw new Error("This browser cannot expand the factory ZIP. Use a current browser or choose the original factory BIN.");
      }
      stream = stream.pipeThrough(inflate);
    }
    const reader = stream.getReader();
    let produced = 0, lastPercent = -1;
    try {
      for (; ; ) {
        const { done, value } = await reader.read();
        if (done) break;
        const end = produced + value.length;
        if (end > SCREEN_PACKAGE_SIZE) throw new Error("The decompressed screen package exceeds its expected size.");
        for (let i = 0; i < ranges.length; i++) {
          const { offset, size } = ranges[i];
          const first = Math.max(produced, offset);
          const last = Math.min(end, offset + size);
          if (first < last) outputs[i].set(value.subarray(first - produced, last - produced), first - offset);
        }
        produced = end;
        const percent = Math.floor(produced * 100 / SCREEN_PACKAGE_SIZE);
        if (percent !== lastPercent) {
          lastPercent = percent;
          onProgress?.(percent, "Reading the factory ZIP");
        }
      }
    } catch (error) {
      await reader.cancel().catch(() => {
      });
      throw error;
    } finally {
      reader.releaseLock();
    }
    if (produced !== SCREEN_PACKAGE_SIZE) throw new Error("The factory screen package is incomplete.");
    return outputs;
  }
  async function readFactoryImage(file, { onProgress } = {}) {
    if (!file || !Number.isSafeInteger(file.size) || typeof file.slice !== "function") {
      throw new Error("Choose the factory resource BIN or the AULA May 2026 reset ZIP.");
    }
    onProgress?.(0, "Reading the factory resources");
    const data = file.size === STOCK_SIZE ? new Uint8Array(await file.arrayBuffer()) : (await readFactorySlices(
      file,
      [{ offset: RESOURCE_OFFSET, size: STOCK_SIZE }],
      { onProgress: (p, label) => onProgress?.(Math.floor(p * 0.9), label) }
    ))[0];
    onProgress?.(92, "Verifying the factory fingerprint");
    if (await sha256(data) !== STOCK_HASH) throw new Error("The resource fingerprint does not match the supported AULA factory image.");
    onProgress?.(100, "Factory resources verified");
    return data;
  }
  var STOCK_SIZE, STOCK_HASH, SCREEN_PACKAGE_SIZE, RESOURCE_OFFSET, MIB;
  var init_factory = __esm({
    "web_studio/compiler/factory.js"() {
      STOCK_SIZE = 127599044;
      STOCK_HASH = "4cb3fa5c77eea973a2b62ca61873f071692694f4c9a1832507fe2c8c9ba582b4";
      SCREEN_PACKAGE_SIZE = 194946048;
      RESOURCE_OFFSET = 66965940;
      MIB = 1024 * 1024;
    }
  });

  // web_studio/compiler/background.js
  function colors565(pixels, reduced = false) {
    const colors = new Uint16Array(pixels.length / 2);
    for (let i = 0; i < colors.length; i++) {
      const r = pixels[2 * i + 1] & 15;
      const g = pixels[2 * i] >>> 4;
      const b = pixels[2 * i] & 15;
      if (reduced) {
        const r3 = r >>> 1, g3 = g >>> 1, b2 = b >>> 2;
        const red = r3 << 2 | r3 >>> 1;
        const green = g3 << 3 | g3;
        const blue = b2 << 3 | b2 << 1 | b2 >>> 1;
        colors[i] = red << 11 | green << 5 | blue;
      } else {
        const red = r << 1 | r >>> 3;
        const green = g << 2 | g >>> 2;
        const blue = b << 1 | b >>> 3;
        colors[i] = red << 11 | green << 5 | blue;
      }
    }
    return colors;
  }
  function encodeIndices(raw) {
    const packed = new Uint8Array(raw.length);
    let length = 0;
    for (let at = 0; at < raw.length; ) {
      if (length + 2 > raw.length) return { data: raw, mode: 0 };
      const color2 = raw[at];
      const limit = Math.min(at + 256, raw.length);
      let end = at + 1;
      while (end < limit && raw[end] === color2) end++;
      packed[length++] = end - at - 1;
      packed[length++] = color2;
      at = end;
    }
    return { data: packed.subarray(0, length), mode: 1 };
  }
  function splitColors(colors) {
    const chunks = [];
    const indices = new Uint8Array(colors.length);
    for (let start = 0; start < colors.length; ) {
      if (chunks.length === 255) return null;
      const palette = /* @__PURE__ */ new Map();
      let end = start;
      for (; end < colors.length; end++) {
        const color2 = colors[end];
        let index = palette.get(color2);
        if (index === void 0) {
          if (palette.size === 256) break;
          index = palette.size;
          palette.set(color2, index);
        }
        indices[end] = index;
      }
      chunks.push({ palette, ...encodeIndices(indices.subarray(start, end)) });
      start = end;
    }
    return chunks;
  }
  function encodePageBackground(pixels, width, height) {
    let chunks = splitColors(colors565(pixels));
    if (!chunks) chunks = splitColors(colors565(pixels, true));
    const tablesEnd = 12 + chunks.length * CHUNK_HEADER;
    const size = chunks.reduce((n, chunk) => n + chunk.data.length, tablesEnd);
    const bytes = new Uint8Array(size);
    const view = new DataView(bytes.buffer);
    bytes.set([76, 84]);
    view.setUint16(2, width, true);
    view.setUint16(4, height, true);
    bytes[6] = chunks.length;
    bytes[7] = 3;
    view.setUint32(8, size, true);
    let header = 12, payload = tablesEnd;
    for (const chunk of chunks) {
      view.setUint32(header, chunk.data.length | chunk.mode << 24, true);
      for (const [color2, index] of chunk.palette) view.setUint16(header + 4 + index * 2, color2, true);
      bytes.set(chunk.data, payload);
      payload += chunk.data.length;
      header += CHUNK_HEADER;
    }
    return bytes;
  }
  function writeHomeWallpaper(image, pixels, width, height) {
    const size = width * height * 2;
    const slot = image.subarray(HOME_WALLPAPER, HOME_WALLPAPER + WALLPAPER_HEADER + size);
    if (slot.length !== WALLPAPER_HEADER + size || slot.some(Boolean))
      throw new Error("The expected empty Home wallpaper slot is unavailable.");
    const view = new DataView(slot.buffer, slot.byteOffset, slot.byteLength);
    view.setUint32(0, size, true);
    view.setUint16(4, width, true);
    view.setUint16(6, height, true);
    colors565(pixels).forEach((word2, i) => view.setUint16(WALLPAPER_HEADER + 2 * i, word2, true));
    view.setUint16(9, crc16(slot.subarray(WALLPAPER_HEADER)), true);
  }
  var PALETTE_BYTES, CHUNK_HEADER, HOME_WALLPAPER, WALLPAPER_HEADER;
  var init_background = __esm({
    "web_studio/compiler/background.js"() {
      init_protocol();
      PALETTE_BYTES = 256 * 2;
      CHUNK_HEADER = 4 + PALETTE_BYTES;
      HOME_WALLPAPER = 68681728;
      WALLPAPER_HEADER = 11;
    }
  });

  // web_studio/compiler/factory-menu.js
  function factoryMenuSources(pages) {
    const sources = [];
    for (let i = 0; i < pages.length; i++) {
      if (pages[i].widgets.some((w) => w.type === "button" && w.action.type === "native" && w.action.target === "factory-menu")) sources.push(i);
    }
    return sources;
  }
  function factoryReturns(sources) {
    const { x, y, width, height } = RETURN_STRIP;
    const two = sources.length === 2;
    return sources.map((index, order) => {
      const left = x + order * 140;
      return {
        index,
        label: two ? index === 0 ? "HOME" : "PAGE 2" : "BACK",
        rect: [left, y, left + (two ? 132 : width) - 1, y + height - 1]
      };
    });
  }
  function returnStripPixels(buttons) {
    const { x, width, height } = RETURN_STRIP;
    const pixels = new Uint8Array(width * height * 2);
    const view = new DataView(pixels.buffer);
    const put = (col, row, color2) => view.setUint16((row * width + col) * 2, color2, true);
    for (const { rect, label } of buttons) {
      const left = rect[0] - x, right = rect[2] - x;
      for (let row = 0; row < height; row++) {
        for (let col = left; col <= right; col++) {
          const edge = row === 0 || row === height - 1 || col === left || col === right;
          put(col, row, edge ? 62841 : 62004);
        }
      }
      const textWidth = (label.length * 6 - 1) * 3;
      const start = left + Math.floor((right - left + 1 - textWidth) / 2);
      for (let i = 0; i < label.length; i++) {
        const glyph = letters[label[i]];
        for (let row = 0; row < glyph.length; row++) {
          for (let col = 0; col < 5; col++) {
            if (!(glyph[row] & 16 >>> col)) continue;
            const px = start + i * 18 + col * 3, py = 3 + row * 3;
            for (let dy = 0; dy < 3; dy++)
              for (let dx = 0; dx < 3; dx++) put(px + dx, py + dy, 65535);
          }
        }
      }
    }
    return pixels;
  }
  var RETURN_STRIP, letters;
  var init_factory_menu = __esm({
    "web_studio/compiler/factory-menu.js"() {
      RETURN_STRIP = { x: 24, y: 354, width: 272, height: 28 };
      letters = {
        A: [14, 17, 17, 31, 17, 17, 17],
        B: [30, 17, 17, 30, 17, 17, 30],
        C: [14, 17, 16, 16, 16, 17, 14],
        E: [31, 16, 16, 30, 16, 16, 31],
        G: [14, 17, 16, 23, 17, 17, 14],
        H: [17, 17, 17, 31, 17, 17, 17],
        K: [17, 18, 20, 24, 20, 18, 17],
        M: [17, 27, 21, 21, 17, 17, 17],
        O: [14, 17, 17, 17, 17, 17, 14],
        P: [30, 17, 17, 30, 16, 16, 16],
        "2": [14, 17, 1, 2, 4, 8, 31],
        " ": [0, 0, 0, 0, 0, 0, 0]
      };
    }
  });

  // web_studio/compiler/records.js
  function leWords(words) {
    return words.flatMap((n) => [n & 255, n >>> 8]);
  }
  function displayRecord(kind, bytes) {
    return [...leWords([kind, NONE]), bytes.length, ...bytes];
  }
  function touchRecord(kind, words) {
    return [...leWords([kind]), words.length * 2, ...leWords(words)];
  }
  function boundaries(numbers) {
    return [...new Set(numbers)].sort((a, b) => a - b);
  }
  function touchRegions(widgets) {
    const active = widgets.map((w, i) => ({ ...w, index: i })).filter((w) => w.action && w.action.type !== "none");
    const ys = boundaries([0, HEIGHT, ...active.flatMap((w) => [w.y, w.y + w.h])]);
    const regions = [];
    let previous = /* @__PURE__ */ new Map();
    for (let row = 0; row < ys.length - 1; row++) {
      const y = ys[row], bottom = ys[row + 1];
      const band = active.filter((w) => w.y <= y && y < w.y + w.h);
      const xs = boundaries([0, WIDTH, ...band.flatMap((w) => [w.x, w.x + w.w])]);
      const runs = [];
      for (let col = 0; col < xs.length - 1; col++) {
        const x = xs[col], right = xs[col + 1];
        const index = band.findLast((w) => w.x <= x && x < w.x + w.w)?.index ?? null;
        const last = runs.at(-1);
        if (last && last.index === index) last.right = right;
        else runs.push({ index, x, right });
      }
      const current = /* @__PURE__ */ new Map();
      for (const run of runs) {
        const key = [run.index, run.x, run.right].join(",");
        const region = previous.get(key) || { ...run, y, bottom };
        if (!previous.has(key)) regions.push(region);
        region.bottom = bottom;
        current.set(key, region);
      }
      previous = current;
    }
    return regions;
  }
  function valueBox({ x, y, w, h, textAlign, label }) {
    const inset = Math.min(8, Math.floor((w - 1) / 2));
    const bottom = textAlign === "center" && !label.trim() ? y + Math.floor((h - 22) / 2) + 21 : y + h - 1 - Math.min(6, Math.max(0, h - 22));
    return [x + inset, Math.max(y, bottom - 21), x + w - 1 - inset, bottom];
  }
  function signedTap(rect, destination, command, signature) {
    const words = [
      ...rect,
      NONE,
      NONE,
      destination,
      COMMAND2,
      command,
      COMMAND2 + 1,
      command ? COOKIE2 : 0,
      COMMAND2 + 2,
      signature[0],
      COMMAND2 + 3,
      signature[1]
    ];
    while (words.length < 23) words.push(NONE);
    return touchRecord(32779, words);
  }
  function pageRecords(pageIndex, page, pageNumbers, signature) {
    const display = pageIndex === 0 ? displayRecord(3, leWords([7, 0, 0, 450, NONE, 0, 0])) : [];
    page.widgets.forEach((widget2, i) => {
      if (widget2.type !== "value") return;
      const address = 2048 + (pageIndex * 32 + i) * 20;
      const alignment = widget2.textAlign === "center" ? 1 : 0;
      display.push(...displayRecord(1, [
        ...leWords([address, 20, ...valueBox(widget2)]),
        20,
        20,
        3,
        0,
        alignment,
        0,
        0,
        0,
        255,
        255,
        0,
        1
      ]));
    });
    const touches = [];
    const localOnly = localPage(page);
    const regions = touchRegions(page.widgets).sort((a, b) => Number(a.index === null) - Number(b.index === null));
    const active = regions.some((region) => region.index !== null);
    for (const { index, x, y, right, bottom } of regions) {
      if (index === null && (localOnly || pageIndex && active)) continue;
      const rect = [x, y, right - 1, bottom - 1];
      const action2 = index === null ? { type: "none" } : page.widgets[index].action;
      if (action2.type === "native" && action2.target === "factory-menu") {
        touches.push(...signedTap(rect, 29, 0, signature));
      } else if (action2.type === "native") {
        const gif = action2.target === "gif";
        touches.push(...touchRecord(
          gif ? 49153 : 32769,
          [...rect, gif ? 96 : 32, NONE, NONE, gif ? NONE : NATIVE[action2.target]]
        ));
      } else if (action2.type === "page") {
        const target = pageNumbers.get(action2.target);
        touches.push(...pageIndex && target === PAGE_NUMBERS[0] ? touchRecord(32769, [...rect, 32, NONE, NONE, target]) : signedTap(rect, target, 0, signature));
      } else {
        const command = index === null ? 0 : 20736 + pageIndex * 32 + index;
        touches.push(...signedTap(rect, NONE, command, signature));
      }
    }
    if (touches.length > 65535) throw new Error("Too many overlapping touch areas on “" + page.name + "”.");
    return {
      display: Uint8Array.from(display),
      touches: Uint8Array.from(touches),
      hasValues: page.widgets.some((widget2) => widget2.type === "value"),
      liveBoxes: page.widgets.filter((w) => w.type === "value").map(valueBox)
    };
  }
  function resourceWriter(image, factorySources = []) {
    const view = new DataView(image.buffer, image.byteOffset, image.byteLength);
    let stockDisplay, stockTouches;
    if (factorySources.length) {
      const home = PAGE_TABLE + 12;
      const display = view.getUint32(home, true), touches = view.getUint32(home + 6, true);
      const dlen = view.getUint16(home + 4, true), tlen = view.getUint16(home + 10, true);
      if (dlen !== 204 || tlen !== 266) throw new Error("The verified factory Home menu is unavailable.");
      stockDisplay = image.slice(display, display + dlen);
      stockTouches = image.slice(touches, touches + tlen);
    }
    let cursor = view.getUint32(372, true);
    let hasSecondaryPage = false;
    let nextPressPair = 0;
    if (cursor !== ART_OFFSET) throw new Error("Unexpected factory artwork boundary.");
    function append(data, reserved = data.length) {
      const start = Math.ceil(cursor / 4) * 4;
      const end = start + reserved;
      if (data.length > reserved || end > 67108864 || image.subarray(start, end).some(Boolean)) {
        throw new Error("The new data exceeds the available factory allocation.");
      }
      image.set(data, start);
      cursor = end;
      return start;
    }
    function checkPage(number) {
      const page = PAGE_TABLE + 12 * number;
      if (number !== 1 && (view.getUint16(page + 4, true) || view.getUint16(page + 10, true)))
        throw new Error("The selected screen page slot is already in use.");
    }
    function writeRecords(number, display, touches) {
      const page = PAGE_TABLE + 12 * number;
      view.setUint32(page, append(display), true);
      view.setUint16(page + 4, display.length, true);
      view.setUint32(page + 6, append(touches), true);
      view.setUint16(page + 10, touches.length, true);
    }
    function writeIcon(index, pixels, width, height) {
      const art = append(pixels);
      for (let bank = 0; bank < 2; bank++) {
        const descriptor = ICON_TABLE + 12 * (569 * bank + index);
        if (view.getUint32(descriptor + 4, true) !== 0 || view.getUint32(descriptor + 8, true) !== 4278190080)
          throw new Error("The selected screen artwork slot is already in use.");
        view.setUint32(descriptor, art, true);
        view.setUint16(descriptor + 4, width, true);
        view.setUint16(descriptor + 6, height, true);
        view.setUint32(descriptor + 8, 33554432 | pixels.length, true);
      }
    }
    function writeBackground(number, pixels) {
      const descriptor = BACKGROUND_TABLE + 12 * number;
      if (view.getUint32(32, true) !== BACKGROUND_TABLE || view.getUint32(36, true) !== 30 || view.getUint16(descriptor + 4, true) !== WIDTH || view.getUint16(descriptor + 6, true) !== HEIGHT || view.getUint32(descriptor + 8, true) !== 268435456)
        throw new Error("The selected native page background slot is unavailable.");
      const background = encodePageBackground(pixels, WIDTH, HEIGHT);
      view.setUint32(descriptor, append(background, pixels.length), true);
      view.setUint32(descriptor + 8, 50331648 | background.length, true);
    }
    function buttonFeedback(touches, pixels, liveBoxes) {
      const rows2 = [];
      for (let at = 0; at < touches.length; at += 3 + touches[at + 2]) {
        const original = touches.slice(at, at + 3 + touches[at + 2]);
        const bytes = new DataView(original.buffer, original.byteOffset, original.byteLength);
        const word2 = (n) => bytes.getUint16(3 + 2 * n, true);
        const assignment = bytes.getUint16(0, true) === 32779;
        const [left, top, right, bottom] = [word2(0), word2(1), word2(2), word2(3)];
        let textY = bottom + 1;
        for (const [x, y, r, b] of liveBoxes)
          if (x <= right && left <= r && y <= bottom && top <= b) textY = Math.min(textY, Math.max(top, y));
        if (assignment && word2(6) === NONE && word2(8) === 0 || textY === top || nextPressPair === PRESS_PAIRS.length) {
          rows2.push(...original);
          continue;
        }
        const w = right - left + 1, h = textY - top, slot = PRESS_PAIRS[nextPressPair++];
        const face = new Uint8Array(w * h * 2);
        for (let y = 0; y < h; y++) {
          const start = ((top + y) * WIDTH + left) * 2;
          face.set(pixels.subarray(start, start + w * 2), y * w * 2);
        }
        writeIcon(slot, face, w, h);
        const data = new DataView(face.buffer), thickness = Math.min(3, Math.ceil(Math.min(w, h) / 2));
        for (let y = 0; y < h; y++) for (let x = 0; x < w; x++)
          if (Math.min(x, y, w - 1 - x, h - 1 - y) < thickness) data.setUint16((y * w + x) * 2, 65513, true);
        writeIcon(slot + 1, face, w, h);
        const pressed = original.slice(), config = new DataView(pressed.buffer);
        config.setUint16(9, textY - 1, true);
        const offset = assignment ? 11 : 13;
        config.setUint16(offset, slot, true);
        config.setUint16(offset + 2, slot + 1, true);
        rows2.push(...pressed);
        if (textY <= bottom) {
          bytes.setUint16(5, textY, true);
          rows2.push(...original);
        }
      }
      return rows2.length <= 65535 ? Uint8Array.from(rows2) : touches;
    }
    return {
      writePage(index, pixels, { display, touches, hasValues, liveBoxes = [] }) {
        const number = PAGE_NUMBERS[index];
        checkPage(number);
        if (pixels.length !== WIDTH * HEIGHT * 2) throw new Error("Unexpected screen artwork dimensions.");
        if (index === 0) {
          writeIcon(450, pixels, WIDTH, HEIGHT);
          if (hasValues) writeHomeWallpaper(image, pixels, WIDTH, HEIGHT);
        } else {
          writeBackground(number, pixels);
          hasSecondaryPage = true;
        }
        const controls = buttonFeedback(touches, pixels, liveBoxes);
        writeRecords(number, display, controls);
      },
      writeFactoryMenu(signature) {
        if (!stockDisplay || !stockTouches) throw new Error("Choose a Factory menu button first.");
        checkPage(29);
        const buttons = factoryReturns(factorySources);
        writeBackground(29, new Uint8Array(WIDTH * HEIGHT * 2));
        writeIcon(453, returnStripPixels(buttons), RETURN_STRIP.width, RETURN_STRIP.height);
        const overlay = displayRecord(3, leWords([7, RETURN_STRIP.x, RETURN_STRIP.y, 453, NONE, 0, 0]));
        const back = buttons.flatMap(({ index, rect }) => signedTap(rect, PAGE_NUMBERS[index], 0, signature));
        writeRecords(29, Uint8Array.of(...stockDisplay, ...overlay), Uint8Array.of(...stockTouches, ...back));
      },
      finish() {
        if (hasSecondaryPage || factorySources.length) {
          const blank = append(new Uint8Array(2));
          for (const bank of [0, 1]) {
            const first = ICON_TABLE + 12 * 569 * bank, grid = first + 12 * FACTORY_GRID_ICON;
            if (view.getUint32(grid + 4, true) || view.getUint32(grid + 8, true) !== 4278190080)
              throw new Error("The reserved factory grid icon is occupied.");
            image.copyWithin(grid, first, first + 12);
            view.setUint32(first, blank, true);
            view.setUint16(first + 4, 1, true);
            view.setUint16(first + 6, 1, true);
            view.setUint32(first + 8, 33554434, true);
          }
          const gridRecord = displayRecord(3, leWords([7, 19, 80, 0, NONE, 0, 0]));
          const references = [[2, 19], [3, 19]];
          if (factorySources.length) references.push([29, 14]);
          for (const [page, offset] of references) {
            const entry = PAGE_TABLE + 12 * page, start = view.getUint32(entry, true) + offset;
            if (offset + gridRecord.length > view.getUint16(entry + 4, true) || !gridRecord.every((byte, i) => image[start + i] === byte))
              throw new Error("Unexpected factory grid display record.");
            view.setUint16(start + 11, FACTORY_GRID_ICON, true);
          }
        }
        view.setUint32(372, cursor, true);
      }
    };
  }
  var WIDTH, HEIGHT, PAGE_NUMBERS, PAGE_TABLE, BACKGROUND_TABLE, ICON_TABLE, FACTORY_GRID_ICON, PRESS_PAIRS, ART_OFFSET, COMMAND2, COOKIE2, NONE, NATIVE;
  var init_records = __esm({
    "web_studio/compiler/records.js"() {
      init_background();
      init_model();
      init_factory_menu();
      WIDTH = 320;
      HEIGHT = 480;
      PAGE_NUMBERS = [1, 24, 29];
      PAGE_TABLE = 138704;
      BACKGROUND_TABLE = 6029454;
      ICON_TABLE = 6433412;
      FACTORY_GRID_ICON = 454;
      PRESS_PAIRS = [
        [365, 17],
        [436, 7],
        [456, 22],
        [22, 4],
        [44, 3],
        [255, 2],
        [270, 5],
        [290, 5],
        [514, 3],
        [541, 4],
        [555, 2]
      ].flatMap(([start, count]) => Array.from({ length: count }, (_, i) => start + 2 * i));
      ART_OFFSET = 10704364;
      COMMAND2 = 1536;
      COOKIE2 = 21332;
      NONE = 65535;
      NATIVE = {
        settings: 4,
        display: 16,
        lighting: 17,
        music: 18,
        stats: 19,
        memo: 20,
        keypad: 21,
        calculator: 22,
        touchpad: 23
      };
    }
  });

  // web_studio/compiler/artwork.js
  function icon(ctx, lines, x, y, side) {
    if (!lines) throw new Error("Unknown widget icon.");
    ctx.save();
    ctx.translate(x, y);
    ctx.scale(side / 24, side / 24);
    ctx.lineWidth = 1.8;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.beginPath();
    for (const points of lines) {
      ctx.moveTo(...points[0]);
      for (const point of points.slice(1)) ctx.lineTo(...point);
    }
    ctx.stroke();
    ctx.restore();
  }
  function button(ctx, w, icons2) {
    let x = w.w / 2, y = w.h / 2;
    if (w.icon && w.textAlign === "center") {
      const side = Math.min(24, w.w - 4, w.h - 4);
      const textLeft = (w.w - ctx.measureText(w.label).width) / 2;
      if (side > 0 && (!w.label || 4 + side + 4 <= textLeft)) {
        icon(ctx, icons2[w.icon], w.label ? 4 : x - side / 2, y - side / 2, side);
      }
    } else if (w.icon) {
      const side = Math.min(24, Math.max(1, Math.min(w.w, w.h) - 4));
      if (w.h >= 70) {
        const top = (w.h - side - w.size - 8) / 2;
        icon(ctx, icons2[w.icon], (w.w - side) / 2, top, side);
        y = top + side + 8 + w.size / 2;
      } else {
        const width = ctx.measureText(w.label).width;
        const left = (w.w - side - 8 - width) / 2;
        icon(ctx, icons2[w.icon], left, (w.h - side) / 2, side);
        x = left + side + 8 + width / 2;
      }
    }
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(w.label, x, y);
  }
  function wrappedLabel(ctx, w) {
    const maxWidth = Math.max(1, w.w - 16);
    const lines = [];
    for (const paragraph of w.label.split("\n")) {
      let line = "";
      for (const word2 of paragraph.trim().split(/\s+/)) {
        const next = line ? line + " " + word2 : word2;
        if (line && ctx.measureText(next).width > maxWidth) {
          lines.push(line);
          line = word2;
        } else line = next;
      }
      lines.push(line);
    }
    const spacing = w.size + 2;
    const firstCenter = w.h / 2 - (lines.length - 1) * spacing / 2;
    ctx.textBaseline = "middle";
    lines.forEach((text2, i) => ctx.fillText(text2, 8, firstCenter + i * spacing));
  }
  async function drawImage(ctx, widget2) {
    const data = atob(widget2.image.slice("data:image/png;base64,".length));
    const png2 = new Blob([Uint8Array.from(data, (c) => c.charCodeAt(0))], { type: "image/png" });
    let bitmap;
    try {
      bitmap = await createImageBitmap(png2);
      const scale = Math.min(widget2.w / bitmap.width, widget2.h / bitmap.height);
      const width = Math.max(1, Math.round(bitmap.width * scale));
      const height = Math.max(1, Math.round(bitmap.height * scale));
      ctx.imageSmoothingQuality = "high";
      ctx.drawImage(bitmap, Math.floor((widget2.w - width) / 2), Math.floor((widget2.h - height) / 2), width, height);
    } catch {
      throw new Error("The PNG for “" + widget2.label + "” could not be decoded.");
    } finally {
      bitmap?.close();
    }
  }
  async function renderPage(page) {
    const canvas = typeof OffscreenCanvas !== "undefined" ? new OffscreenCanvas(WIDTH, HEIGHT) : document.createElement("canvas");
    canvas.width = WIDTH;
    canvas.height = HEIGHT;
    const ctx = canvas.getContext("2d", { alpha: false, willReadFrequently: true });
    if (!ctx) throw new Error("Studio needs a browser with 2D canvas support to draw the screen.");
    ctx.fillStyle = page.background;
    ctx.fillRect(0, 0, WIDTH, HEIGHT);
    const icons2 = page.widgets.some((w) => w.icon) ? await loadAsset("icons") : {};
    for (const widget2 of page.widgets) {
      const { x, y, w, h, type, size, textColor, color: color2, label } = widget2;
      ctx.save();
      ctx.translate(x, y);
      ctx.beginPath();
      ctx.rect(0, 0, w, h);
      ctx.clip();
      ctx.fillStyle = color2;
      ctx.beginPath();
      ctx.roundRect(0, 0, w, h, Math.min(12, Math.floor(w / 2), Math.floor(h / 2)));
      ctx.fill();
      ctx.fillStyle = textColor;
      ctx.strokeStyle = textColor;
      ctx.font = (type === "button" ? "bold " : "") + size + 'px "Segoe UI", Arial, sans-serif';
      switch (type) {
        case "button":
          button(ctx, widget2, icons2);
          break;
        case "label":
          wrappedLabel(ctx, widget2);
          break;
        case "image":
          await drawImage(ctx, widget2);
          break;
        case "value":
          ctx.textBaseline = "top";
          ctx.textAlign = widget2.textAlign === "center" ? "center" : "left";
          ctx.fillText(label, widget2.textAlign === "center" ? w / 2 : 8, 5);
          break;
      }
      ctx.restore();
    }
    const rgba = ctx.getImageData(0, 0, WIDTH, HEIGHT).data;
    const pixels = new Uint8Array(WIDTH * HEIGHT * 2);
    for (let src = 0, out = 0; src < rgba.length; src += 4, out += 2) {
      pixels[out] = rgba[src + 1] & 240 | rgba[src + 2] >> 4;
      pixels[out + 1] = 240 | rgba[src] >> 4;
    }
    return pixels;
  }
  var init_artwork = __esm({
    "web_studio/compiler/artwork.js"() {
      init_records();
      init_assets();
    }
  });

  // web_studio/compiler/index.js
  var compiler_exports = {};
  __export(compiler_exports, {
    STOCK_HASH: () => STOCK_HASH,
    STOCK_SIZE: () => STOCK_SIZE,
    buildResources: () => buildResources,
    readFactoryImage: () => readFactoryImage,
    readFactorySlices: () => readFactorySlices,
    restoreResources: () => restoreResources
  });
  function result(image, sha2562, pages) {
    return {
      blob: new Blob([image], { type: "application/octet-stream" }),
      filename: RESOURCE_NAME,
      sha256: sha2562,
      pages,
      size: image.length
    };
  }
  async function buildResources(project, file, { onProgress } = {}) {
    const normal = validateProject(project);
    const signature = await projectSignature(normal);
    const image = await readFactoryImage(file, {
      onProgress: (percent, label) => onProgress?.(Math.floor(percent * 0.55), label)
    });
    const factorySources = factoryMenuSources(normal.pages);
    const writer = resourceWriter(image, factorySources);
    const numbers = new Map(normal.pages.map((p, i) => [p.id, PAGE_NUMBERS[i]]));
    for (let i = 0; i < normal.pages.length; i++) {
      const page = normal.pages[i];
      onProgress?.(55 + Math.floor(i * 36 / normal.pages.length), "Drawing " + page.name);
      const records = pageRecords(i, page, numbers, signature);
      writer.writePage(i, await renderPage(page), records);
    }
    if (factorySources.length) writer.writeFactoryMenu(signature);
    writer.finish();
    onProgress?.(92, "Verifying the compiled screen file");
    const compiled = result(image, await sha256(image), normal.pages.length);
    onProgress?.(100, "Screen file ready");
    return compiled;
  }
  async function restoreResources(file, { onProgress } = {}) {
    const image = await readFactoryImage(file, { onProgress });
    return result(image, STOCK_HASH, 0);
  }
  var RESOURCE_NAME;
  var init_compiler = __esm({
    "web_studio/compiler/index.js"() {
      init_model();
      init_factory();
      init_records();
      init_artwork();
      init_factory_menu();
      init_factory();
      RESOURCE_NAME = "UartTFT-II_Flash.bin";
    }
  });

  // web_studio/kit.js
  var kit_exports = {};
  __export(kit_exports, {
    buildInstallKit: () => buildInstallKit
  });
  async function zipEntry(file) {
    let crc = 0;
    let compressor;
    try {
      compressor = new CompressionStream("deflate-raw");
    } catch {
    }
    const checked = file.stream().pipeThrough(new TransformStream({
      transform(chunk, controller) {
        crc = crc32(chunk, crc);
        controller.enqueue(chunk);
      }
    }));
    if (compressor) {
      const body = await new Response(checked.pipeThrough(compressor)).blob();
      return { method: 8, crc, body };
    }
    await checked.pipeTo(new WritableStream({ write() {
    } }));
    return { method: 0, crc, body: file };
  }
  async function pack(files2, onProgress) {
    const records = [], directory = [];
    let offset = 0, centralSize = 0;
    for (const [index, [path, file]] of files2.entries()) {
      onProgress(72 + Math.floor(27 * index / files2.length), "Packaging " + path);
      const { method, crc, body } = await zipEntry(file);
      const name = new TextEncoder().encode(path);
      const local = new Uint8Array(30 + name.length);
      const header = new DataView(local.buffer);
      header.setUint32(0, 67324752, true);
      header.setUint16(4, 20, true);
      header.setUint16(8, method, true);
      header.setUint16(12, 33, true);
      header.setUint32(14, crc, true);
      header.setUint32(18, body.size, true);
      header.setUint32(22, file.size, true);
      header.setUint16(26, name.length, true);
      local.set(name, 30);
      const central = new Uint8Array(46 + name.length);
      const info = new DataView(central.buffer);
      info.setUint32(0, 33639248, true);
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
    tail.setUint32(0, 101010256, true);
    tail.setUint16(8, files2.length, true);
    tail.setUint16(10, files2.length, true);
    tail.setUint32(12, centralSize, true);
    tail.setUint32(16, offset, true);
    return new Blob([...records, ...directory, end], { type: "application/zip" });
  }
  async function buildInstallKit(project, file, { onProgress = () => {
  }, stock = false } = {}) {
    if (!file || !/\.zip$/i.test(file.name)) throw new Error("Choose the original AULA May 2026 ZIP to prepare an install kit.");
    const progress = (percent, message2) => onProgress(Math.round(percent * 0.55), message2);
    const image = stock ? await restoreResources(file, { onProgress: progress }) : await buildResources(project, file, { onProgress: progress });
    onProgress(56, "Reading AULA’s resource editor from your archive");
    const entries = Object.entries(await loadAsset("vendorFiles"));
    const slices = await readFactorySlices(file, entries.map(([, row]) => row));
    const files2 = [];
    for (const [i, [name, row]] of entries.entries()) {
      const bytes = slices[i];
      const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
      const hex = Array.from(digest, (x) => x.toString(16).padStart(2, "0")).join("");
      if (hex !== row.sha256 || bytes.length !== row.size) throw new Error("AULA file failed verification: " + name);
      files2.push([name, new Blob([bytes])]);
    }
    files2.push(["UartTFT-II_Flash.bin", image.blob]);
    const archive = await pack(files2, onProgress);
    onProgress(100, "Install kit ready");
    return archive;
  }
  var init_kit = __esm({
    "web_studio/kit.js"() {
      init_compiler();
      init_model();
      init_assets();
    }
  });

  // web_studio/app.js
  init_model();

  // web_studio/storage.js
  init_model();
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
        const result2 = operation(transaction.objectStore("projects"));
        transaction.oncomplete = () => resolve(result2.result);
        transaction.onabort = transaction.onerror = () => reject(transaction.error || result2.error);
      });
    } finally {
      database.close();
    }
  }
  async function loadProject() {
    const value = await access("readonly", (store) => store.get("current"));
    return value === void 0 ? null : validateProject(value);
  }
  async function saveProject(project) {
    const normalized = validateProject(project);
    await access("readwrite", (store) => store.put(normalized, "current"));
    return normalized;
  }

  // web_studio/device/index.js
  init_model();
  init_protocol();

  // web_studio/device/runtime.js
  init_protocol();

  // web_studio/device/font.js
  var rows = /* @__PURE__ */ new Map([
    [162, [[177, 226], [229, 238], [241, 252]]],
    [164, [[161, 243]]],
    [165, [[161, 246]]],
    [166, [[161, 184], [193, 216]]],
    [167, [[161, 193], [209, 241]]],
    [168, [[161, 186], [197, 233]]],
    [169, [[164, 239]]],
    [215, [[161, 249]]]
  ]);
  var glyphs;
  function gb2312(char) {
    if (!glyphs) {
      const decoder = new TextDecoder("gbk");
      const table = /* @__PURE__ */ new Map();
      const bytes = new Uint8Array(2);
      for (let row = 161; row <= 247; row++) {
        if (row >= 170 && row < 176) continue;
        bytes[0] = row;
        for (const [first, last] of rows.get(row) || [[161, 254]]) {
          for (let col = first; col <= last; col++) {
            bytes[1] = col;
            const code = row << 8 | col;
            const glyph = code === 41380 ? "・" : code === 41386 ? "―" : decoder.decode(bytes);
            table.set(glyph, code);
          }
        }
      }
      table.set("·", 41380);
      glyphs = table;
    }
    return glyphs.get(char);
  }

  // web_studio/device/runtime.js
  init_model();
  var PAGES = [1, 24, 29];
  var COOKIE = 21332;
  var HOST_ACTIONS = /* @__PURE__ */ new Set(["counter", "event", "url", "steam", "discord", "app", "focus", "media"]);
  var WIDTHS = "0604060a09110d030505080a0506030809090a0a0b0a090a090903050a0a0a08120d0a0c0b09090c0b03090c090d0b0d0a0e0b0a0c0b0c110c0c0b050705090b050909090a09080b0904060a040f090a090a070908090b100a0b090502050a".match(/../g).map((n) => parseInt(n, 16));
  function word(bytes, offset = 0) {
    return bytes[offset] << 8 | bytes[offset + 1];
  }
  function same(a, b) {
    return a?.length === b.length && b.every((byte, i) => byte === a[i]);
  }
  function lcdText(value, availableWidth) {
    const bytes = new Uint8Array(TEXT_WORDS * 2);
    const printable = String(value).slice(0, 200).trim().replace(/\s+/gu, " ");
    let width = 0, index = 0;
    for (const char of printable) {
      const ascii = char.charCodeAt(0);
      if (ascii < 32 || ascii === 127) continue;
      const code = ascii < 127 ? ascii : gb2312(char) ?? 63;
      const wide = code > 255;
      width += wide ? 20 : WIDTHS[code - 32];
      if (index + (wide ? 2 : 1) > bytes.length - 2 || width > availableWidth) break;
      if (wide) bytes[index++] = code >>> 8;
      bytes[index++] = code & 255;
    }
    return bytes;
  }
  function clock(format, now) {
    const pad = (n) => String(n).padStart(2, "0");
    if (format === "date") return [now.getFullYear(), pad(now.getMonth() + 1), pad(now.getDate())].join("-");
    const parts = [now.getHours(), now.getMinutes()];
    if (format === "HH:mm:ss") parts.push(now.getSeconds());
    return parts.map(pad).join(":");
  }
  var Session = class {
    constructor(project, signature, readValue2) {
      this.project = project;
      this.signature = signature;
      this.readValue = readValue2;
      this.pendingFiles = /* @__PURE__ */ new Map();
      this.counters = /* @__PURE__ */ new Map();
      this.page = void 0;
      this.reset();
    }
    reset() {
      this.pendingTouch = void 0;
      this.ignoredTouch = void 0;
      this.sent = /* @__PURE__ */ new Map();
      this.unchecked = /* @__PURE__ */ new Set();
      this.cursor = 0;
      this.writesSinceCheck = 0;
    }
    async value(widget2, now, pollFiles) {
      const { type, target } = widget2.source;
      if (type === "clock") return clock(target, now);
      if (type === "counter") return String(this.counters.get(target) || 0);
      if (type !== "text" && type !== "json") return "Desktop only";
      if (!this.readValue) return "Choose file";
      if (!this.pendingFiles.has(widget2)) {
        const task = Promise.resolve().then(() => this.readValue(structuredClone(widget2), pollFiles)).then((v) => typeof v === "string" ? v : "Unavailable", () => "Unavailable").finally(() => this.pendingFiles.delete(widget2));
        this.pendingFiles.set(widget2, task);
      }
      return bounded(this.pendingFiles.get(widget2), 700, "File read timed out").catch(() => "Unavailable");
    }
    async values(screen, pageIndex, widgets) {
      const now = /* @__PURE__ */ new Date();
      const pollFiles = /* @__PURE__ */ new Map();
      const slots = widgets.map((widget2, index) => ({ widget: widget2, index })).filter((s) => s.widget.type === "value");
      if (!slots.length) return;
      const items = await Promise.all(slots.map(async ({ widget: widget2, index }) => [valueAddress(pageIndex, index), lcdText(await this.value(widget2, now, pollFiles), widget2.w - 16)]));
      const values = new Map(items);
      const ordered = items.slice(this.cursor).concat(items.slice(0, this.cursor));
      const changed = ordered.find(([addr, data]) => !same(this.sent.get(addr), data));
      const check = [...this.unchecked].find((addr) => same(this.sent.get(addr), values.get(addr)));
      if (check !== void 0 && (!changed || this.writesSinceCheck >= items.length)) {
        if (!same(await screen.read(check, TEXT_WORDS), values.get(check))) this.sent.delete(check);
        this.unchecked.delete(check);
        this.writesSinceCheck = 0;
      } else if (changed) {
        const [addr, data] = changed;
        await screen.setValue(addr, data);
        this.sent.set(addr, data);
        this.unchecked.add(addr);
        this.writesSinceCheck++;
        this.cursor = (items.indexOf(changed) + 1) % items.length;
      }
    }
    async poll(screen) {
      const page = word(await screen.read(PAGE, 1));
      const firstPoll = this.page === void 0;
      if (this.page !== page) {
        this.reset();
        this.page = page;
      }
      const pageIndex = PAGES.indexOf(page);
      const design = this.project.pages[pageIndex];
      if (!design) return { status: page === 26 ? "Connected · idle clock" : "Connected · built-in page" };
      if (localPage(design)) return { status: "Connected · " + design.name, pageId: design.id };
      const box = await screen.read(COMMAND, 4);
      if (word(box, 4) !== this.signature[0] || word(box, 6) !== this.signature[1]) {
        this.reset();
        return { status: "Waiting for the matching installed project. Tap a Studio button or the Home background." };
      }
      const command = word(box), cookie = word(box, 2);
      const widget2 = design.widgets[command - (20736 + pageIndex * 32)];
      const current = cookie === COOKIE && HOST_ACTIONS.has(widget2?.action?.type) ? widget2 : void 0;
      const cleared = command === 0 && cookie === 0;
      const confirmed = this.pendingTouch && this.pendingTouch !== current && (cleared || current);
      const ready2 = confirmed ? this.pendingTouch : void 0;
      const oldTouch = firstPoll || current !== void 0 && this.ignoredTouch === current;
      this.ignoredTouch = oldTouch ? current : void 0;
      this.pendingTouch = void 0;
      if (current) {
        await screen.clearTouch();
        if (!oldTouch) this.pendingTouch = current;
      } else if (!ready2 && cleared) {
        await this.values(screen, pageIndex, design.widgets);
      }
      return { status: "Connected · " + design.name, ready: ready2, pageId: design.id };
    }
    dispatch(widget2, page) {
      const { type, target } = widget2.action;
      const event = { type: "unsupported", page, widget: widget2.id, label: widget2.label, target };
      if (type === "counter") {
        const value = (this.counters.get(target) || 0) + 1;
        this.counters.set(target, value);
        return { ...event, type, value };
      }
      if (type === "event" && widget2.type === "button") {
        if (target === "codex.threads.next" || target === "codex.threads.previous") {
          this.cursor = 0;
          this.writesSinceCheck = 0;
        }
        return { ...event, type };
      }
      if (type === "url" || type === "discord" || type === "steam") {
        const url = type === "steam" ? "https://store.steampowered.com/app/" + target + "/" : target || "https://discord.com/channels/@me";
        return { ...event, type: "link", url };
      }
      return event;
    }
  };

  // web_studio/device/index.js
  var occupied = false;
  async function claimBrowser() {
    const locks = globalThis.navigator.locks;
    if (!locks) return () => {
    };
    let release;
    const hold = new Promise((resolve) => {
      release = resolve;
    });
    let granted, deny;
    const acquired = new Promise((resolve, reject) => {
      granted = resolve;
      deny = reject;
    });
    locks.request("l99-studio-display", { ifAvailable: true }, async (lock) => {
      if (!lock) {
        deny(new Error("Another Studio tab is using the keyboard. Disconnect it there first."));
        return;
      }
      granted();
      await hold;
    }).catch(deny);
    await acquired;
    return release;
  }
  async function connectDevice(raw, { onStatus, onEvent: onEvent2, readValue: readValue2 } = {}) {
    const serial = globalThis.navigator?.serial;
    if (!serial || !globalThis.isSecureContext) {
      throw new Error("Open Studio in desktop Chrome or Edge on HTTPS or localhost to connect over USB.");
    }
    if (occupied) throw new Error("Disconnect the current keyboard session first.");
    occupied = true;
    let port;
    let removeListeners;
    let release;
    function cleanup() {
      removeListeners?.();
      occupied = false;
      const pending = port && draining(port);
      if (pending && release) pending.then(release);
      else release?.();
    }
    try {
      let stop = function(reason) {
        if (signal.aborted) return;
        endedBy = reason;
        controller.abort(new Error(reason));
      };
      const project = validateProject(raw);
      port = await serial.requestPort({ filters: [USB_FILTER] });
      const info = port.getInfo();
      if (info.usbVendorId !== USB_FILTER.usbVendorId || info.usbProductId !== USB_FILTER.usbProductId) {
        throw new Error("Select the AULA L99 display in normal wired mode.");
      }
      release = await claimBrowser();
      const controller = new AbortController();
      const signal = controller.signal;
      let endedBy = "";
      const unplug = (event) => {
        if ((event.port || event.target) === port) stop("Keyboard disconnected.");
      };
      const leave = () => stop("Disconnected");
      serial.addEventListener("disconnect", unplug);
      globalThis.addEventListener?.("pagehide", leave);
      removeListeners = () => {
        serial.removeEventListener("disconnect", unplug);
        globalThis.removeEventListener?.("pagehide", leave);
      };
      const session2 = new Session(project, await projectSignature(project), readValue2);
      let status = "";
      let connected = true;
      const report = (value) => {
        if (status !== value) {
          status = value;
          onStatus?.(value);
        }
      };
      const poll = async () => {
        const { status: next, ready: ready2, pageId } = await withScreen(port, signal, (screen) => session2.poll(screen));
        signal.throwIfAborted();
        report(next);
        if (ready2) {
          const event = session2.dispatch(ready2, pageId);
          onEvent2?.(event);
        }
      };
      await poll();
      const closed = (async () => {
        try {
          while (!signal.aborted) {
            await delay(2e3, signal);
            await poll();
          }
        } catch (error) {
          if (!endedBy) endedBy = "Disconnected · " + describe(error);
        } finally {
          connected = false;
          cleanup();
          report(endedBy || "Disconnected");
        }
      })();
      return {
        get connected() {
          return connected;
        },
        get status() {
          return status;
        },
        closed,
        async disconnect() {
          stop("Disconnected");
          await closed;
        }
      };
    } catch (error) {
      cleanup();
      if (error?.name === "NotFoundError" && !port) throw new Error("No L99 display was selected.");
      if (error?.name === "SecurityError") throw new Error("USB access requires the Connect button in a secure browser tab.");
      if (port) throw new Error(describe(error), { cause: error });
      throw error;
    }
  }
  function describe(error) {
    if (["NetworkError", "InvalidStateError", "NotReadableError"].includes(error?.name)) {
      return "The browser could not use this port. Close the desktop companion or updater, then reconnect in normal wired mode.";
    }
    return error?.message || "Could not reach the L99 display.";
  }

  // studio_web/codex.js
  var codex_exports = {};
  __export(codex_exports, {
    CodexPager: () => CodexPager,
    isCodexField: () => isCodexField,
    sampleCodexFeed: () => sampleCodexFeed,
    threadSlot: () => threadSlot
  });
  var field = /^threads\.([0-2])\.(name|status)$/;
  var pageSize = 3;
  var attention = /* @__PURE__ */ new Set(["Awaiting input", "Awaiting approval"]);
  function threadSlot(target) {
    const match = /^codex\.threads\.open\.([0-2])$/.exec(target);
    return match ? Number(match[1]) : null;
  }
  function isCodexField(source2) {
    return source2?.type === "json" && source2.target === "Codex status" && (source2.key === "summary" || field.test(source2.key));
  }
  var CodexPager = class {
    constructor() {
      this.reset();
    }
    reset() {
      this.page = 0;
      this.pages = 1;
    }
    move(target) {
      if (target === "codex.threads.next") this.page = Math.min(this.pages - 1, this.page + 1);
      else if (target === "codex.threads.previous") this.page = Math.max(0, this.page - 1);
      else return false;
      return true;
    }
    value(source2, feed, nowSeconds = Date.now() / 1e3) {
      if (!isCodexField(source2)) return "";
      let status = "";
      if (!feed) status = "Choose Codex feed";
      else if (feed.version !== 1 || typeof feed.online !== "boolean" || !Number.isFinite(feed.updatedAt) || !Array.isArray(feed.threads)) status = "Invalid feed";
      else if (!feed.online) status = "Codex offline";
      else if (nowSeconds - feed.updatedAt > 45) status = "Feed stopped";
      else if (!feed.threads.length) status = "No threads";
      if (status) {
        this.reset();
        return source2.key === "summary" ? status : "";
      }
      this.pages = Math.ceil(feed.threads.length / pageSize);
      this.page = Math.min(this.pages - 1, this.page);
      if (source2.key === "summary") {
        const count = feed.threads.reduce((n, row) => n + Number(attention.has(row?.status)), 0);
        return this.page + 1 + "/" + this.pages + " · " + count + (count === 1 ? " needs attention" : " need attention");
      }
      const [, i, key] = field.exec(source2.key);
      const value = feed.threads[this.page * pageSize + Number(i)]?.[key];
      return typeof value === "string" ? value : "";
    }
  };
  function sampleCodexFeed(nowSeconds = Date.now() / 1e3) {
    return { version: 1, online: true, updatedAt: nowSeconds, threads: [
      { name: "Review the new layout", status: "Awaiting input" },
      { name: "Investigate game scores", status: "Thinking" },
      { name: "Build a clock widget", status: "Working" },
      { name: "Check export settings", status: "Stalled" },
      { name: "Update the welcome page", status: "Done" }
    ] };
  }

  // web_studio/app.js
  init_assets();
  var FACTORY_URL = "https://www.aulastar.com/uploads/soft/20240621/L99%20reset%20firmware%202026.5.25.zip";
  var byId = (id2) => document.getElementById(id2);
  var clone = (value) => structuredClone(value);
  var desktopOnly = /* @__PURE__ */ new Set(["app", "focus", "media", "running"]);
  var fileBindings = /* @__PURE__ */ new Map();
  var previewSnapshots = /* @__PURE__ */ new WeakMap();
  var filePreviews = /* @__PURE__ */ new WeakMap();
  var liveCodexPager = new CodexPager();
  var events = [];
  var templates;
  var saved;
  var shell;
  var loadWarning;
  var session;
  var connecting = false;
  var linkStatus = "";
  var projectNumber = 0;
  var sessionProject = "";
  var sessionProjectName = "";
  var setupBody;
  var setupTab = "install";
  var factoryFile;
  var exportType = "kit";
  var output;
  var generating = false;
  var progressText = "";
  var buildError = "";
  function node(tag, text2, className) {
    const item = document.createElement(tag);
    if (text2 !== void 0) item.textContent = text2;
    if (className) item.className = className;
    return item;
  }
  function button2(text2, fn, className = "secondary") {
    const b = node("button", text2, className);
    b.type = "button";
    b.addEventListener("click", fn);
    return b;
  }
  function link(text2, href, className) {
    const a = node("a", text2, className);
    a.href = href;
    a.rel = "noopener noreferrer";
    a.target = "_blank";
    return a;
  }
  function details(title, text2) {
    const d = node("details", void 0, "web-details");
    d.append(node("summary", title), node("p", text2));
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
      build: { ready: !!output }
    };
  }
  async function api(path, payload) {
    if (path === "state") {
      templates = await loadAsset("templates");
      try {
        saved = await loadProject();
      } catch {
        loadWarning = "Browser storage is unavailable or the saved project could not be read. Use Project → Export project to keep a copy.";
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
    filePreviews = /* @__PURE__ */ new WeakMap();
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
    return {
      "Desktop app": "Launch with the Windows companion",
      "Focus a running app": "Bring an open window forward with the Windows companion",
      "App status": "Check a process with the Windows companion",
      "Media control": "Send a media key with the Windows companion",
      "Steam game": "Offer the game's Steam link or launch with Windows",
      "Custom event": "See a named touch event in Keyboard activity",
      "Text feed": "Show text from a file you choose",
      "Game data": "Display a field from a game’s JSON file"
    }[title] || fallback;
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
      window.showOpenFilePicker({
        multiple: false,
        types: kind === "json" ? [{ description: "JSON data", accept: { "application/json": [".json"] } }] : [
          {
            description: "Text data",
            accept: { "text/plain": [".txt", ".log", ".csv", ".md"] }
          }
        ]
      }).then(async ([handle]) => {
        const file = checkFile(await handle.getFile(), kind);
        assign({ handle, name: file.name });
      }).catch((e) => {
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
    const binding2 = fileBindings.get(name);
    const chosen = binding2?.kind === kind;
    parent.append(
      node(
        "p",
        chosen ? (binding2.handle ? "Live file · " : "File snapshot · ") + binding2.name : "Choose a local " + (kind === "json" ? "JSON" : "text") + " file for this browser session.",
        "web-hint"
      )
    );
    parent.append(
      node(
        "p",
        kind === "json" ? "JSON files up to 512 KiB. Preview shows the selected field." : "Preview shows the last nonempty line of your text file or game log.",
        "web-hint"
      )
    );
    const pick = button2(
      chosen ? "Change file…" : "Choose file…",
      () => bindDataFile(kind, name, parent),
      "wide-button"
    );
    pick.disabled = !name;
    parent.append(pick);
    if (chosen)
      parent.append(
        button2(
          "Disconnect file",
          () => {
            fileBindings.delete(name);
            parent.replaceChildren();
            fileControls(parent, kind, name);
          },
          "wide-button"
        )
      );
    if (typeof window.showOpenFilePicker !== "function")
      parent.append(
        node("p", "This browser reads a snapshot. Choose the file again to refresh it.", "web-hint")
      );
  }
  function bindingEditor(parent, kind, name, usage) {
    if (kind === "app") {
      if (usage === "focus") {
        parent.append(
          node("p", "Export this design, then import it in L99 Studio for Windows. Select this button and choose the app’s .exe. Start the Windows companion to use it on the keyboard.", "web-hint"),
          button2("Export for Windows Studio…", () => {
            try {
              shell.exportProject();
            } catch (error) {
              shell.notify(message(error), true);
            }
          }, "wide-button")
        );
        return;
      }
      parent.append(
        node(
          "p",
          "Choose the executable in L99 Studio for Windows. This connection name travels with your project.",
          "web-hint"
        )
      );
      return;
    }
    const group = node("div");
    parent.append(group);
    fileControls(group, kind, name);
  }
  async function readBinding(binding2) {
    try {
      const file = binding2.handle ? await binding2.handle.getFile() : binding2.file;
      if (binding2.kind === "text") {
        const tail = await file.slice(-65536).text();
        const lines = tail.split(/[\r\n\v\f\u001c-\u001e\u0085\u2028\u2029]/);
        return {
          value: lines.reverse().find((line) => line.trim())?.trim() || ""
        };
      }
      if (file.size > 524288) return { error: "JSON too large" };
      const bytes = await file.arrayBuffer();
      try {
        const text2 = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
        const value = JSON.parse(
          text2,
          (_key, item, context) => typeof item === "number" && !Number.isSafeInteger(item) && /^-?\d+$/.test(context?.source) ? context.source : item
        );
        return { value };
      } catch {
        return { error: "Invalid data" };
      }
    } catch {
      return { error: "File unavailable" };
    }
  }
  function bindingSnapshot(binding2, pollFiles) {
    if (pollFiles) {
      if (!pollFiles.has(binding2)) pollFiles.set(binding2, readBinding(binding2));
      return pollFiles.get(binding2);
    }
    let entry = previewSnapshots.get(binding2);
    if (!entry || Date.now() > entry.expires) {
      entry = { expires: Infinity, result: readBinding(binding2) };
      entry.result.then(() => {
        entry.expires = Date.now() + 250;
      });
      previewSnapshots.set(binding2, entry);
    }
    return entry.result;
  }
  async function readValue(widget2, pager = liveCodexPager, pollFiles) {
    const source2 = widget2.source, binding2 = fileBindings.get(source2.target);
    const isThread = isCodexField(source2);
    const unbound = () => isThread ? pager.value(source2, null) : "Choose a file";
    if (!binding2 || binding2.kind !== source2.type) return unbound();
    const snapshot = await bindingSnapshot(binding2, pollFiles);
    if (binding2 !== fileBindings.get(source2.target)) return unbound();
    if (snapshot.error) {
      if (!isThread) return snapshot.error;
      pager.reset();
      return source2.key === "summary" ? snapshot.error === "File unavailable" ? "Feed unavailable" : "Invalid feed" : "";
    }
    let value = snapshot.value;
    if (isThread) return pager.value(source2, value);
    if (source2.type === "text") return value;
    for (let key of source2.key ? source2.key.split(".") : []) {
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
  function previewValue(widget2, pager) {
    const source2 = widget2.source, binding2 = fileBindings.get(source2.target);
    if (!binding2 || binding2.kind !== source2.type) return "Choose a file";
    let row = filePreviews.get(widget2);
    if (!row || row.binding !== binding2 || row.key !== source2.key) {
      row = { binding: binding2, key: source2.key, value: "Reading…", updated: 0, pending: false };
      filePreviews.set(widget2, row);
    }
    if (!row.pending && Date.now() - row.updated >= 2e3) {
      row.pending = true;
      readValue(widget2, pager).then((value) => {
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
      return ["http:", "https:"].includes(parsed.protocol) && !parsed.username && !parsed.password ? parsed : null;
    } catch {
      return null;
    }
  }
  function onEvent(event) {
    const at = (/* @__PURE__ */ new Date()).toISOString();
    const row = {
      at,
      type: event.type,
      page: event.page,
      widget: event.widget,
      label: event.label,
      target: event.target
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
      const pending = connectDevice(selected, {
        readValue: (widget2, pollFiles) => readValue(widget2, liveCodexPager, pollFiles),
        onStatus: (s) => {
          if (generation === projectNumber) setStatus(s);
        },
        onEvent: (e) => {
          if (generation === projectNumber) onEvent(e);
        }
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
        "web-hint"
      )
    );
    const ready2 = serialAvailable(), status = node("div", void 0, "web-status");
    status.append(
      node(
        "strong",
        session?.connected ? "Connected to " + sessionProjectName : connecting ? "Choosing keyboard" : "Keyboard disconnected"
      )
    );
    const line = node(
      "p",
      linkStatus || "The keyboard must already have the resource image for this project."
    );
    line.id = "web-session-status";
    status.append(line);
    body.append(status);
    const linkButton = button2(
      session ? "Disconnect keyboard" : "Connect keyboard",
      session ? disconnect : connect,
      session ? "secondary" : "primary"
    );
    linkButton.disabled = connecting || !session && !ready2;
    body.append(linkButton);
    if (!ready2)
      body.append(
        node(
          "p",
          !window.isSecureContext ? "Use the HTTPS version of this page to connect over USB." : "This browser supports the editor and layout export. For live USB, open Studio in a desktop browser with Web Serial, such as Chrome or Edge.",
          "web-note"
        )
      );
    if (session && sessionProject !== JSON.stringify(project))
      body.append(
        node(
          "p",
          "The connection is using the design you started with. After installing your revised layout, disconnect and reconnect to use it.",
          "web-note"
        )
      );
    body.append(
      details(
        "Using this layout for the first time?",
        "Choose Install layout to download the Windows install kit. Once the updater finishes, open a Studio page on the keyboard and connect it here. Close any desktop companion using the same display port."
      )
    );
    body.append(
      button2(
        "Install layout",
        () => {
          setupTab = "install";
          refreshSetup();
        },
        "wide-button"
      )
    );
  }
  function showActivity(body) {
    body.append(
      node("h3", "Keyboard activity"),
      node("p", "The most recent 100 confirmed actions from this session appear here.", "web-hint")
    );
    if (!events.length) {
      body.append(
        node(
          "p",
          "Connect a matching layout and tap a browser integration on the keyboard.",
          "web-note"
        )
      );
      return;
    }
    const list2 = node("ol", void 0, "web-events");
    for (const event of [...events].reverse()) {
      const row = node("li"), time = node("time", new Date(event.at).toLocaleTimeString());
      row.append(
        time,
        node(
          "span",
          event.type === "counter" ? event.target + " · " + event.value : event.type === "event" ? "Event · " + event.target : event.label || event.type
        )
      );
      if (event.url) row.append(link("Open ↗", event.url));
      list2.append(row);
    }
    body.append(
      button2(
        "Export activity (.jsonl)",
        () => {
          const data = events.map((e) => JSON.stringify(e)).join("\n") + "\n";
          const url = URL.createObjectURL(new Blob([data], { type: "application/x-ndjson" }));
          const a = node("a");
          a.href = url;
          a.download = "l99-events.jsonl";
          a.click();
          setTimeout(() => URL.revokeObjectURL(url), 3e4);
        },
        "secondary"
      ),
      list2
    );
  }
  var formats = {
    kit: {
      label: "Windows install kit (.zip)",
      action: "Build install kit",
      download: "Download install kit"
    },
    image: {
      label: "Screen resource image (.bin)",
      action: "Build screen image",
      download: "Download screen image"
    },
    stock: {
      label: "Restore factory layout (.zip)",
      action: "Build restore kit",
      download: "Download restore kit"
    }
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
    const generation = projectNumber, format = exportType, file = factoryFile;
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
        const { buildResources: buildResources2 } = await Promise.resolve().then(() => (init_compiler(), compiler_exports));
        const result2 = await buildResources2(p, file, { onProgress: setProgress });
        blob = result2.blob;
      } else {
        const { buildInstallKit: buildInstallKit2 } = await Promise.resolve().then(() => (init_kit(), kit_exports));
        blob = await buildInstallKit2(p, file, { onProgress: setProgress, stock: format === "stock" });
      }
      if (generation !== projectNumber || original !== JSON.stringify(shell.currentProject())) return;
      const stem = p.name.replace(/[^a-zA-Z0-9_-]+/g, "-").replace(/^-|-$/g, "").slice(0, 48) || "layout";
      output = {
        url: URL.createObjectURL(blob),
        snapshot: original,
        name: format === "image" ? "UartTFT-II_Flash.bin" : format === "stock" ? "L99-factory-restore.zip" : "L99-" + stem + "-install.zip"
      };
      shell.notify(
        "Your " + (format === "image" ? "screen image" : "Windows kit") + " is ready to download."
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
    const steps = node("ol", void 0, "web-help-list");
    for (const text2 of items) steps.append(node("li", text2));
    return steps;
  }
  function installGuide() {
    const guide = node("details", void 0, "web-details");
    guide.append(
      node("summary", "How to install on your L99"),
      list([
        "Extract the install kit to a folder on Windows. Close any Studio USB session or companion using the keyboard.",
        "Keep the keyboard switched on and directly connected by USB. Open HFD_ISP_TOOL_V1.31.exe from the extracted folder.",
        "Hold Fn and press X, 0, then 6. Release Fn and check that the LCD says Bootloader.",
        "Press Start in AULA’s updater and keep power and USB connected until it reports 100% and OK.",
        "After the keyboard returns to Home, open Connect in this tab to use your live widgets."
      ])
    );
    return guide;
  }
  function showInstall(body) {
    body.append(
      node("h3", "Install a layout"),
      node(
        "p",
        "Build your layout in this browser, then use AULA’s updater on Windows to put it on your L99.",
        "web-hint"
      )
    );
    const source2 = node("p", void 0, "web-hint");
    source2.append(
      "Start with the ",
      link("original AULA L99 reset ZIP", FACTORY_URL),
      ". Choose the downloaded May 2026 ZIP below."
    );
    body.append(source2);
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
    const f = node("div", void 0, "web-file"), pick = button2(factoryFile ? "Change source…" : "Choose factory ZIP…", () => picker.click());
    pick.disabled = generating;
    f.append(pick, picker, node("span", factoryFile?.name || "No file selected", "web-file-name"));
    body.append(f);
    const label = node("label", "Build format", "web-control"), select = node("select");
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
        exportType === "stock" ? "The restore kit installs AULA’s original screen layout. Installing it replaces your custom layout and can erase saved photos and GIFs." : exportType === "image" ? "Use the .bin with AULA’s resource-only editor. Choose a Windows install kit for a ready-to-use folder." : "The kit includes AULA’s verified resource updater and your screen image. Installing it replaces the current layout and can erase saved photos and GIFs.",
        "web-note"
      )
    );
    const actions = node("div", void 0, "web-resource-actions"), run = button2(formats[exportType].action, build, output ? "secondary" : "primary");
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
    const tabs = node("div", void 0, "web-tabs");
    tabs.setAttribute("aria-label", "Keyboard setup views");
    for (const [key, title] of [
      ["install", "Install layout"],
      ["connect", "Connect"],
      ["activity", "Activity"]
    ]) {
      const tab = button2(
        title,
        () => {
          setupTab = key;
          refreshSetup();
        },
        "web-tab"
      );
      tab.setAttribute("aria-pressed", String(setupTab === key));
      tabs.append(tab);
    }
    setupBody.append(tabs);
    if (setupTab === "install") showInstall(setupBody);
    else if (setupTab === "connect") showConnection(setupBody, project);
    else showActivity(setupBody);
    if (setupTab !== "activity" && !byId("web-link").hidden) {
      const pending = node("p", void 0, "web-note");
      pending.append(
        "Keyboard link · ",
        link(byId("web-link-title").textContent, byId("web-open-link").href)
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
        "Open Keyboard setup to build a Windows install kit, then connect this tab for live integrations."
      ])
    );
    const actions = node("div", void 0, "web-resource-actions");
    actions.append(
      button2("Choose a template", shell.openTemplates),
      button2(
        "Keyboard setup",
        () => {
          setupTab = "install";
          shell.openSetup();
        },
        "primary"
      )
    );
    body.append(actions);
  }
  function ready(api2) {
    shell = api2;
    shell.onDeviceLabel(deviceLabel());
    byId("hardware").onclick = () => {
      setupTab = "install";
      shell.openSetup();
    };
    byId("device-card").onclick = () => {
      setupTab = "connect";
      shell.openSetup();
    };
    const help = button2("?", quickStart, "web-help");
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
    codex: codex_exports,
    loadIcons: () => loadAsset("icons"),
    hasCodexFeed: () => fileBindings.get("Codex status")?.kind === "json",
    clearPreviewValues: () => {
      filePreviews = /* @__PURE__ */ new WeakMap();
    },
    actionHint,
    integrationHint,
    previewValue,
    bindingEditor,
    replaceProject,
    hardwareDialog,
    ready
  });
  var editor = node("script");
  editor.src = new URL("./shared/studio.js", document.baseURI).href;
  editor.onerror = () => {
    document.body.replaceChildren(
      node("p", "Studio could not load the editor. Reload the page to try again.", "web-note")
    );
  };
  document.head.append(editor);
  window.addEventListener("pagehide", (event) => {
    if (session) void disconnect();
    if (!event.persisted) clearOutput();
  });
})();
