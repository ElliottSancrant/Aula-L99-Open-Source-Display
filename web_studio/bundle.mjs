import {build} from "esbuild";
import {fileURLToPath} from "node:url";
import path from "node:path";

const root = fileURLToPath(new URL("../", import.meta.url));
const result = await build({
  absWorkingDir: root,
  entryPoints: ["web_studio/app.js"],
  format: "iife",
  bundle: true,
  platform: "browser",
  target: "es2022",
  charset: "utf8",
  write: false,
  plugins: [{
    name: "shared-codex-preset",
    setup(build) {
      build.onResolve({filter: /^\.\/codex\.js$/}, () => ({
        path: path.join(root, "studio_web", "codex.js"),
      }));
    },
  }],
});
process.stdout.write(result.outputFiles[0].contents);
