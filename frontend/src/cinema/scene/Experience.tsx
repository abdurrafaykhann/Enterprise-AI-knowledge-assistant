import { Canvas, useFrame } from "@react-three/fiber";
import { Bloom, ChromaticAberration, EffectComposer, Noise } from "@react-three/postprocessing";
import { BlendFunction } from "postprocessing";
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import Archive from "./Archive";
import Fluid from "./Fluid";
import { curve } from "./path";
import { damp, sx } from "./store";

export type Quality = "high" | "mid" | "low";

const _a = new THREE.Vector3();
const _b = new THREE.Vector3();

function CameraRig() {
  const p = useRef(0);
  useFrame((state, dtRaw) => {
    const dt = Math.min(dtRaw, 0.05);
    p.current = damp(p.current, sx.p, 2.4, dt);
    const t = p.current * 0.93;
    curve.getPointAt(t, _a);
    curve.getPointAt(Math.min(t + 0.018, 1), _b);
    const cam = state.camera;
    cam.position.set(_a.x + sx.px * 0.45, _a.y + sx.py * 0.25, _a.z);
    cam.lookAt(_b.x + sx.px * 0.6, _b.y + sx.py * 0.35, _b.z);
    cam.rotateZ(-sx.px * 0.04 + sx.v * 0.05);
  });
  return null;
}

/** Amber motes drifting down the corridor, like queries travelling through the archive. */
function Stream({ count }: { count: number }) {
  const { geo, seeds, mat, pos } = useMemo(() => {
    const geo = new THREE.BufferGeometry();
    const pos = new Float32Array(count * 3);
    const seeds = new Float32Array(count * 3);
    for (let i = 0; i < count * 3; i++) seeds[i] = Math.random();
    geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    const mat = new THREE.ShaderMaterial({
      uniforms: { uPx: { value: 1 } },
      vertexShader: `uniform float uPx; void main(){ vec4 mv = modelViewMatrix * vec4(position,1.); gl_Position = projectionMatrix * mv; gl_PointSize = uPx * 22.0 / -mv.z; }`,
      fragmentShader: `precision highp float; void main(){ vec2 c = gl_PointCoord - .5; float d = length(c); if(d>.5) discard; float a = smoothstep(.5,.0,d); gl_FragColor = vec4(pow(vec3(1.,.6,.22) * (0.6 + a * 2.0), vec3(2.2)), a * .9); }`,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    });
    return { geo, seeds, mat, pos };
  }, [count]);
  useEffect(() => () => { geo.dispose(); mat.dispose(); }, [geo, mat]);

  useFrame((state) => {
    const t = state.clock.elapsedTime;
    mat.uniforms.uPx.value = (state.size.height * state.viewport.dpr) / 900;
    for (let i = 0; i < count; i++) {
      const u = (seeds[i * 3] + t * (0.004 + seeds[i * 3 + 1] * 0.004)) % 1;
      curve.getPointAt(u, _a);
      const ang = seeds[i * 3 + 2] * 6.283 + t * 0.3 + u * 40;
      const r = 0.5 + seeds[i * 3 + 1] * 1.6;
      pos[i * 3] = _a.x + Math.cos(ang) * r;
      pos[i * 3 + 1] = _a.y + Math.sin(ang) * r * 0.7;
      pos[i * 3 + 2] = _a.z;
    }
    (geo.attributes.position as THREE.BufferAttribute).needsUpdate = true;
  });
  return <points geometry={geo} material={mat} frustumCulled={false} />;
}

/** The approval gate: a glowing ring across the corridor that opens when the demo says "Approve". */
function Gate() {
  const group = useRef<THREE.Group>(null);
  const memb = useRef<THREE.Mesh>(null);
  const open = useRef(0);
  const place = useMemo(() => {
    const t = 0.7;
    const p = curve.getPointAt(t);
    const tan = curve.getTangentAt(t);
    const q = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 0, 1), tan);
    return { p, q };
  }, []);
  useFrame((state, dtRaw) => {
    const dt = Math.min(dtRaw, 0.05);
    open.current = damp(open.current, sx.gate, 2.2, dt);
    const g = group.current!;
    g.rotation.z = state.clock.elapsedTime * 0.15 + open.current * 2.4;
    g.scale.setScalar(1 + open.current * 0.9);
    const m = memb.current!.material as THREE.MeshBasicMaterial;
    m.opacity = (1 - open.current) * (0.16 + Math.sin(state.clock.elapsedTime * 2.0) * 0.04);
  });
  return (
    <group position={place.p} quaternion={place.q}>
      <group ref={group}>
        <mesh>
          <torusGeometry args={[2.1, 0.035, 12, 120]} />
          <meshBasicMaterial color={new THREE.Color(1.6, 0.9, 0.35)} toneMapped={false} />
        </mesh>
        <mesh scale={1.14}>
          <torusGeometry args={[2.1, 0.012, 8, 120]} />
          <meshBasicMaterial color={new THREE.Color(0.6, 0.75, 1.6)} toneMapped={false} />
        </mesh>
        <mesh ref={memb}>
          <circleGeometry args={[2.1, 64]} />
          <meshBasicMaterial color={new THREE.Color(1.0, 0.55, 0.2)} transparent opacity={0.16} depthWrite={false} side={THREE.DoubleSide} />
        </mesh>
      </group>
    </group>
  );
}

function Ready({ onReady }: { onReady: () => void }) {
  const n = useRef(0);
  useFrame(() => {
    if (n.current < 4 && ++n.current === 4) onReady();
  });
  return null;
}

function Effects({ quality }: { quality: Quality }) {
  const offset = useMemo(() => new THREE.Vector2(0, 0), []);
  useFrame(() => {
    const o = Math.min(Math.abs(sx.v) * 0.004, 0.006);
    offset.set(o, o * 0.6);
  });
  if (quality === "low") return <></>;
  return (
    <EffectComposer multisampling={0} enableNormalPass={false}>
      <Bloom mipmapBlur intensity={0.85} luminanceThreshold={0.62} luminanceSmoothing={0.25} />
      <ChromaticAberration offset={offset} radialModulation={false} modulationOffset={0} />
      <Noise blendFunction={BlendFunction.SOFT_LIGHT} opacity={0.06} />
    </EffectComposer>
  );
}

export default function Experience({ quality, onReady }: { quality: Quality; onReady: () => void }) {
  const cards = quality === "high" ? 900 : quality === "mid" ? 520 : 260;
  return (
    <Canvas
      dpr={[1, quality === "high" ? 1.5 : 1.25]}
      camera={{ position: [0, 0.3, 7], fov: 46, near: 0.1, far: 130 }}
      gl={{ antialias: quality !== "low", powerPreference: "high-performance", alpha: false, stencil: false }}
      style={{ position: "fixed", inset: 0 }}
      onCreated={({ gl }) => gl.setClearColor(new THREE.Color("#05060b"))}
    >
      <Fluid res={quality === "high" ? 256 : quality === "mid" ? 192 : 128} />
      <Archive count={cards} />
      <Stream count={quality === "low" ? 120 : 320} />
      <Gate />
      <CameraRig />
      <Effects quality={quality} />
      <Ready onReady={onReady} />
    </Canvas>
  );
}
