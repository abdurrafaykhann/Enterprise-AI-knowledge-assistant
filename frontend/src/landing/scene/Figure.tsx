import { useFrame } from "@react-three/fiber";
import { useEffect, useMemo } from "react";
import * as THREE from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import { MeshSurfaceSampler } from "three/examples/jsm/math/MeshSurfaceSampler.js";
import { damp, pointBone, solveTwoBone } from "./figureMath";
import type { Stage } from "./stage";
import { bodyFragment, bodyVertex, particleFragment, particleVertex } from "./shaders";

export type Quality = "high" | "mid" | "low";

// Bone lengths (figure units, roughly metres)
const UPPER = 0.29;
const FORE = 0.27;
const HAND = 0.16;
const SHOULDER_L = new THREE.Vector3(-0.2, 1.4, 0.0);
const SHOULDER_R = new THREE.Vector3(0.2, 1.4, 0.0);

/** Capsule that starts at the origin and runs `length` along +Y. */
function bone(r: number, length: number, sx = 1, sz = 1) {
  const g = new THREE.CapsuleGeometry(r, Math.max(length - 2 * r, 0.001), 6, 20);
  g.translate(0, length / 2, 0);
  g.scale(sx, 1, sz);
  return g;
}

function ellipsoid(r: number, sx: number, sy: number, sz: number, oy = 0) {
  const g = new THREE.SphereGeometry(r, 32, 24);
  g.scale(sx, sy, sz);
  g.translate(0, oy, 0);
  return g;
}

/** A relaxed open hand (palm + four fingers + thumb) merged into one geometry. */
function handGeometry() {
  const parts: THREE.BufferGeometry[] = [bone(0.04, 0.1, 1.55, 0.55)];
  const lens = [0.06, 0.074, 0.068, 0.054];
  const xs = [-0.027, -0.009, 0.009, 0.027];
  lens.forEach((L, i) => {
    const f = bone(0.0128, L);
    f.rotateZ(-(i - 1.5) * 0.1);
    f.translate(xs[i], 0.088, 0);
    parts.push(f);
  });
  const thumb = bone(0.0155, 0.058);
  thumb.rotateZ(-0.95);
  thumb.translate(0.046, 0.032, 0.004);
  parts.push(thumb);
  return mergeGeometries(parts)!;
}

const PARTS = {
  pelvis: 0, torso: 1, neck: 2, head: 3, shL: 4, shR: 5,
  upL: 6, foL: 7, haL: 8, upR: 9, foR: 10, haR: 11,
} as const;
const LIMB_COUNT = 12;

function buildRig(quality: Quality) {
  const root = new THREE.Group();
  const geos: THREE.BufferGeometry[] = [];
  geos[PARTS.pelvis] = ellipsoid(0.15, 1.15, 0.7, 0.8);
  geos[PARTS.torso] = bone(0.125, 0.52, 1.42, 0.9);
  geos[PARTS.neck] = bone(0.04, 0.11);
  geos[PARTS.head] = ellipsoid(0.105, 0.88, 1.12, 0.96, 0.12);
  geos[PARTS.shL] = ellipsoid(0.058, 1, 1, 1);
  geos[PARTS.shR] = ellipsoid(0.058, 1, 1, 1);
  geos[PARTS.upL] = bone(0.042, UPPER);
  geos[PARTS.foL] = bone(0.034, FORE);
  geos[PARTS.haL] = handGeometry();
  geos[PARTS.upR] = bone(0.042, UPPER);
  geos[PARTS.foR] = bone(0.034, FORE);
  geos[PARTS.haR] = handGeometry();

  const uniforms = {
    uTime: { value: 0 },
    uCore: { value: new THREE.Vector3() },
    uWaist: { value: 0.98 },
    uDissolve: { value: 0 },
    uTint: { value: 0 },
    uA: { value: new THREE.Color(0.03, 0.042, 0.115) },
    uB: { value: new THREE.Color(0.3, 0.38, 0.62) },
    uAmber: { value: new THREE.Color(1.0, 0.56, 0.2) },
    uPersona: { value: new THREE.Color(0.3, 0.5, 1.0) },
  };
  const material = new THREE.ShaderMaterial({ vertexShader: bodyVertex, fragmentShader: bodyFragment, uniforms });

  const limbs: THREE.Group[] = geos.map((g) => {
    const group = new THREE.Group();
    group.add(new THREE.Mesh(g, material));
    root.add(group);
    return group;
  });

  // static placements
  limbs[PARTS.pelvis].position.set(0, 0.93, 0);
  limbs[PARTS.torso].position.set(0, 0.95, 0);
  limbs[PARTS.neck].position.set(0, 1.44, 0);
  limbs[PARTS.head].position.set(0, 1.52, 0);
  limbs[PARTS.shL].position.copy(SHOULDER_L);
  limbs[PARTS.shR].position.copy(SHOULDER_R);

  // ---- dust particles that ride on every limb surface -----------------------------------------
  const counts: Record<number, number> = {
    [PARTS.pelvis]: 260, [PARTS.torso]: 1500, [PARTS.neck]: 60, [PARTS.head]: 520,
    [PARTS.shL]: 90, [PARTS.shR]: 90, [PARTS.upL]: 280, [PARTS.foL]: 240, [PARTS.haL]: 220,
    [PARTS.upR]: 280, [PARTS.foR]: 240, [PARTS.haR]: 240,
  };
  const k = quality === "high" ? 1 : quality === "mid" ? 0.6 : 0.35;
  const total = Object.values(counts).reduce((a, b) => a + Math.round(b * k), 0);
  const pos = new Float32Array(total * 3);
  const nor = new Float32Array(total * 3);
  const rnd = new Float32Array(total * 3);
  const lmb = new Float32Array(total);
  const p = new THREE.Vector3();
  const n = new THREE.Vector3();
  let o = 0;
  geos.forEach((g, i) => {
    const sampler = new MeshSurfaceSampler(new THREE.Mesh(g)).build();
    const c = Math.round(counts[i] * k);
    for (let j = 0; j < c; j++, o++) {
      sampler.sample(p, n);
      pos.set([p.x, p.y, p.z], o * 3);
      nor.set([n.x, n.y, n.z], o * 3);
      rnd.set([Math.random(), Math.random(), Math.random()], o * 3);
      lmb[o] = i;
    }
  });
  const pg = new THREE.BufferGeometry();
  pg.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  pg.setAttribute("aNormal", new THREE.BufferAttribute(nor, 3));
  pg.setAttribute("aRand", new THREE.BufferAttribute(rnd, 3));
  pg.setAttribute("aLimb", new THREE.BufferAttribute(lmb, 1));

  const smoothed = limbs.map(() => new THREE.Matrix4());
  const pu = {
    uCur: { value: limbs.map((l) => l.matrixWorld) },
    uSm: { value: smoothed },
    uTime: uniforms.uTime,
    uPx: { value: 14 },
    uAura: { value: 0.22 },
    uDissolve: uniforms.uDissolve,
    uWaist: uniforms.uWaist,
  };
  const pm = new THREE.ShaderMaterial({
    vertexShader: particleVertex, fragmentShader: particleFragment, uniforms: pu,
    transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
  });
  const points = new THREE.Points(pg, pm);
  points.frustumCulled = false;

  return { root, limbs, uniforms, pu, points, smoothed, material, particleMaterial: pm, geos, pg };
}

const _a = new THREE.Vector3();
const _b = new THREE.Vector3();
const _c = new THREE.Vector3();
const _tgt = new THREE.Vector3();
const _dir = new THREE.Vector3();
const _plane = new THREE.Plane(new THREE.Vector3(0, 0, 1), 0);
const _ray = new THREE.Raycaster();
const _q = new THREE.Quaternion();
const _g = new THREE.Vector3();
const _g2 = new THREE.Vector3();
const _pole = new THREE.Vector3();
const _pole2 = new THREE.Vector3();
const _yAxis = new THREE.Vector3(0, 1, 0);

export interface FigureProps {
  x: number;
  y?: number;
  stage: Stage;
  scale: number;
  quality: Quality;
  /** 0..1 scroll progress through the hero; subtly moves the figure as you scroll. */
  scroll: { current: number };
  /** 0 = none, 1 = strong dust dissolve (driven by interaction in later sections). */
  dissolve?: { current: number };
}

export default function Figure({ x, y = 0, stage, scale, quality, scroll, dissolve }: FigureProps) {
  const rig = useMemo(() => buildRig(quality), [quality]);
  useEffect(
    () => () => {
      rig.geos.forEach((g) => g.dispose());
      rig.pg.dispose();
      rig.material.dispose();
      rig.particleMaterial.dispose();
    },
    [rig],
  );

  const smooth = useMemo(
    () => ({
      px: 0, py: 0, moved: 0, idle: 9, last: new THREE.Vector2(), reach: new THREE.Vector3(-0.46, 1.5, 0.4),
      autoT: -1.4, idx: 0, engage: 0, nodT: 9, sheet: new THREE.Vector3(0.7, 1.6, 0.3),
      cur: new THREE.Vector3(0, 1.5, 3), hy: 0, hp: 0,
    }),
    [],
  );

  useFrame((state, dtRaw) => {
    const dt = Math.min(dtRaw, 0.05);
    const t = state.clock.elapsedTime;
    const { root, limbs, uniforms, pu, smoothed } = rig;
    const s = scroll.current;
    const e = smooth.engage;
    const ee = e * e * (3 - 2 * e);

    // ---- global pose: turn between the headline and the document it is reading, breathe -----
    smooth.px = damp(smooth.px, state.pointer.x, 3.2, dt);
    smooth.py = damp(smooth.py, state.pointer.y, 3.2, dt);
    root.rotation.y = -0.38 + smooth.px * 0.14 + Math.sin(t * 0.5) * 0.025 + ee * 0.55;
    root.rotation.z = -0.025 * ee + Math.sin(t * 0.37) * 0.008;
    root.position.set(Math.sin(t * 0.43) * 0.015 - ee * 0.03, -s * 0.25 + Math.sin(t * 1.5) * 0.004, 0);
    const breath = Math.sin(t * 1.5);
    limbs[PARTS.torso].scale.set(1 + breath * 0.012, 1 + breath * 0.01, 1 + breath * 0.02);
    limbs[PARTS.torso].rotation.set(0, Math.sin(t * 0.6) * 0.03, 0);
    root.updateMatrixWorld(true);

    // ---- director: decide which sheet the figure is reading ---------------------------------
    const movedNow = state.pointer.distanceTo(smooth.last) > 0.002;
    if (movedNow) smooth.moved = Math.min(smooth.moved + 1, 40);
    smooth.idle = movedNow ? 0 : smooth.idle + dt;
    smooth.last.copy(state.pointer);

    const el = stage.eligible;
    let hover = -1;
    if (smooth.moved > 3 && smooth.idle < 2.2) {
      const asp = state.size.width / state.size.height;
      let best = 0.3;
      for (const i of el) {
        _a.copy(stage.sheets[i]).project(state.camera);
        const d = Math.hypot((_a.x - state.pointer.x) * asp, _a.y - state.pointer.y);
        if (d < best) {
          best = d;
          hover = i;
        }
      }
    }
    smooth.autoT += dt;
    const PERIOD = 5.2;
    const autoIdx = el[Math.max(0, Math.floor(smooth.autoT / PERIOD)) % el.length];
    const autoOn = smooth.autoT > 0 && smooth.autoT % PERIOD < 4.0;
    const want = hover >= 0 ? hover : autoIdx;
    const on = hover >= 0 || autoOn;
    if (want !== smooth.idx) {
      smooth.idx = want;
      smooth.nodT = 0;
    }
    smooth.engage = damp(smooth.engage, on ? 1 : 0, on ? 2.4 : 3.2, dt);
    smooth.nodT += dt;
    stage.active.current = on || smooth.engage > 0.15 ? smooth.idx : -1;
    stage.engage.current = smooth.engage;

    // sheet position in the figure's local space, aimed at the near edge of the sheet
    _tgt.copy(stage.sheets[smooth.idx]);
    root.worldToLocal(_tgt);
    _tgt.x -= 0.12;
    _tgt.y -= 0.1;
    smooth.sheet.x = damp(smooth.sheet.x, _tgt.x, 4.5, dt);
    smooth.sheet.y = damp(smooth.sheet.y, _tgt.y, 4.5, dt);
    smooth.sheet.z = damp(smooth.sheet.z, _tgt.z, 4.5, dt);

    // ---- cursor in the figure's space (for the right arm and the gaze) ----------------------
    _plane.constant = -(root.position.z + 0.42);
    _ray.setFromCamera(state.pointer, state.camera);
    const hit = _ray.ray.intersectPlane(_plane, _tgt);
    const engaged = smooth.moved > 3;
    if (hit) {
      root.worldToLocal(_tgt);
      smooth.cur.x = damp(smooth.cur.x, _tgt.x, 5, dt);
      smooth.cur.y = damp(smooth.cur.y, _tgt.y, 5, dt);
      smooth.cur.z = damp(smooth.cur.z, _tgt.z, 5, dt);
    }
    if (hit && engaged) {
      smooth.reach.x = damp(smooth.reach.x, smooth.cur.x, 5, dt);
      smooth.reach.y = damp(smooth.reach.y, smooth.cur.y, 5, dt);
      smooth.reach.z = damp(smooth.reach.z, smooth.cur.z, 5, dt);
    } else if (!engaged) {
      smooth.reach.x = damp(smooth.reach.x, -0.46, 2, dt);
      smooth.reach.y = damp(smooth.reach.y, 1.5, 2, dt);
      smooth.reach.z = damp(smooth.reach.z, 0.4, 2, dt);
    }

    // ---- head: look at the sheet being read, otherwise at the cursor (or the viewer) ---------
    const lookCursor = engaged && smooth.idle < 4 ? smooth.cur : _g.set(0, 1.5, 3);
    _g2.copy(lookCursor).lerp(smooth.sheet, ee * 0.9);
    const hx = _g2.x;
    const hyv = _g2.y - 1.56;
    const hz = Math.max(_g2.z - 0.02, 0.05);
    const yaw = Math.max(-0.95, Math.min(0.95, Math.atan2(hx, hz)));
    const pitch = Math.max(-0.45, Math.min(0.45, -Math.atan2(hyv, Math.hypot(hx, hz))));
    const nod = Math.sin((Math.min(smooth.nodT, 0.55) / 0.55) * Math.PI) * 0.13;
    smooth.hy = damp(smooth.hy, yaw, 5.5, dt);
    smooth.hp = damp(smooth.hp, pitch, 5.5, dt);
    limbs[PARTS.head].rotation.set(smooth.hp * 0.8 + nod + Math.sin(t * 0.8) * 0.012, smooth.hy * 0.85, -smooth.hy * 0.08 + Math.sin(t * 0.55) * 0.015);
    limbs[PARTS.neck].rotation.set(smooth.hp * 0.2, smooth.hy * 0.25, 0);
    root.updateMatrixWorld(true);

    // ---- screen-left arm follows the cursor (idle: raised toward the headline) -----------------
    _tgt.copy(smooth.reach);
    _tgt.x = Math.min(_tgt.x, -0.24);
    _tgt.x += Math.sin(t * 0.9) * 0.025;
    _tgt.y += Math.cos(t * 1.1) * 0.02;
    _tgt.y = Math.max(_tgt.y, 1.2);
    _tgt.z = Math.max(_tgt.z, 0.18);

    _dir.copy(_tgt).sub(SHOULDER_L).normalize();
    _c.copy(_tgt).addScaledVector(_dir, -HAND * 0.72); // wrist sits short of the fingertip
    solveTwoBone(SHOULDER_L, _c, UPPER, FORE, _pole.set(-0.35, -1, -0.25), _a, _b);
    pointBone(limbs[PARTS.upL], SHOULDER_L, _a);
    pointBone(limbs[PARTS.foL], _a, _b);
    _c.copy(_b).addScaledVector(_dir, 0.1);
    pointBone(limbs[PARTS.haL], _b, _c);
    _q.setFromAxisAngle(_yAxis, Math.PI - 0.5 + Math.sin(t * 0.8) * 0.12);
    limbs[PARTS.haL].quaternion.multiply(_q);

    // ---- screen-right arm lifts to the sheet it is reading, and rests by the side otherwise ----
    _tgt.set(0.3 + Math.sin(t * 0.7) * 0.012, 0.98 + Math.sin(t * 1.3) * 0.01 + breath * 0.004, 0.12);
    _g.copy(smooth.sheet).sub(SHOULDER_R);
    const L = _g.length();
    if (L > 0.64) _g.multiplyScalar(0.64 / L);
    _g.add(SHOULDER_R);
    _g.x += Math.sin(t * 1.7) * 0.012;
    _g.y += Math.sin(t * 2.1) * 0.012;
    _tgt.lerp(_g, ee);
    solveTwoBone(SHOULDER_R, _tgt, UPPER, FORE, _pole.set(0.5, -0.3, -0.7).lerp(_pole2.set(0.15, -1, -0.4), ee), _a, _b);
    pointBone(limbs[PARTS.upR], SHOULDER_R, _a);
    pointBone(limbs[PARTS.foR], _a, _b);
    _dir.copy(_b).sub(_a).normalize();
    _c.copy(_b).addScaledVector(_dir, 0.1);
    pointBone(limbs[PARTS.haR], _b, _c);
    _q.setFromAxisAngle(_yAxis, 0.4 - ee * 0.6 + Math.sin(t * 1.9) * 0.08);
    limbs[PARTS.haR].quaternion.multiply(_q);
    // fingertip in world space: where the data beam lands
    _g.copy(_b).addScaledVector(_dir, 0.15);
    root.localToWorld(_g);
    stage.hand.copy(_g);

    root.updateMatrixWorld(true);

    // ---- uniforms ------------------------------------------------------------------------------
    uniforms.uTime.value = t;
    uniforms.uCore.value.set(0, 1.22, 0.05).applyMatrix4(root.matrixWorld);
    uniforms.uWaist.value = 0.98 * scale + y;
    uniforms.uDissolve.value = damp(uniforms.uDissolve.value, dissolve?.current ?? 0, 3, dt);
    const px = (state.size.height * state.viewport.dpr) / 900;
    pu.uPx.value = 15 * px;
    pu.uAura.value = 0.2 + Math.sin(t * 0.8) * 0.05;
    const a = 1 - Math.exp(-dt * 7);
    for (let i = 0; i < smoothed.length; i++) {
      const cur = limbs[i].matrixWorld.elements;
      const sm = smoothed[i].elements;
      for (let e = 0; e < 16; e++) sm[e] += (cur[e] - sm[e]) * a;
    }
  });

  return (
    <group position={[x, y, 0]} scale={scale}>
      <primitive object={rig.root} />
      <primitive object={rig.points} />
    </group>
  );
}
