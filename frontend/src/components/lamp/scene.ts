import {
  BoxGeometry,
  CanvasTexture,
  Color,
  CylinderGeometry,
  DirectionalLight,
  DoubleSide,
  Fog,
  Group,
  HemisphereLight,
  type Material,
  MathUtils,
  Mesh,
  MeshStandardMaterial,
  NeutralToneMapping,
  PCFShadowMap,
  PerspectiveCamera,
  PlaneGeometry,
  PMREMGenerator,
  Raycaster,
  Scene,
  Skeleton,
  SkinnedMesh,
  SpotLight,
  SRGBColorSpace,
  Vector2,
  Vector3,
  WebGLRenderer,
} from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { MeshoptDecoder } from "three/addons/libs/meshopt_decoder.module.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { type Listing, ListingPage, PAGE } from "./listing";
import { LampRig } from "./rig";

const PAPER = {
  width: 0.46,
  height: 0.46 * (PAGE.height / PAGE.width),
  x: 0.05,
  z: 0.42,
  turn: 0.07,
};
/** The wall is the page's own background, so the scene has no visible edge. */
const NIGHT = { wall: new Color("#101010"), desk: new Color("#3a3a3a") };
const DAY = { wall: new Color("#f5f3ed"), desk: new Color("#dedad1") };
const UP = new Vector3(0, 1, 0);
/** How close the light has to be to a line to read it, in metres. */
const READING_DISTANCE = 0.05;

export interface LampSceneOptions {
  canvas: HTMLCanvasElement;
  listing: Listing;
  /** Called when the light reaches a line, or leaves it. */
  onRead: (index: number | null) => void;
  onSwitch: (on: boolean) => void;
  /** For scripts/render-media.mjs: keeps the picture so it can be saved. */
  still?: boolean;
}

/** Moves `from` towards `to`, at the same speed on any frame rate. */
const ease = (from: number, to: number, rate: number, dt: number) =>
  MathUtils.lerp(from, to, 1 - Math.exp(-rate * dt));

export async function createLampScene(options: LampSceneOptions) {
  const { canvas, listing } = options;
  const [model] = await Promise.all([
    new GLTFLoader().setMeshoptDecoder(MeshoptDecoder).loadAsync("/media/lamp.glb"),
    document.fonts.load('600 40px "Besley Variable"'),
    document.fonts.load('italic 460 40px "Besley Variable"'),
    document.fonts.load('600 40px "Libre Franklin Variable"', `A${listing.price}`),
  ]);

  const renderer = new WebGLRenderer({
    canvas,
    antialias: true,
    alpha: options.still ?? false,
    preserveDrawingBuffer: options.still ?? false,
  });
  renderer.toneMapping = NeutralToneMapping;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = PCFShadowMap;

  const scene = new Scene();
  const pmrem = new PMREMGenerator(renderer);
  const environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  pmrem.dispose();
  scene.environment = environment;
  const wall = NIGHT.wall.clone();
  scene.background = wall;
  // The desk falls away into the dark, as it would outside a studio light.
  const fog = new Fog(wall, 1.9, 3.1);
  scene.fog = fog;

  // ---- Desk and page
  const deskMaterial = new MeshStandardMaterial({ color: NIGHT.desk, roughness: 0.62 });
  const desk = new Mesh(new BoxGeometry(9, 0.022, 3), deskMaterial);
  desk.position.set(0, -0.011, 1.5);
  desk.receiveShadow = desk.castShadow = true;
  scene.add(desk);

  const page = new ListingPage(listing);
  const pageTexture = new CanvasTexture(page.canvas);
  pageTexture.colorSpace = SRGBColorSpace;
  pageTexture.anisotropy = renderer.capabilities.getMaxAnisotropy();
  const paper = new Mesh(
    new PlaneGeometry(PAPER.width, PAPER.height),
    new MeshStandardMaterial({
      map: pageTexture,
      roughness: 0.85,
      envMapIntensity: 0.45,
      shadowSide: DoubleSide,
    }),
  );
  paper.rotation.set(-Math.PI / 2, 0, PAPER.turn);
  paper.position.set(PAPER.x, 0.005, PAPER.z);
  paper.castShadow = paper.receiveShadow = true;
  scene.add(paper);

  const pencil = new Group();
  const wood = new MeshStandardMaterial({ color: "#1c1c1c", roughness: 0.35 });
  const barrel = new Mesh(new CylinderGeometry(0.0042, 0.0042, 0.15, 6), wood);
  const tip = new Mesh(
    new CylinderGeometry(0.0042, 0.0006, 0.016, 6),
    new MeshStandardMaterial({ color: "#b9a58a", roughness: 0.8 }),
  );
  tip.position.y = -0.083;
  pencil.add(barrel, tip);
  pencil.children.forEach((part) => (part.castShadow = true));
  pencil.rotation.set(Math.PI / 2, 0, 0.5);
  pencil.position.set(PAPER.x + 0.29, 0.0042, PAPER.z + 0.14);
  scene.add(pencil);

  // ---- Lamp
  const rig = new LampRig();
  const skeleton = new Skeleton(rig.skeletonBones);
  let glow: MeshStandardMaterial | undefined;
  const parts: SkinnedMesh[] = [];
  model.scene.updateMatrixWorld(true);
  model.scene.traverse((item) => {
    const mesh = item as Mesh;
    if (!mesh.isMesh) return;
    const material = mesh.material as MeshStandardMaterial;
    // Keeps the enamel readable in the dark room.
    material.envMapIntensity = 2.4;
    material.color.setScalar(1.55);
    const skinned = new SkinnedMesh(mesh.geometry, material);
    skinned.frustumCulled = false;
    if (material.emissive.getHex()) {
      glow = material;
    } else {
      skinned.castShadow = skinned.receiveShadow = true;
    }
    mesh.matrixWorld.decompose(skinned.position, skinned.quaternion, skinned.scale);
    skinned.updateMatrixWorld(true);
    skinned.bind(skeleton);
    parts.push(skinned);
  });
  // The bones were bound at the origin. From here the root carries everything.
  rig.root.position.set(0.55, 0, 0.012);
  scene.add(rig.root);
  rig.root.add(...parts);

  const spot = new SpotLight("#fff0dc", 0, 0, 0.7, 0.8, 1.5);
  spot.castShadow = true;
  spot.shadow.mapSize.set(1024, 1024);
  spot.shadow.camera.near = 0.09;
  spot.shadow.camera.far = 2;
  spot.shadow.bias = -0.0006;
  spot.shadow.radius = 5;
  scene.add(spot, spot.target);
  const moon = new DirectionalLight("#ffffff", 0.6);
  moon.position.set(-1.4, 1.5, 0.9);
  moon.castShadow = true;
  moon.shadow.mapSize.set(1024, 1024);
  Object.assign(moon.shadow.camera, {
    left: -1,
    right: 1,
    top: 1,
    bottom: -0.6,
    near: 0.5,
    far: 4,
  });
  moon.shadow.radius = 6;
  moon.shadow.bias = -0.0015;
  const fill = new HemisphereLight("#ffffff", "#8a8a88", 0.4);
  scene.add(moon, moon.target, fill);

  // ---- State
  const camera = new PerspectiveCamera(30, 1, 0.05, 12);
  const goal = new Vector3();
  const light = new Vector3();
  const shown = listing.findings.map(() => 0);
  const read = listing.findings.map((_, index) => index === 0);
  let active: number | null = 0;
  let on = true;
  let power = 0;
  let scroll = 0;
  let scrollNow = 0;
  let orbit = 0;
  let orbitNow = 0;
  let narrow = false;
  let frame = 0;
  let last = 0;
  let visible = true;

  /** The middle of a finding's text on the desk. */
  function place(index: number, out: Vector3): Vector3 {
    const { x, y, width, height } = page.spots[index]!;
    const across = width ? x + width * 0.55 : x + 330;
    out.set(
      (across / PAGE.width - 0.5) * PAPER.width,
      (0.5 - (y + height / 2) / PAGE.height) * PAPER.height,
      0,
    );
    return paper.localToWorld(out).setY(0);
  }

  function nearest(point: Vector3): number | null {
    const local = paper.worldToLocal(point.clone().setY(paper.position.y));
    const x = (local.x / PAPER.width + 0.5) * PAGE.width;
    const y = (0.5 - local.y / PAPER.height) * PAGE.height;
    if (x < -80 || x > PAGE.width + 80) return null;
    let best: number | null = null;
    let distance = (READING_DISTANCE / PAPER.height) * PAGE.height;
    page.spots.forEach((item, index) => {
      const away = Math.abs(y - (item.y + item.height / 2));
      if (away < distance) {
        distance = away;
        best = index;
      }
    });
    return best;
  }

  function setActive(next: number | null): void {
    if (next !== null) read[next] = true;
    if (next === active) return;
    active = next;
    options.onRead(next);
  }

  const from = new Vector3();
  const look = new Vector3();
  function placeCamera(): void {
    const t = MathUtils.smootherstep(scrollNow, 0, 1);
    // Night: across the desk, low enough to see the lamp. Day: straight above the page.
    const swing = orbitNow * (1 - t);
    if (narrow) {
      from.set(0.13, 1.2, 1.56);
      look.set(0.145, 0.185, 0.3);
    } else {
      from.set(-0.15, 1.22, 1.82);
      look.set(-0.19, 0.17, 0.27);
    }
    // Turning around the page keeps it, and the lamp, clear of the headline.
    for (const point of [from, look])
      point.sub(paper.position).applyAxisAngle(UP, swing).add(paper.position);
    from.lerp(new Vector3(PAPER.x, 1.22, PAPER.z + 0.16), t);
    look.lerp(new Vector3(PAPER.x, 0, PAPER.z), t);
    camera.position.copy(from);
    camera.lookAt(look);
  }

  function step(dt: number): boolean {
    const before = [light.x, light.z, power, scrollNow, orbitNow, ...shown];
    light.x = ease(light.x, goal.x, 7, dt);
    light.z = ease(light.z, goal.z, 7, dt);
    power = ease(power, on ? 1 : 0, 9, dt);
    scrollNow = ease(scrollNow, scroll, 9, dt);
    orbitNow = ease(orbitNow, orbit, 8, dt);

    // As the page is lifted into daylight, every line has been read.
    const all = scrollNow > 0.55;
    let marks = false;
    shown.forEach((value, index) => {
      const next = ease(value, all || (read[index] && on) ? 1 : 0, 6, dt);
      marks ||= Math.abs(next - value) > 0.002;
      shown[index] = next;
    });
    if (marks) {
      page.draw(shown);
      pageTexture.needsUpdate = true;
    }

    const day = MathUtils.smoothstep(scrollNow, 0.15, 0.9);
    wall.lerpColors(NIGHT.wall, DAY.wall, day);
    deskMaterial.color.lerpColors(NIGHT.desk, DAY.desk, day);
    scene.environmentIntensity = MathUtils.lerp(0.22, 0.5, day);
    moon.intensity = MathUtils.lerp(0.72, 1.9, day);
    fill.intensity = MathUtils.lerp(0.12, 1.5, day);
    spot.intensity = power * MathUtils.lerp(0.72, 0.1, day);
    if (glow) glow.emissiveIntensity = power * 6;

    // The lamp leans out of the way when the camera goes over the page.
    const away = MathUtils.smoothstep(scrollNow, 0.2, 0.85);
    const target = light.clone();
    target.x = MathUtils.lerp(target.x, PAPER.x + 1, away);
    target.z = MathUtils.lerp(target.z, PAPER.z - 0.12, away);
    rig.root.worldToLocal(target);
    // Held higher towards the front of the desk, so the shade does not hide the page.
    rig.aim(target, 0.36 + Math.max(0, light.z - 0.4) * 0.5, 0.16);
    rig.bulbWorld(spot.position);
    spot.target.position.copy(rig.root.localToWorld(target));
    placeCamera();

    const after = [light.x, light.z, power, scrollNow, orbitNow, ...shown];
    return after.some((value, index) => Math.abs(value - before[index]!) > 0.0002);
  }

  function draw(now: number): void {
    const dt = Math.min(0.05, last ? (now - last) / 1000 : 0.016);
    last = now;
    const moving = step(dt);
    renderer.render(scene, camera);
    // Nothing is drawn while nothing moves.
    frame = moving && visible && !document.hidden ? requestAnimationFrame(draw) : 0;
    if (!frame) last = 0;
  }
  function wake(): void {
    if (!frame && visible && !document.hidden) frame = requestAnimationFrame(draw);
  }

  // ---- Pointer
  const raycaster = new Raycaster();
  const pointer = new Vector2();
  function cast(clientX: number, clientY: number): Raycaster {
    const box = canvas.getBoundingClientRect();
    pointer.set(
      ((clientX - box.left) / box.width) * 2 - 1,
      1 - ((clientY - box.top) / box.height) * 2,
    );
    raycaster.setFromCamera(pointer, camera);
    return raycaster;
  }
  const deskHit = (clientX: number, clientY: number): Vector3 | null =>
    cast(clientX, clientY).intersectObject(desk, false)[0]?.point ?? null;
  const shadeAt = new Vector3();
  function overShade(clientX: number, clientY: number): boolean {
    rig.bulbWorld(shadeAt).y += 0.03;
    return cast(clientX, clientY).ray.distanceToPoint(shadeAt) < 0.085;
  }
  function aimAt(point: Vector3): void {
    goal.set(
      MathUtils.clamp(point.x, PAPER.x - 0.2, PAPER.x + 0.42),
      0,
      MathUtils.clamp(point.z, 0.2, 0.68),
    );
    setActive(on ? nearest(goal) : null);
    wake();
  }

  place(0, goal);
  light.set(PAPER.x + 0.36, 0, 0.3);
  place(0, goal);

  return {
    /** Points the lamp at a finding. */
    aim(index: number): void {
      place(index, goal);
      if (!on) this.toggle(true);
      setActive(index);
      wake();
    },
    point(clientX: number, clientY: number): void {
      const point = deskHit(clientX, clientY);
      if (point && scroll < 0.3) aimAt(point);
    },
    overShade,
    turn(by: number): void {
      const most = narrow ? 0.24 : 0.42;
      orbit = MathUtils.clamp(orbit + by, -most, most);
      wake();
    },
    toggle(next = !on): void {
      on = next;
      options.onSwitch(on);
      setActive(on ? nearest(goal) : null);
      wake();
    },
    scrollTo(progress: number): void {
      scroll = MathUtils.clamp(progress, 0, 1);
      wake();
    },
    resize(width: number, height: number): void {
      narrow = width < 960;
      // On a phone the lamp stands behind the page, so both can be larger.
      rig.root.position.x = narrow ? 0.44 : 0.55;
      renderer.setPixelRatio(Math.min(window.devicePixelRatio, narrow && !options.still ? 1.5 : 2));
      renderer.setSize(width, height, false);
      camera.aspect = width / height;
      // Keeps the same width in view when the window is squarer than the design.
      const wide = narrow ? 0.8 : 1.75;
      const half = Math.tan(MathUtils.degToRad(narrow ? 16.4 : 14.5));
      camera.fov = MathUtils.radToDeg(2 * Math.atan(half * Math.max(1, wide / camera.aspect)));
      camera.updateProjectionMatrix();
      wake();
    },
    setVisible(next: boolean): void {
      visible = next;
      wake();
    },
    wake,
    /** Draws the settled scene once, for stills and tests. */
    settle(): void {
      for (let i = 0; i < 240; i++) step(0.05);
      renderer.render(scene, camera);
    },
    /**
     * The lamp by itself on a clear background, for product images.
     * `paint` is a CSS filter that recolours the enamel.
     */
    async portrait(paint?: string): Promise<void> {
      const material = parts.find((part) => part.castShadow)!.material as MeshStandardMaterial;
      const image = material.map?.image as ImageBitmap | undefined;
      if (paint && image && material.map) {
        const repaint = document.createElement("canvas");
        repaint.width = image.width;
        repaint.height = image.height;
        const context = repaint.getContext("2d")!;
        context.filter = paint;
        context.drawImage(image, 0, 0);
        const map = material.map.clone();
        map.image = repaint;
        map.needsUpdate = true;
        material.map = map;
      }
      scene.background = null;
      renderer.setClearColor(0, 0);
      paper.visible = pencil.visible = desk.visible = false;
      scene.environmentIntensity = 0.5;
      moon.intensity = 1.6;
      rig.root.position.set(0, 0, 0);
      rig.root.rotation.y = 0;
      rig.aim(new Vector3(-0.5, 0, 0.16), 0.36, 0.14);
      camera.fov = 27;
      camera.position.set(-0.35, 0.7, 1.75);
      camera.lookAt(-0.215, 0.29, 0);
      camera.updateProjectionMatrix();
      renderer.render(scene, camera);
    },
    dispose(): void {
      cancelAnimationFrame(frame);
      visible = false;
      scene.traverse((item) => {
        const mesh = item as Mesh;
        if (!mesh.isMesh) return;
        mesh.geometry.dispose();
        for (const material of [mesh.material].flat() as Material[]) {
          for (const value of Object.values(material))
            if (value && typeof value === "object" && "isTexture" in value) value.dispose();
          material.dispose();
        }
      });
      skeleton.dispose();
      environment.dispose();
      renderer.dispose();
    },
  };
}

export type LampScene = Awaited<ReturnType<typeof createLampScene>>;
