// The template is portable format 1. Ordinary JSON widgets keep their normal dotted keys.
const field = /^threads\.([0-2])\.(name|status)$/;
const pageSize = 3;
const attention = new Set(["Awaiting input", "Awaiting approval"]);

export function threadSlot(target) {
  const match = /^codex\.threads\.open\.([0-2])$/.exec(target);
  return match ? Number(match[1]) : null;
}

export function isCodexField(source) {
  return source?.type === "json" && source.target === "Codex status" &&
    (source.key === "summary" || field.test(source.key));
}

export class CodexPager {
  constructor() { this.reset(); }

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

  value(source, feed, nowSeconds = Date.now() / 1000) {
    if (!isCodexField(source)) return "";
    let status = "";
    if (!feed) status = "Choose Codex feed";
    else if (feed.version !== 1 || typeof feed.online !== "boolean" || !Number.isFinite(feed.updatedAt) ||
      !Array.isArray(feed.threads)) status = "Invalid feed";
    else if (!feed.online) status = "Codex offline";
    else if (nowSeconds - feed.updatedAt > 45) status = "Feed stopped";
    else if (!feed.threads.length) status = "No threads";
    if (status) {
      this.reset();
      return source.key === "summary" ? status : "";
    }
    this.pages = Math.ceil(feed.threads.length / pageSize);
    this.page = Math.min(this.pages - 1, this.page);
    if (source.key === "summary") {
      const count = feed.threads.reduce((n, row) => n + Number(attention.has(row?.status)), 0);
      return (this.page + 1) + "/" + this.pages + " · " + count + (count === 1 ? " needs attention" : " need attention");
    }
    const [, i, key] = field.exec(source.key);
    const value = feed.threads[this.page * pageSize + Number(i)]?.[key];
    return typeof value === "string" ? value : "";
  }
}

// Preview examples only. The live companion always requires the user's local feed.
export function sampleCodexFeed(nowSeconds = Date.now() / 1000) {
  return {version: 1, online: true, updatedAt: nowSeconds, threads: [
    {name: "Review the new layout", status: "Awaiting input"},
    {name: "Investigate game scores", status: "Thinking"},
    {name: "Build a clock widget", status: "Working"},
    {name: "Check export settings", status: "Stalled"},
    {name: "Update the welcome page", status: "Done"},
  ]};
}
