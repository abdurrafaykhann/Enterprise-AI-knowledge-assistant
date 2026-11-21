import { useFrame, useThree } from "@react-three/fiber";
import { useTexture } from "@react-three/drei";
import { useMemo, useRef } from "react";
import * as THREE from "three";
import type { Stage } from "./stage";
import { backdropFragment, haloFragment, sheetFragment, sheetVertex } from "./shaders";

import answerUrl from "../assets/answer.webp";
import overviewUrl from "../assets/overview.webp";
import analyticsUrl from "../assets/analytics.webp";
import libraryUrl from "../assets/library.webp";
import notFoundUrl from "../assets/notfound.webp";

/** Full-screen gradient drawn in clip space, behind everything. */
export function Backdrop() {
  const mat = useMemo(
    () =>
      new THREE.ShaderMaterial({
        vertexShader: "varying vec2 vUv; void main(){ vUv = uv; gl_Position = vec4(position.xy * 2.0, 0.9999, 1.0); }",
        fragmentShader: backdropFragment.replace(
          "gl_FragColor = vec4(c, 1.0);",
          "gl_FragColor = vec4(pow(c, vec3(2.2)), 1.0);",
        ),
        depthTest: false,
        depthWrite: false,
      }),
    [],
  );
  return (
    <mesh renderOrder={-1000} frustumCulled={false} material={mat}>
      <planeGeometry args={[1, 1]} />
    </mesh>
  );
}

/** Warm glow behind the figure, like the halo in the reference. */
export function Halo({ x }: { x: number }) {
  const ref = useRef<THREE.ShaderMaterial>(null);
  const uniforms = useMemo(() => ({ uTime: { value: 0 }, uStrength: { value: 0.95 } }), []);
  const frag = useMemo(
    () => haloFragment.replace("gl_FragColor = vec4(col, clamp(a, 0.0, 1.0));", "gl_FragColor = vec4(pow(col, vec3(2.2)), clamp(a, 0.0, 1.0));"),
    [],
  );
  useFrame((s) => {
    uniforms.uTime.value = s.clock.elapsedTime;
  });
  return (
    <mesh position={[x - 0.15, 1.7, -1.3]} renderOrder={-10}>
      <planeGeometry args={[6, 6]} />
      <shaderMaterial
        ref={ref}
        uniforms={uniforms}
        vertexShader="varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }"
        fragmentShader={frag}
        transparent
        depthWrite={false}
        blending={THREE.AdditiveBlending}
      />
    </mesh>
  );
}

interface SheetSpec {
  url: string;
  pos: [number, number, number]; // relative to the figure's x
  rotY: number;
  rotZ: number;
  width: number;
  phase: number;
  opacity: number;
}

const SPECS: SheetSpec[] = [
  // Sheets orbit the figure but never sit in front of its head or torso (x offsets are from the figure).
  { url: answerUrl, pos: [1.0, 2.0, 0.35], rotY: -0.4, rotZ: 0.035, width: 0.8, phase: 0.2, opacity: 1 },
  { url: overviewUrl, pos: [1.3, 1.3, -0.2], rotY: -0.5, rotZ: -0.05, width: 0.7, phase: 1.7, opacity: 0.96 },
  { url: analyticsUrl, pos: [-0.1, 2.55, -1.0], rotY: 0.18, rotZ: 0.03, width: 0.66, phase: 2.9, opacity: 0.88 },
  { url: libraryUrl, pos: [1.95, 1.85, -0.95], rotY: -0.55, rotZ: 0.06, width: 0.6, phase: 5.3, opacity: 0.8 },
  { url: notFoundUrl, pos: [-0.95, 2.4, -1.3], rotY: 0.45, rotZ: -0.03, width: 0.55, phase: 4.1, opacity: 0.55 },
];

const shadowFragment = `
precision highp float;
varying vec2 vUv;
void main(){
  vec2 p = abs(vUv - 0.5) * 2.0;
  float d = max(p.x, p.y);
  float a = (1.0 - smoothstep(0.55, 1.0, d)) * 0.3;
  gl_FragColor = vec4(vec3(0.05, 0.08, 0.2), a);
}
`;
const shadowUniforms = {};

function Sheet({ spec, texture, figX, scroll, stage, index }: { spec: SheetSpec; texture: THREE.Texture; figX: number; scroll: { current: number }; stage: Stage; index: number }) {
  const lift = useRef(0);
  const group = useRef<THREE.Group>(null);
  const aspect = 1280 / 809;
  const uniforms = useMemo(
    () => ({ uMap: { value: texture }, uOpacity: { value: spec.opacity }, uGlow: { value: 0 }, uAspect: { value: aspect } }),
    [texture, spec.opacity, aspect],
  );
  useFrame((state, dt) => {
    const g = group.current;
    if (!g) return;
    const t = state.clock.elapsedTime + spec.phase;
    const depth = spec.pos[2];
    // gentle float + cursor parallax (nearer sheets move more)
    const attended = stage.active.current === index ? stage.engage.current : 0;
    lift.current += (attended - lift.current) * (1 - Math.exp(-dt * 4));
    const l = lift.current;
    g.position.set(
      figX + spec.pos[0] + Math.sin(t * 0.35) * 0.05 + state.pointer.x * 0.18 * (1 + depth) - l * 0.16,
      spec.pos[1] + Math.sin(t * 0.55) * 0.06 + state.pointer.y * 0.1 * (1 + depth) + scroll.current * 0.5 - l * 0.04,
      depth + l * 0.35,
    );
    g.rotation.set(Math.sin(t * 0.3) * 0.03, spec.rotY * (1 - 0.45 * l) + Math.sin(t * 0.4) * 0.04 + state.pointer.x * 0.12, spec.rotZ);
    g.scale.setScalar(spec.width * (1 + 0.1 * l));
    stage.sheets[index].copy(g.position);
    uniforms.uGlow.value += ((0.15 + 0.1 * Math.sin(t) + l * 1.1) - uniforms.uGlow.value) * (1 - Math.exp(-dt * 6));
  });
  return (
    <group ref={group} scale={spec.width}>
      <mesh position={[0.03, -0.07, -0.02]} scale={[1.18, 1.2, 1]}>
        <planeGeometry args={[aspect, 1]} />
        <shaderMaterial
          uniforms={shadowUniforms}
          vertexShader={sheetVertex}
          fragmentShader={shadowFragment}
          transparent
          depthWrite={false}
        />
      </mesh>
      <mesh>
        <planeGeometry args={[aspect, 1]} />
        <shaderMaterial
          uniforms={uniforms}
          vertexShader={sheetVertex}
          fragmentShader={sheetFragment}
          transparent
          depthWrite={false}
          side={THREE.DoubleSide}
        />
      </mesh>
    </group>
  );
}

export function Sheets({ figX, scroll, count, stage }: { figX: number; scroll: { current: number }; count: number; stage: Stage }) {
  const textures = useTexture(SPECS.map((s) => s.url)) as THREE.Texture[];
  const gl = useThree((s) => s.gl);
  textures.forEach((t) => {
    t.colorSpace = THREE.SRGBColorSpace;
    t.anisotropy = Math.min(8, gl.capabilities.getMaxAnisotropy());
  });
  return (
    <>
      {SPECS.slice(0, count).map((spec, i) => (
        <Sheet key={spec.url} spec={spec} texture={textures[i]} figX={figX} scroll={scroll} stage={stage} index={i} />
      ))}
    </>
  );
}
