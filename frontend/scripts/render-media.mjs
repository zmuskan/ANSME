/**
 * Renders the still product images from src/components/headphones-model.ts.
 *
 *   node scripts/render-media.mjs
 *
 * Needs Playwright with Chromium, and ffmpeg for the WebP files. Neither is
 * needed to build or run the app: the output in public/media is committed.
 */
import { execFileSync } from "node:child_process";
import { createRequire } from "node:module";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { createServer } from "vite";

const { chromium } = createRequire(import.meta.url)("playwright");
const root = path.resolve(import.meta.dirname, "..");
const out = mkdtempSync(path.join(tmpdir(), "ansme-media-"));

const server = await createServer({
  root,
  configFile: false,
  logLevel: "error",
  appType: "custom",
});
server.middlewares.use((request, response, next) => {
  if (request.url !== "/render") return next();
  response.setHeader("Content-Type", "text/html");
  response.end('<body style="margin:0"><canvas id="c"></canvas></body>');
});
await server.listen(0);
const { port } = server.httpServer.address();
const browser = await chromium.launch({
  args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
});
const page = await browser.newPage();
await page.goto(`http://localhost:${port}/render`);

const stills = [
  { name: "headphones-graphite", finish: "GRAPHITE", size: 1200 },
  { name: "headphones-pale", finish: "PALE", size: 720 },
];
for (const still of stills) {
  const data = await page.evaluate(async ({ finish, size }) => {
    const media = await import("/src/components/headphones-model.ts");
    const canvas = document.createElement("canvas");
    const renderer = new media.WebGLRenderer({
      canvas,
      antialias: true,
      alpha: true,
      preserveDrawingBuffer: true,
    });
    renderer.setPixelRatio(2);
    renderer.setSize(size / 2, size / 2, false);
    const { scene, camera, model } = media.buildScene(renderer, media[finish]);
    model.rotation.set(media.POSE.x, media.POSE.y, 0);
    renderer.render(scene, camera);
    return canvas.toDataURL("image/png");
  }, still);
  const png = path.join(out, `${still.name}.png`);
  writeFileSync(png, Buffer.from(data.split(",")[1], "base64"));
  execFileSync("ffmpeg", [
    "-y",
    "-loglevel",
    "error",
    "-i",
    png,
    "-quality",
    "86",
    path.join(root, "public/media", `${still.name}.webp`),
  ]);
}
await browser.close();
await server.close();
console.log(`PNG originals: ${out}`);
