/**
 * An original pair of headphones, built from code: no downloaded model,
 * texture or photograph. The landing page renders it live, and
 * `scripts/render-media.mjs` renders the still images from the same code.
 */
import * as THREE from "three";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";

export { WebGLRenderer } from "three";

export interface Finish {
  shell: number;
  metal: number;
  cushion: number;
  glow: number;
}

export const GRAPHITE: Finish = {
  shell: 0x2a3038,
  metal: 0xaab4c0,
  cushion: 0x14171b,
  glow: 0x35c2ff,
};
export const PALE: Finish = {
  shell: 0xb9bec4,
  metal: 0x767d86,
  cushion: 0x4a4f57,
  glow: 0xffffff,
};

/** Points on the model that the landing page's callouts attach to. */
export const ANCHORS = {
  cup: new THREE.Vector3(1.62, -0.55, 0.1),
  band: new THREE.Vector3(0.35, 1.72, 0.1),
  cushion: new THREE.Vector3(-1.05, -0.75, 0.62),
};

function roundedProfile(radius: number, depth: number, bevel: number): THREE.Vector2[] {
  const points = [new THREE.Vector2(0, depth / 2)];
  for (let i = 0; i <= 10; i++) {
    const a = Math.PI / 2 - (i / 10) * (Math.PI / 2);
    points.push(
      new THREE.Vector2(
        radius - bevel + Math.cos(a) * bevel,
        depth / 2 - bevel + Math.sin(a) * bevel,
      ),
    );
  }
  for (let i = 0; i <= 10; i++) {
    const a = -(i / 10) * (Math.PI / 2);
    points.push(
      new THREE.Vector2(
        radius - bevel + Math.cos(a) * bevel,
        -depth / 2 + bevel + Math.sin(a) * bevel,
      ),
    );
  }
  points.push(new THREE.Vector2(0, -depth / 2));
  return points.reverse();
}

function arc(radius: number, from: number, to: number, squash = 1): THREE.CatmullRomCurve3 {
  const points: THREE.Vector3[] = [];
  for (let i = 0; i <= 40; i++) {
    const a = from + ((to - from) * i) / 40;
    points.push(new THREE.Vector3(Math.cos(a) * radius, Math.sin(a) * radius * squash, 0));
  }
  return new THREE.CatmullRomCurve3(points);
}

function strap(
  curve: THREE.Curve<THREE.Vector3>,
  width: number,
  thickness: number,
): THREE.ExtrudeGeometry {
  const shape = new THREE.Shape();
  const r = thickness / 2;
  const w = width / 2 - r;
  shape.absarc(0, w, r, 0, Math.PI, false);
  shape.absarc(0, -w, r, Math.PI, Math.PI * 2, false);
  shape.closePath();
  return new THREE.ExtrudeGeometry(shape, { steps: 90, extrudePath: curve, curveSegments: 10 });
}

function cup(finish: Finish, side: 1 | -1): THREE.Group {
  const group = new THREE.Group();
  const shell = new THREE.MeshPhysicalMaterial({
    color: finish.shell,
    metalness: 0.35,
    roughness: 0.38,
    clearcoat: 0.6,
    clearcoatRoughness: 0.35,
  });
  const metal = new THREE.MeshStandardMaterial({
    color: finish.metal,
    metalness: 1,
    roughness: 0.24,
  });
  const cushion = new THREE.MeshStandardMaterial({ color: finish.cushion, roughness: 0.92 });

  const body = new THREE.Mesh(new THREE.LatheGeometry(roundedProfile(0.68, 0.36, 0.15), 96), shell);
  const face = new THREE.Mesh(new THREE.LatheGeometry(roundedProfile(0.47, 0.05, 0.02), 96), shell);
  face.position.y = 0.19;
  const ring = new THREE.Mesh(new THREE.TorusGeometry(0.5, 0.016, 16, 120), metal);
  ring.rotation.x = Math.PI / 2;
  ring.position.y = 0.185;
  const light = new THREE.Mesh(
    new THREE.TorusGeometry(0.4, 0.007, 12, 80, Math.PI * 0.55),
    new THREE.MeshStandardMaterial({
      color: finish.glow,
      emissive: finish.glow,
      emissiveIntensity: 2.2,
    }),
  );
  light.rotation.x = Math.PI / 2;
  light.position.y = 0.217;
  const pad = new THREE.Mesh(new THREE.TorusGeometry(0.47, 0.19, 32, 96), cushion);
  pad.rotation.x = Math.PI / 2;
  pad.scale.z = 1.05;
  pad.position.y = -0.27;
  const mesh = new THREE.Mesh(new THREE.CircleGeometry(0.42, 64), cushion);
  mesh.rotation.x = Math.PI / 2;
  mesh.position.y = -0.2;
  group.add(body, face, ring, light, pad, mesh);
  // The lathe turns around Y; the cup faces outwards along X.
  group.rotation.z = -side * (Math.PI / 2);
  group.scale.set(1.12, 1, 0.95);
  const holder = new THREE.Group();
  holder.add(group);
  return holder;
}

export function buildHeadphones(finish: Finish): THREE.Group {
  const model = new THREE.Group();
  const shell = new THREE.MeshPhysicalMaterial({
    color: finish.shell,
    metalness: 0.3,
    roughness: 0.45,
    clearcoat: 0.4,
  });
  const metal = new THREE.MeshStandardMaterial({
    color: finish.metal,
    metalness: 1,
    roughness: 0.22,
  });
  const soft = new THREE.MeshStandardMaterial({ color: finish.cushion, roughness: 0.95 });

  const band = new THREE.Group();
  band.add(new THREE.Mesh(strap(arc(1.34, 0.2, Math.PI - 0.2, 1.02), 0.34, 0.085), shell));
  band.add(new THREE.Mesh(strap(arc(1.25, 0.62, Math.PI - 0.62, 1.02), 0.28, 0.13), soft));
  band.position.y = 0.3;
  model.add(band);

  for (const side of [1, -1] as const) {
    const slider = new THREE.CatmullRomCurve3([
      new THREE.Vector3(side * 1.3, 0.62, 0),
      new THREE.Vector3(side * 1.4, 0.34, 0),
      new THREE.Vector3(side * 1.43, 0.12, 0),
    ]);
    model.add(new THREE.Mesh(strap(slider, 0.13, 0.05), metal));

    // The fork that holds the cup.
    const fork = new THREE.Mesh(new THREE.TorusGeometry(0.76, 0.032, 16, 80, Math.PI), metal);
    fork.rotation.y = Math.PI / 2;
    fork.position.set(side * 1.36, -0.55, 0);
    fork.scale.set(0.97, 0.9, 1);
    model.add(fork);
    for (const end of [1, -1]) {
      const pin = new THREE.Mesh(new THREE.SphereGeometry(0.055, 24, 16), metal);
      pin.position.set(side * 1.36, -0.55, end * 0.735);
      model.add(pin);
    }

    const ear = cup(finish, side);
    ear.position.set(side * 1.32, -0.55, 0);
    ear.rotation.z = side * 0.07;
    model.add(ear);
  }
  return model;
}

export function buildScene(renderer: THREE.WebGLRenderer, finish: Finish) {
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.15;
  const scene = new THREE.Scene();
  const pmrem = new THREE.PMREMGenerator(renderer);
  const environment = pmrem.fromScene(new RoomEnvironment(), 0.03).texture;
  scene.environment = environment;
  scene.environmentIntensity = 0.55;
  pmrem.dispose();

  const key = new THREE.DirectionalLight(0xffffff, 2.4);
  key.position.set(3, 4, 5);
  const rim = new THREE.DirectionalLight(finish.glow, 5);
  rim.position.set(-5, 1.5, -3.5);
  const low = new THREE.DirectionalLight(finish.glow, 1.6);
  low.position.set(4, -3, -2);
  scene.add(key, rim, low);

  const model = buildHeadphones(finish);
  scene.add(model);
  const camera = new THREE.PerspectiveCamera(28, 1, 0.1, 50);
  camera.position.set(0, 0.35, 8.1);
  camera.lookAt(0, 0.12, 0);
  return { scene, camera, model, environment };
}

/** The resting pose, shared by the live scene and the stills. */
export const POSE = { x: 0.1, y: -0.62 };
