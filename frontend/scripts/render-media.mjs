/**
 * Renders the still product images from src/components/lamp/scene.ts.
 *
 *   node scripts/render-media.mjs
 *
 * Needs Playwright with Chromium, and ffmpeg for the WebP files. Neither is
 * needed to build or run the app: the output in public/media is committed.
 */
import { execFileSync } from "node:child_process";
import { createRequire } from "node:module";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import tailwindcss from "@tailwindcss/vite";
import { createServer } from "vite";
import { formatPrice } from "../src/lib/format.ts";

const { chromium } = createRequire(import.meta.url)("playwright");
const root = path.resolve(import.meta.dirname, "..");
const out = mkdtempSync(path.join(tmpdir(), "ansme-media-"));

const server = await createServer({
  root,
  configFile: false,
  logLevel: "error",
  appType: "custom",
  plugins: [tailwindcss()],
  resolve: { alias: { "@": path.join(root, "src") } },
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
const page = await browser.newPage({ deviceScaleFactor: 2 });
await page.goto(`http://localhost:${port}/render`);

const sample = JSON.parse(readFileSync(path.join(root, "src/data/sample-decision.json"), "utf8"))
  .products[0];
const findings = sample.analysis.requirement_assessments.map((item) => ({
  need: item.requirement,
  status: item.status,
  text: item.evidence?.[0]?.text ?? null,
}));
const listing = {
  title: sample.title,
  brand: sample.brand,
  price: formatPrice(sample.price, sample.price_currency),
  rating: `${sample.rating} stars, ${sample.review_count.toLocaleString("en-IN")} reviews`,
  description: sample.description,
  specs: Object.entries(sample.specifications),
  findings,
};

/** `view` "desk" is the landing page at rest. "product" is one lamp by itself. */
const stills = [
  { name: "hero", view: "desk", width: 1440, height: 700 },
  { name: "hero-narrow", view: "desk", width: 400, height: 480 },
  { name: "lamp-marlo", view: "product", width: 480, height: 480 },
  {
    name: "lamp-pell",
    view: "product",
    width: 480,
    height: 480,
    paint: "grayscale(1) brightness(1.65)",
  },
];
for (const still of stills) {
  const data = await page.evaluate(
    async ({ still, listing }) => {
      await import("/src/styles.css");
      const { createLampScene } = await import("/src/components/lamp/scene.ts");
      const canvas = document.createElement("canvas");
      const lamp = await createLampScene({
        canvas,
        listing,
        onRead() {},
        onSwitch() {},
        still: true,
      });
      lamp.resize(still.width, still.height);
      lamp.aim(0);
      if (still.view === "product") await lamp.portrait(still.paint);
      else lamp.settle();
      return canvas.toDataURL("image/png");
    },
    { still, listing },
  );
  const png = path.join(out, `${still.name}.png`);
  writeFileSync(png, Buffer.from(data.split(",")[1], "base64"));
  const target = path.join(root, "public/media", `${still.name}.webp`);
  execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-i", png, "-quality", "84", target]);
}
await browser.close();
await server.close();
console.log(`PNG originals: ${out}`);
