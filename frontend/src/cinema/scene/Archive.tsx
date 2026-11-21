import { useFrame } from "@react-three/fiber";
import { useEffect, useMemo } from "react";
import * as THREE from "three";
import { curve } from "./path";
import { damp, sx } from "./store";

const vertex = /* glsl */ `
attribute float aSeed; attribute float aTopic;
uniform float uTime; uniform float uHotTopic; uniform float uHot;
varying vec2 vUv; varying float vSeed; varying float vTopic; varying float vDepth;
void main(){
  vUv = uv; vSeed = aSeed; vTopic = aTopic;
  float hot = (uHotTopic > -0.5 && abs(aTopic - uHotTopic) < 0.5) ? uHot : 0.0;
  vec3 pos = position; pos.xy *= 1.0 + hot * 0.22;
  vec4 wp = modelMatrix * instanceMatrix * vec4(pos, 1.0);
  wp.y += sin(uTime * 0.35 + aSeed * 30.0) * 0.14;
  wp.x += cos(uTime * 0.27 + aSeed * 17.0) * 0.08;
  vec4 mv = viewMatrix * wp;
  vDepth = -mv.z;
  gl_Position = projectionMatrix * mv;
}`;

const fragment = /* glsl */ `
precision highp float;
uniform float uLockA; uniform float uLockB; uniform float uHotTopic; uniform float uHot;
varying vec2 vUv; varying float vSeed; varying float vTopic; varying float vDepth;
float hash(float n){ return fract(sin(n * 127.1) * 43758.5453); }
float rbox(vec2 p, vec2 b, float r){ vec2 q = abs(p) - b + r; return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r; }
void main(){
  vec2 p = (vUv - 0.5) * vec2(1.0, 1.3);
  float d = rbox(p, vec2(0.5, 0.65), 0.05);
  if (d > 0.0) discard;
  float edge = smoothstep(-0.014, 0.0, d);
  float rows = 17.0;
  float ry = vUv.y * rows; float row = floor(ry); float f = fract(ry);
  float len = 0.35 + 0.6 * hash(row + vSeed * 50.0);
  float bar = step(0.4, f) * step(f, 0.62) * step(0.1, vUv.x) * step(vUv.x, 0.1 + len * 0.8) * step(row, 14.0) * step(1.0, row);
  float head = step(0.87, vUv.y) * step(0.1, vUv.x) * step(vUv.x, 0.46) * step(vUv.y, 0.93);
  vec3 ink = vec3(0.55, 0.62, 0.9);
  vec3 col = vec3(0.045, 0.06, 0.13) + ink * bar * 0.32 + ink * head * 0.55;
  col += vec3(0.1, 0.14, 0.32) * (1.0 - vUv.y) * 0.4;
  col += vec3(0.35, 0.45, 0.85) * edge * 0.55;

  float lock = vTopic > 5.5 ? uLockB : (vTopic > 3.5 ? uLockA : 0.0);
  float g = dot(col, vec3(0.33));
  col = mix(col, vec3(g) * 0.45, lock * 0.9);
  col += vec3(0.9, 0.18, 0.18) * head * lock * 0.85;

  float hot = (uHotTopic > -0.5 && abs(vTopic - uHotTopic) < 0.5) ? uHot : 0.0;
  hot *= (1.0 - lock);
  vec3 amber = vec3(1.0, 0.56, 0.18);
  col = mix(col, amber * (0.3 + bar * 1.9 + head * 2.2) + amber * edge * 1.6, hot * 0.92);

  float fog = smoothstep(16.0, 72.0, vDepth);
  col = mix(col, vec3(0.018, 0.022, 0.045), fog);
  gl_FragColor = vec4(pow(col, vec3(2.2)), 1.0);
}`;

export const TOPICS = ["remote_work_policy", "leave_policy", "expense_policy", "travel_policy", "supplier_contract_2025", "supplier_contract_2024", "salary_bands"];

export default function Archive({ count }: { count: number }) {
  const { geometry, matrices } = useMemo(() => {
    let seed = 11;
    const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
    const geometry = new THREE.PlaneGeometry(1, 1);
    const seeds = new Float32Array(count);
    const topics = new Float32Array(count);
    const matrices = new Float32Array(count * 16);
    const o = new THREE.Object3D();
    const c = new THREE.Vector3();
    for (let i = 0; i < count; i++) {
      const t = 0.01 + rnd() * 0.98;
      curve.getPointAt(t, c);
      const a = rnd() * Math.PI * 2;
      const r = 2.5 + Math.pow(rnd(), 1.4) * 7.5;
      o.position.set(c.x + Math.cos(a) * r, c.y + Math.sin(a) * r * 0.75, c.z + (rnd() - 0.5) * 3);
      o.lookAt(c);
      o.rotateX((rnd() - 0.5) * 0.5);
      o.rotateY((rnd() - 0.5) * 0.6);
      o.rotateZ((rnd() - 0.5) * 0.4);
      const w = 0.9 + rnd() * 1.1;
      o.scale.set(w, w * 1.3, 1);
      o.updateMatrix();
      o.matrix.toArray(matrices, i * 16);
      seeds[i] = rnd();
      topics[i] = Math.floor(rnd() * 7);
    }
    geometry.setAttribute("aSeed", new THREE.InstancedBufferAttribute(seeds, 1));
    geometry.setAttribute("aTopic", new THREE.InstancedBufferAttribute(topics, 1));
    return { geometry, matrices };
  }, [count]);

  const uniforms = useMemo(
    () => ({
      uTime: { value: 0 },
      uHotTopic: { value: -1 },
      uHot: { value: 0 },
      uLockA: { value: 1 },
      uLockB: { value: 1 },
    }),
    [],
  );
  const material = useMemo(() => new THREE.ShaderMaterial({ vertexShader: vertex, fragmentShader: fragment, uniforms, side: THREE.DoubleSide }), [uniforms]);

  const state = useMemo(() => ({ last: -1, hot: 0 }), []);
  useEffect(() => () => { geometry.dispose(); material.dispose(); }, [geometry, material]);

  useFrame((s, dtRaw) => {
    const dt = Math.min(dtRaw, 0.05);
    uniforms.uTime.value = s.clock.elapsedTime;
    uniforms.uLockA.value = damp(uniforms.uLockA.value, sx.persona === 0 ? 1 : 0, 3.5, dt);
    uniforms.uLockB.value = damp(uniforms.uLockB.value, sx.persona <= 1 ? 1 : 0, 3.5, dt);
    if (sx.topic !== state.last) {
      if (sx.topic >= 0) {
        uniforms.uHotTopic.value = sx.topic;
        state.hot = Math.min(state.hot, 0.25);
      }
      state.last = sx.topic;
    }
    state.hot = damp(state.hot, sx.topic >= 0 ? 1 : 0, 3.2, dt);
    uniforms.uHot.value = state.hot;
  });

  return (
    <instancedMesh
      args={[geometry, material, count]}
      frustumCulled={false}
      ref={(m) => {
        if (m) {
          (m.instanceMatrix.array as Float32Array).set(matrices);
          m.instanceMatrix.needsUpdate = true;
        }
      }}
    />
  );
}
