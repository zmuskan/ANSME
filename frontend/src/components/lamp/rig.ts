import { Bone, Group, Vector3 } from "three";

/**
 * The lamp's joints. Measured from the model (metres, y up): the arm lies in
 * the y/z plane and the lamp faces -z. Both arms are parallelograms, so the
 * elbow and the head bracket keep their angle while the arms swing, as they do
 * on the real thing.
 *
 * The order must match J in scripts/build-lamp.mjs.
 */
const JOINTS = [
  "clamp",
  "bracket",
  "lowerA",
  "lowerB",
  "elbow",
  "upperA",
  "upperB",
  "head",
  "shade",
  "springLow",
  "springHigh",
] as const;
type Joint = (typeof JOINTS)[number];

/** A point in the arm's plane: height, then depth. */
type Point = readonly [y: number, z: number];
const SHOULDER: Point = [0.0245, 0];
const ELBOW: Point = [0.37, 0.275];
const TIP: Point = [0.6775, -0.073];
const NECK: Point = [0.695, -0.101];
const LOWER_ROD: Point = [0.0405, 0.032];
const UPPER_ROD: Point = [0.4065, 0.2785];
const SPRING_LOW: readonly [Point, Point] = [
  [0.09, 0],
  [0.1935, 0.1345],
];
const SPRING_HIGH: readonly [Point, Point] = [
  [0.406, 0.2795],
  [0.5145, 0.1115],
];
const BULB = new Vector3(-0.0016, 0.6913, -0.1746);
/** Which way the shade opens in the model. */
const OPENING = new Vector3(-0.255, -0.882, -0.397).normalize();

const REST: Record<Joint, Point> = {
  clamp: [0, 0],
  bracket: [0, 0],
  lowerA: SHOULDER,
  lowerB: LOWER_ROD,
  elbow: ELBOW,
  upperA: ELBOW,
  upperB: UPPER_ROD,
  head: TIP,
  shade: NECK,
  springLow: SPRING_LOW[0],
  springHigh: SPRING_HIGH[0],
};

const sub = (a: Point, b: Point): Point => [a[0] - b[0], a[1] - b[1]];
const add = (a: Point, b: Point): Point => [a[0] + b[0], a[1] + b[1]];
const length = (a: Point) => Math.hypot(a[0], a[1]);
/** Angle around x, measured from straight up towards +z. */
const angle = (a: Point) => Math.atan2(a[1], a[0]);
const turn = ([y, z]: Point, by: number): Point => [
  y * Math.cos(by) - z * Math.sin(by),
  y * Math.sin(by) + z * Math.cos(by),
];
const X = new Vector3(1, 0, 0);

const LOWER = sub(ELBOW, SHOULDER);
const UPPER = sub(TIP, ELBOW);

export class LampRig {
  readonly root = new Group();
  /** Everything above the clamp turns with this. */
  private readonly swivel = new Group();
  private readonly bones: Record<Joint, Bone>;
  readonly skeletonBones: Bone[];
  private readonly direction = new Vector3();

  constructor() {
    this.root.add(this.swivel);
    this.bones = Object.fromEntries(JOINTS.map((name) => [name, new Bone()])) as Record<
      Joint,
      Bone
    >;
    for (const name of JOINTS) {
      const bone = this.bones[name];
      bone.position.set(0, ...REST[name]);
      (name === "clamp" ? this.root : this.swivel).add(bone);
    }
    this.bones.springLow.rotation.x = angle(sub(SPRING_LOW[1], SPRING_LOW[0]));
    this.bones.springHigh.rotation.x = angle(sub(SPRING_HIGH[1], SPRING_HIGH[0]));
    this.skeletonBones = JOINTS.map((name) => this.bones[name]);
    this.root.updateMatrixWorld(true);
  }

  /**
   * Holds the shade above `target` and points it there.
   * `target`, `height` and `back` are in the lamp's own space.
   */
  aim(target: Vector3, height: number, back: number): void {
    const reach = Math.hypot(target.x, target.z);
    this.swivel.rotation.y = Math.atan2(-target.x, -target.z);

    // Where the end of the upper arm has to be, in the arm's plane.
    const neck: Point = [target.y + height, -(reach - back)];
    const wanted = sub(sub(neck, sub(NECK, TIP)), SHOULDER);
    const lower = length(LOWER);
    const upper = length(UPPER);
    const far = Math.min(length(wanted), (lower + upper) * 0.995);
    const open = Math.acos(
      Math.max(-1, Math.min(1, (lower * lower + far * far - upper * upper) / (2 * lower * far))),
    );
    // Of the two solutions, the elbow stays up and behind the lamp.
    const lowerAngle = angle(wanted) + open;
    const elbowAt = add(SHOULDER, turn([lower, 0], lowerAngle));
    const end = add(SHOULDER, turn([far, 0], angle(wanted)));
    const a = lowerAngle - angle(LOWER);
    const b = angle(sub(end, elbowAt)) - angle(UPPER);

    const elbowShift = sub(elbowAt, ELBOW);
    const tipShift = sub(end, TIP);
    this.place("lowerA", SHOULDER, a);
    this.place("lowerB", LOWER_ROD, a);
    this.place("elbow", add(ELBOW, elbowShift));
    this.place("upperA", add(ELBOW, elbowShift), b);
    this.place("upperB", add(UPPER_ROD, elbowShift), b);
    this.place("head", add(TIP, tipShift));
    this.place("shade", add(NECK, tipShift));
    this.stretch("springLow", SPRING_LOW, SPRING_LOW[0], SHOULDER, SHOULDER, a);
    this.stretch(
      "springHigh",
      SPRING_HIGH,
      add(SPRING_HIGH[0], elbowShift),
      ELBOW,
      add(ELBOW, elbowShift),
      b,
    );

    // The shade turns freely on its neck, so it can point exactly at the target.
    const shade = this.bones.shade;
    this.direction
      .copy(target)
      .applyAxisAngle(new Vector3(0, 1, 0), -this.swivel.rotation.y)
      .sub(this.bulb(new Vector3()))
      .normalize();
    shade.quaternion.setFromUnitVectors(OPENING, this.direction);
    this.root.updateMatrixWorld(true);
  }

  /** The bulb in swivel space, using the shade's current pose. */
  private bulb(out: Vector3): Vector3 {
    return out
      .copy(BULB)
      .sub(new Vector3(0, ...NECK))
      .applyQuaternion(this.bones.shade.quaternion)
      .add(this.bones.shade.position);
  }

  bulbWorld(out: Vector3): Vector3 {
    return this.swivel.localToWorld(this.bulb(out));
  }

  private place(name: Joint, [y, z]: Point, by = 0): void {
    const bone = this.bones[name];
    bone.position.set(0, y, z);
    if (name !== "shade") bone.quaternion.setFromAxisAngle(X, by);
  }

  /** Runs a spring from `start` to its pin, which rides on an arm. */
  private stretch(
    name: Joint,
    rest: readonly [Point, Point],
    start: Point,
    pivot: Point,
    pivotNow: Point,
    by: number,
  ): void {
    const pin = add(pivotNow, turn(sub(rest[1], pivot), by));
    const now = sub(pin, start);
    this.place(name, start, angle(now));
    this.bones[name].scale.y = length(now) / length(sub(rest[1], rest[0]));
  }
}
