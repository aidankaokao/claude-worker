import { build } from "esbuild";
import { mkdir } from "node:fs/promises";

await mkdir("dist-electron", { recursive: true });

const common = {
  bundle: true,
  platform: "node",
  target: "node22",
  format: "cjs",
  external: ["electron"],
  sourcemap: true,
  logLevel: "info",
  // 讓 electron/agent/*.ts 可以 `import foo from "./skills/x.md"` 拿到字串
  loader: { ".md": "text" },
};

await Promise.all([
  build({
    ...common,
    entryPoints: ["electron/main.ts"],
    outfile: "dist-electron/main.js",
  }),
  build({
    ...common,
    entryPoints: ["electron/preload.ts"],
    outfile: "dist-electron/preload.js",
  }),
]);

console.log("✓ electron bundled");
