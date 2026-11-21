import { useFrame } from "@react-three/fiber";
import { useMemo } from "react";
import * as THREE from "three";
import type { Stage } from "./stage";

const N = 150;

const vert = /* glsl */ `
attribute float aA; attribute float aS;
uniform float uPx;
varying float vA;
void main(){
  vA = aA;
  vec4 mv = modelViewMatrix * vec4(position, 1.0);
  gl_Position = projectionMatrix * mv;
  gl_PointSize = uPx * aS * (0.6 + aA) * (3.2 / -mv.z) * 0.5;
}`;
const frag = /* glsl */ `
precision highp float;
varying float vA;
void main(){
  vec2 c = gl_PointCoord - 0.5;
  float d = length(c);
  if (d > 0.5) discard;
  float core = smoothstep(0.5, 0.0, d);
  vec3 col = mix(vec3(1.0, 0.42, 0.08), vec3(1.0, 0.82, 0.5), core * core);
  gl_FragColor = vec4(pow(col, vec3(2.2)), core * vA);
}`;

/** Amber data motes streaming from the attended sheet into the figure's hand: "reading the document". */
export default function Beam({ stage, quality }: { stage: Stage; quality: "high" | "mid" | "low" }) {
  const n = quality === "low" ? 70 : N;
  const { geo, seed, mat, pos, alpha } = useMemo(() => {
    const geo = new THREE.BufferGeometry();
    const pos = new Float32Array(n * 3);
    const alpha = new Float32Array(n);
    const size = new Float32Array(n);
    const seed = new Float32Array(n * 4);
    for (let i = 0; i < n; i++) {
      size[i] = 0.55 + Math.random() * 0.9;
      seed.set([Math.random(), Math.random(), Math.random(), Math.random()], i * 4);
    }
    geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    geo.setAttribute("aA", new THREE.BufferAttribute(alpha, 1));
    geo.setAttribute("aS", new THREE.BufferAttribute(size, 1));
    const mat = new THREE.ShaderMaterial({
      vertexShader: vert,
      fragmentShader: frag,
      uniforms: { uPx: { value: 9 } },
      transparent: true,
      depthTest: false,
      depthWrite: false,
    });
    return { geo, seed, mat, pos, alpha };
  }, [n]);

  const a = useMemo(() => new THREE.Vector3(), []);
  const b = useMemo(() => new THREE.Vector3(), []);

  useFrame((state) => {
    const t = state.clock.elapsedTime;
    const e = stage.engage.current;
    const idx = stage.active.current;
    mat.uniforms.uPx.value = 9 * ((state.size.height * state.viewport.dpr) / 900);
    if (idx < 0 || e < 0.02) {
      alpha.fill(0);
      (geo.attributes.aA as THREE.BufferAttribute).needsUpdate = true;
      return;
    }
    const sp = stage.sheets[idx];
    b.copy(stage.hand);
    for (let i = 0; i < n; i++) {
      const s0 = seed[i * 4], s1 = seed[i * 4 + 1], s2 = seed[i * 4 + 2], s3 = seed[i * 4 + 3];
      const u = (t * (0.38 + s3 * 0.25) + s0) % 1; // 0 at the sheet, 1 at the hand
      const k = u * u * (3 - 2 * u);
      // start somewhere on the sheet face, end at the fingertip, bowing outwards in between
      a.set(sp.x + (s1 - 0.5) * 0.6, sp.y + (s2 - 0.5) * 0.4, sp.z + 0.02);
      const bow = Math.sin(Math.PI * k);
      const o = i * 3;
      pos[o] = a.x + (b.x - a.x) * k + Math.sin(t * 2 + s0 * 9) * 0.02 * bow;
      pos[o + 1] = a.y + (b.y - a.y) * k + bow * (0.1 + s2 * 0.12);
      pos[o + 2] = a.z + (b.z - a.z) * k + bow * 0.12 * (s1 - 0.5);
      alpha[i] = Math.min(1, Math.sin(Math.PI * u) * 1.4) * e;
    }
    (geo.attributes.position as THREE.BufferAttribute).needsUpdate = true;
    (geo.attributes.aA as THREE.BufferAttribute).needsUpdate = true;
  });

  return <points geometry={geo} material={mat} frustumCulled={false} renderOrder={50} />;
}
