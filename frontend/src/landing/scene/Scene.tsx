import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { PerformanceMonitor } from "@react-three/drei";
import { EffectComposer, Noise, SMAA } from "@react-three/postprocessing";
import { BlendFunction } from "postprocessing";
import { Suspense, useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import Beam from "./Beam";
import { createStage, type Stage } from "./stage";
import { Backdrop, Halo, Sheets } from "./Environment";
import Figure, { type Quality } from "./Figure";

export interface SceneProps {
  scroll: { current: number };
  dissolve?: { current: number };
  initialQuality: Quality;
  onReady: () => void;
}

/** Subtle camera parallax with the cursor and a slow dolly while scrolling. */
function CameraRig({ scroll }: { scroll: { current: number } }) {
  useFrame((state, dtRaw) => {
    const dt = Math.min(dtRaw, 0.05);
    const k = 1 - Math.exp(-dt * 2.4);
    const cam = state.camera;
    cam.position.x += (state.pointer.x * 0.22 - cam.position.x) * k;
    cam.position.y += (1.36 + state.pointer.y * 0.08 - cam.position.y) * k;
    cam.position.z += (4.6 + scroll.current * 0.9 - cam.position.z) * k;
    cam.lookAt(0, 1.32, 0);
  });
  return null;
}

function ReadySignal({ onReady }: { onReady: () => void }) {
  const done = useRef(false);
  useFrame((_, __) => {
    if (!done.current) {
      done.current = true;
      onReady();
    }
  });
  return null;
}

function World({ scroll, dissolve, quality, onReady }: { scroll: { current: number }; dissolve?: { current: number }; quality: Quality; onReady: () => void }) {
  const viewport = useThree((s) => s.viewport);
  const aspect = viewport.width / viewport.height;
  const narrow = aspect < 1.1;
  const count = narrow ? 3 : 5;
  const stage = useMemo<Stage>(() => createStage(count, [0, 1, 3].filter((i) => i < count)), [count]);
  const figX = narrow ? 0.62 : Math.min(1.0, 0.5 * aspect * 0.56);
  const scale = narrow ? 0.82 : 1.3;
  const yOff = narrow ? -0.08 : -0.22;
  return (
    <>
      <Backdrop />
      <Halo x={figX} />
      <Suspense fallback={null}>
        <Sheets figX={figX} scroll={scroll} count={count} stage={stage} />
        <ReadySignal onReady={onReady} />
      </Suspense>
      <Beam stage={stage} quality={quality} />
      <Figure stage={stage} x={figX} y={yOff} scale={scale} quality={quality} scroll={scroll} dissolve={dissolve} />
      <CameraRig scroll={scroll} />
    </>
  );
}

export default function Scene({ scroll, dissolve, initialQuality, onReady }: SceneProps) {
  const [quality, setQuality] = useState<Quality>(initialQuality);
  useEffect(() => setQuality(initialQuality), [initialQuality]);
  const dprMax = quality === "high" ? 1.5 : quality === "mid" ? 1.25 : 1;

  return (
    <Canvas
      dpr={[1, dprMax]}
      camera={{ position: [0, 1.36, 4.6], fov: 30, near: 0.1, far: 40 }}
      gl={{ antialias: false, powerPreference: "high-performance", alpha: false, stencil: false }}
      onCreated={({ gl }) => {
        gl.setClearColor(new THREE.Color("#e6e7ec"));
      }}
      style={{ position: "absolute", inset: 0 }}
    >
      <PerformanceMonitor
        onDecline={() => setQuality((q) => (q === "high" ? "mid" : "low"))}
        flipflops={2}
        onFallback={() => setQuality("low")}
      />
      <World scroll={scroll} dissolve={dissolve} quality={quality} onReady={onReady} />
      <EffectComposer multisampling={0} enableNormalPass={false}>
        {quality === "low" ? <></> : <SMAA />}
        <Noise blendFunction={BlendFunction.SOFT_LIGHT} opacity={0.07} />
      </EffectComposer>
    </Canvas>
  );
}
