import * as THREE from "three";

const UP = new THREE.Vector3(0, 1, 0);
const tmp = new THREE.Vector3();

/** Analytic two-bone IK: place elbow and wrist so the wrist reaches `target` (clamped to reach). */
export function solveTwoBone(
  shoulder: THREE.Vector3,
  target: THREE.Vector3,
  l1: number,
  l2: number,
  pole: THREE.Vector3,
  outElbow: THREE.Vector3,
  outWrist: THREE.Vector3,
) {
  const dir = tmp.copy(target).sub(shoulder);
  let d = dir.length();
  const maxReach = l1 + l2 - 0.002;
  const minReach = Math.abs(l1 - l2) + 0.04;
  d = Math.min(Math.max(d, minReach), maxReach);
  dir.normalize();
  outWrist.copy(shoulder).addScaledVector(dir, d);
  const a = (l1 * l1 - l2 * l2 + d * d) / (2 * d);
  const h = Math.sqrt(Math.max(l1 * l1 - a * a, 0));
  const p = new THREE.Vector3().copy(pole).addScaledVector(dir, -pole.dot(dir));
  if (p.lengthSq() < 1e-6) p.set(0, -1, 0);
  p.normalize();
  outElbow.copy(shoulder).addScaledVector(dir, a).addScaledVector(p, h);
}

/** Orient a bone group (geometry extends along +Y from its origin) from `from` toward `to`. */
export function pointBone(group: THREE.Object3D, from: THREE.Vector3, to: THREE.Vector3) {
  group.position.copy(from);
  tmp.copy(to).sub(from).normalize();
  group.quaternion.setFromUnitVectors(UP, tmp);
}

export const damp = (current: number, target: number, lambda: number, dt: number) =>
  current + (target - current) * (1 - Math.exp(-lambda * dt));
