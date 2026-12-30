/**
 * Turns the "Desk Lamp Arm 01" model into public/media/lamp.glb.
 *
 *   npm i --no-save @gltf-transform/core @gltf-transform/extensions \
 *     @gltf-transform/functions meshoptimizer sharp
 *   node scripts/build-lamp.mjs <folder with desk_lamp_arm_01_1k.gltf>
 *
 * Source: https://polyhaven.com/a/desk_lamp_arm_01 by Kuutti Siitonen and
 * Yann Kervran, CC0. The glTF download is one static mesh. This script finds
 * its loose parts and says which joint each one follows, so the lamp can bend
 * again. The joints themselves are in src/components/lamp/rig.ts.
 */
import path from "node:path";
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";

// The build-only packages may live outside this project.
const from = createRequire(process.env.LAMP_TOOLS ?? import.meta.url);
const load = (name) => import(pathToFileURL(from.resolve(name)).href);
const { NodeIO } = await load("@gltf-transform/core");
const { ALL_EXTENSIONS } = await load("@gltf-transform/extensions");
const { meshopt, textureCompress, weld } = await load("@gltf-transform/functions");
const { MeshoptEncoder } = await load("meshoptimizer");
const sharp = (await load("sharp")).default;

/** Must match JOINTS in src/components/lamp/rig.ts. */
const J = Object.fromEntries(
  "clamp bracket lowerA lowerB elbow upperA upperB head shade springLow springHigh"
    .split(" ")
    .map((name, index) => [name, index]),
);

/** Which joint a loose part follows, from its bounding box (metres, y up, lamp faces -z). */
function jointOf([, y0, z0], [, y1, z1]) {
  const y = (y0 + y1) / 2;
  const z = (z0 + z1) / 2;
  const near = (a, b, r = 0.006) => Math.hypot(y - a, z - b) < r;
  if (y1 < 0.012 || (y0 < -0.05 && y1 < 0.02)) return J.clamp;
  if (y1 - y0 > 0.3) {
    if (y1 < 0.38) return J.lowerA;
    if (y1 < 0.4) return J.lowerB;
    return y0 < 0.38 ? J.upperA : J.upperB;
  }
  if (y0 > 0.08 && y1 < 0.2 && y1 - y0 > 0.09) return J.springLow;
  if (y0 > 0.4 && y1 < 0.53 && y1 - y0 > 0.09) return J.springHigh;
  if (near(0.1935, 0.1345, 0.012)) return J.lowerA; // far pin of the lower spring
  if (near(0.5145, 0.1115, 0.012)) return J.upperA; // far pin of the upper spring
  if (y1 < 0.12) return J.bracket;
  if (near(0.389, 0.3025, 0.004)) return J.lowerB; // cable grommets
  if (near(0.4175, 0.274, 0.004) || near(0.7105, -0.0565, 0.004)) return J.upperB;
  if (y1 < 0.45) return J.elbow;
  if (z1 > -0.07 && z0 > -0.11) return J.head; // plates and pins of the head bracket
  return J.shade;
}

const io = new NodeIO().registerExtensions(ALL_EXTENSIONS);
await MeshoptEncoder.ready;
io.registerDependencies({ "meshopt.encoder": MeshoptEncoder });
const document = await io.read(path.join(process.argv[2], "desk_lamp_arm_01_1k.gltf"));
const buffer = document.getRoot().listBuffers()[0];

for (const primitive of document.getRoot().listMeshes()[0].listPrimitives()) {
  const position = primitive.getAttribute("POSITION");
  const index = primitive.getIndices().getArray();
  const count = position.getCount();
  const points = position.getArray();

  // Vertices at the same place are one point, whatever their normals and UVs.
  const ids = new Map();
  const parent = [];
  const point = Array.from({ length: count }, (_, i) => {
    const key = [0, 1, 2].map((k) => points[i * 3 + k].toFixed(5)).join();
    if (!ids.has(key)) ids.set(key, parent.push(parent.length) - 1);
    return ids.get(key);
  });
  const find = (x) => {
    while (parent[x] !== x) x = parent[x] = parent[parent[x]];
    return x;
  };
  for (let i = 0; i < index.length; i += 3) {
    const [a, b, c] = [0, 1, 2].map((k) => find(point[index[i + k]]));
    parent[b] = a;
    parent[find(c)] = a;
  }
  const boxes = new Map();
  for (let i = 0; i < count; i++) {
    const root = find(point[i]);
    const box = boxes.get(root) ?? { min: [9, 9, 9], max: [-9, -9, -9], size: 0 };
    box.size++;
    for (let k = 0; k < 3; k++) {
      box.min[k] = Math.min(box.min[k], points[i * 3 + k]);
      box.max[k] = Math.max(box.max[k], points[i * 3 + k]);
    }
    boxes.set(root, box);
  }

  const joints = new Uint8Array(count * 4);
  const weights = new Float32Array(count * 4);
  const bulb = count < 2000;
  for (let i = 0; i < count; i++) {
    const { min, max } = boxes.get(find(point[i]));
    const z = points[i * 3 + 2];
    // Two cables cross a joint, so they bend from one side to the other.
    const headCable = !bulb && min[1] > 0.7 && max[1] > 0.755 && max[2] > -0.06;
    const elbowCable = !bulb && min[1] > 0.38 && max[1] < 0.43 && max[1] - min[1] > 0.035;
    let pair = [bulb ? J.shade : jointOf(min, max), 0];
    let blend = 0;
    if (headCable) {
      pair = [J.upperB, J.shade];
      blend = Math.min(1, Math.max(0, (-0.06 - z) / 0.06));
    } else if (elbowCable && max[2] < 0.306 && min[2] > 0.271) {
      pair = [J.lowerB, J.upperB];
      blend = Math.min(1, Math.max(0, (0.3 - z) / 0.026));
    }
    joints.set([pair[0], pair[1]], i * 4);
    weights.set([1 - blend, blend], i * 4);
  }
  const attribute = (type, array) =>
    document.createAccessor().setType(type).setArray(array).setBuffer(buffer);
  primitive.setAttribute("JOINTS_0", attribute("VEC4", joints));
  primitive.setAttribute("WEIGHTS_0", attribute("VEC4", weights));
  console.log(`${boxes.size} loose parts, ${count} vertices`);
}

await document.transform(
  weld(),
  textureCompress({ encoder: sharp, targetFormat: "webp", resize: [1024, 1024], quality: 78 }),
  meshopt({ encoder: MeshoptEncoder, level: "medium", quantizePosition: 14 }),
);
const out = path.resolve(import.meta.dirname, "../public/media/lamp.glb");
await io.write(out, document);
console.log(`Wrote ${out}`);
