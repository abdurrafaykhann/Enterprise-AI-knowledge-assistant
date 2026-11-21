import * as THREE from "three";

/** The camera flies down this spline; the archive of documents is scattered around it. */
export const curve = new THREE.CatmullRomCurve3(
  [
    new THREE.Vector3(0, 0.3, 7),
    new THREE.Vector3(0.4, 0.2, -6),
    new THREE.Vector3(-1.4, 0.8, -24),
    new THREE.Vector3(1.6, -0.3, -44),
    new THREE.Vector3(-1.0, 0.7, -66),
    new THREE.Vector3(0.8, 0.1, -88),
    new THREE.Vector3(0, 0.4, -112),
  ],
  false,
  "catmullrom",
  0.4,
);
