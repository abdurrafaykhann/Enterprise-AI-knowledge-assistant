import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo } from "react";
import * as THREE from "three";
import { damp, sx } from "./store";

const simVert = "varying vec2 vUv; void main(){ vUv = uv; gl_Position = vec4(position.xy * 2.0, 0.0, 1.0); }";

const simFrag = /* glsl */ `
precision highp float;
uniform sampler2D uPrev; uniform vec2 uMouse; uniform vec2 uVel; uniform float uTime; uniform float uAspect; uniform float uSplat; uniform float uHue;
varying vec2 vUv;
vec2 h2(vec2 p){ p = vec2(dot(p, vec2(127.1, 311.7)), dot(p, vec2(269.5, 183.3))); return -1.0 + 2.0 * fract(sin(p) * 43758.5453); }
float noise(vec2 p){ vec2 i = floor(p); vec2 f = fract(p); vec2 u = f * f * (3.0 - 2.0 * f);
  return mix(mix(dot(h2(i), f), dot(h2(i + vec2(1.0, 0.0)), f - vec2(1.0, 0.0)), u.x), mix(dot(h2(i + vec2(0.0, 1.0)), f - vec2(0.0, 1.0)), dot(h2(i + 1.0), f - 1.0), u.x), u.y); }
vec2 curl(vec2 p){ float e = 0.02; float a = noise(p + vec2(0.0, e)) - noise(p - vec2(0.0, e)); float b = noise(p + vec2(e, 0.0)) - noise(p - vec2(e, 0.0)); return vec2(a, -b) / (2.0 * e); }
void main(){
  vec2 uv = vUv;
  vec2 flow = curl(uv * vec2(uAspect, 1.0) * 2.4 + uTime * 0.05) * 0.0011;
  vec2 m = (uv - uMouse) * vec2(uAspect, 1.0);
  float g = exp(-dot(m, m) * 110.0);
  flow += uVel * g * 0.9;
  vec3 c = texture2D(uPrev, uv - flow).rgb * 0.983;
  vec3 col = mix(vec3(1.0, 0.46, 0.1), vec3(0.3, 0.42, 1.0), uHue);
  c += col * g * uSplat * 0.2;
  gl_FragColor = vec4(c, 1.0);
}`;

const showFrag = /* glsl */ `
precision highp float;
uniform sampler2D uTex; uniform float uIntensity; uniform float uTime;
varying vec2 vUv;
void main(){
  vec3 dye = texture2D(uTex, vUv).rgb;
  vec3 ink = 1.0 - exp(-dye * 1.7);
  vec2 q = vUv - vec2(0.5, 0.42);
  float glow = exp(-dot(q * vec2(1.1, 1.6), q * vec2(1.1, 1.6)) * 5.0);
  vec3 bg = vec3(0.016, 0.02, 0.042) + vec3(0.08, 0.045, 0.02) * glow * 0.7 + vec3(0.02, 0.03, 0.08) * (1.0 - vUv.y) * 0.5;
  vec3 col = bg + ink * uIntensity;
  gl_FragColor = vec4(pow(col, vec3(2.2)), 1.0);
}`;

/** Cheap GPU "ink in water": a feedback texture advected by curl noise and the cursor's motion. */
export default function Fluid({ res }: { res: number }) {
  const gl = useThree((s) => s.gl);
  const size = useThree((s) => s.size);
  const aspect = size.width / Math.max(size.height, 1);

  const sim = useMemo(() => {
    const w = Math.round(res * 1.78);
    const mk = () =>
      new THREE.WebGLRenderTarget(w, res, { type: THREE.HalfFloatType, minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter, depthBuffer: false });
    const rt = [mk(), mk()];
    const material = new THREE.ShaderMaterial({
      vertexShader: simVert,
      fragmentShader: simFrag,
      uniforms: {
        uPrev: { value: rt[0].texture },
        uMouse: { value: new THREE.Vector2(0.5, 0.5) },
        uVel: { value: new THREE.Vector2() },
        uTime: { value: 0 },
        uAspect: { value: 1.78 },
        uSplat: { value: 0 },
        uHue: { value: 0 },
      },
    });
    const scene = new THREE.Scene();
    scene.add(new THREE.Mesh(new THREE.PlaneGeometry(1, 1), material));
    const cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
    return { rt, material, scene, cam, i: 0, last: new THREE.Vector2(0.5, 0.5), vel: new THREE.Vector2(), hue: 0 };
  }, [res]);

  const show = useMemo(
    () =>
      new THREE.ShaderMaterial({
        vertexShader: simVert,
        fragmentShader: showFrag,
        uniforms: { uTex: { value: sim.rt[0].texture }, uIntensity: { value: 1 }, uTime: { value: 0 } },
        depthTest: false,
        depthWrite: false,
      }),
    [sim],
  );

  useEffect(
    () => () => {
      sim.rt.forEach((r) => r.dispose());
      sim.material.dispose();
      show.dispose();
    },
    [sim, show],
  );

  useFrame((s, dtRaw) => {
    const dt = Math.min(dtRaw, 0.05);
    const u = sim.material.uniforms;
    u.uTime.value = s.clock.elapsedTime;
    u.uAspect.value = aspect;
    // cursor velocity (uv per frame), smoothed
    const dx = sx.mx - sim.last.x;
    const dy = sx.my - sim.last.y;
    sim.last.set(sx.mx, sx.my);
    sim.vel.x = damp(sim.vel.x, dx, 14, dt);
    sim.vel.y = damp(sim.vel.y, dy, 14, dt);
    const speed = Math.hypot(sim.vel.x, sim.vel.y);
    u.uMouse.value.set(sx.mx, sx.my);
    u.uVel.value.copy(sim.vel);
    u.uSplat.value = Math.min(speed * 90, 1.6) + 0.04;
    sim.hue = damp(sim.hue, 0.5 + 0.5 * Math.sin(s.clock.elapsedTime * 0.3 + sx.mx * 3), 1, dt);
    u.uHue.value = sim.hue;

    const read = sim.rt[sim.i];
    const write = sim.rt[1 - sim.i];
    u.uPrev.value = read.texture;
    const prev = gl.getRenderTarget();
    gl.setRenderTarget(write);
    gl.render(sim.scene, sim.cam);
    gl.setRenderTarget(prev);
    sim.i = 1 - sim.i;
    show.uniforms.uTex.value = write.texture;
    show.uniforms.uIntensity.value = 0.25 + 0.75 * (1 - Math.min(sx.p / 0.22, 1));
    show.uniforms.uTime.value = s.clock.elapsedTime;
  }, -1);

  return (
    <mesh renderOrder={-100} frustumCulled={false} material={show}>
      <planeGeometry args={[1, 1]} />
    </mesh>
  );
}
