// GLSL for the hero scene. Kept as strings so the 3D chunk stays self-contained.

const noise = /* glsl */ `
float hash(vec3 p){ p = fract(p * 0.3183099 + .1); p *= 17.0; return fract(p.x * p.y * p.z * (p.x + p.y + p.z)); }
float vnoise(vec3 x){
  vec3 i = floor(x), f = fract(x); f = f * f * (3.0 - 2.0 * f);
  return mix(mix(mix(hash(i), hash(i + vec3(1,0,0)), f.x), mix(hash(i + vec3(0,1,0)), hash(i + vec3(1,1,0)), f.x), f.y),
             mix(mix(hash(i + vec3(0,0,1)), hash(i + vec3(1,0,1)), f.x), mix(hash(i + vec3(0,1,1)), hash(i + vec3(1,1,1)), f.x), f.y), f.z);
}
`;

/** Dark glossy "glass" body with amber rim light, an inner chest glow and a waist that dissolves to dust. */
export const bodyVertex = /* glsl */ `
varying vec3 vN; varying vec3 vW;
void main(){
  vec4 w = modelMatrix * vec4(position, 1.0);
  vW = w.xyz;
  vN = normalize(mat3(modelMatrix) * normal);
  gl_Position = projectionMatrix * viewMatrix * w;
}
`;

export const bodyFragment = /* glsl */ `
precision highp float;
uniform float uTime; uniform vec3 uCore; uniform float uWaist; uniform float uDissolve; uniform float uTint;
uniform vec3 uA; uniform vec3 uB; uniform vec3 uAmber; uniform vec3 uPersona;
varying vec3 vN; varying vec3 vW;
${noise}
void main(){
  vec3 N = normalize(vN);
  vec3 V = normalize(cameraPosition - vW);
  float ndv = max(dot(N, V), 0.0);
  float fres = pow(1.0 - ndv, 2.6);
  // studio key light from upper left, soft fill from the right
  float key  = smoothstep(-0.3, 0.95, dot(N, normalize(vec3(-0.55, 0.85, 0.6))));
  float fill = smoothstep(0.0, 1.0, dot(N, normalize(vec3(0.8, 0.2, 0.4))));
  vec3 col = mix(uA, uB, key * 0.55 + fill * 0.12 + fres * 0.5);
  // glossy highlight
  vec3 H = normalize(normalize(vec3(-0.55, 0.85, 0.6)) + V);
  col += vec3(0.75, 0.82, 1.0) * pow(max(dot(N, H), 0.0), 60.0) * 0.55;
  // glassy sheen: sky reflection plus a cool rim light from the left, like polished resin
  vec3 R = reflect(-V, N);
  col += vec3(0.5, 0.62, 1.0) * pow(smoothstep(-0.2, 1.0, R.y), 3.0) * 0.2;
  col += vec3(0.35, 0.5, 1.0) * pow(1.0 - ndv, 2.2) * smoothstep(0.0, 1.0, dot(N, normalize(vec3(-1.0, 0.25, 0.3)))) * 0.55;
  // amber back-light wrapping the silhouette (the halo behind the figure)
  float back = smoothstep(0.1, 1.0, dot(N, normalize(vec3(0.55, 0.35, -0.85))));
  col += uAmber * (pow(1.0 - ndv, 3.0) * 0.7 + back * 0.2);
  // inner glow: warm light "inside the chest", pulsing slowly
  float d = distance(vW, uCore);
  col += uAmber * exp(-d * 6.5) * (0.5 + 0.12 * sin(uTime * 1.5));
  col = mix(col, col * 0.55 + uPersona * 0.5, uTint * (0.25 + 0.5 * fres));
  // the waist and any hover-dissolve burn away into dust (particles take over)
  float waist = smoothstep(uWaist + 0.22, uWaist - 0.06, vW.y);
  float n = vnoise(vW * 9.0 + vec3(0.0, uTime * 0.35, 0.0));
  float cut = max(waist, uDissolve * 0.7);
  if (n < cut) discard;
  float edge = smoothstep(cut + 0.0, cut + 0.12, n);
  col += uAmber * (1.0 - edge) * 1.6 * step(0.001, cut);
  gl_FragColor = vec4(pow(max(col, 0.0), vec3(2.2)), 1.0);   // authored in display space; the composer re-encodes
}
`;

/** Points that live on the body surface, follow the limbs, and drift off as dust. */
export const particleVertex = /* glsl */ `
uniform mat4 uCur[12]; uniform mat4 uSm[12];
uniform float uTime; uniform float uPx; uniform float uAura; uniform float uDissolve; uniform float uWaist;
attribute float aLimb; attribute vec3 aRand; attribute vec3 aNormal;
varying float vA; varying float vHot;
void main(){
  int i = int(aLimb + 0.5);
  vec4 lp = vec4(position, 1.0);
  vec3 pc = (uCur[i] * lp).xyz;
  vec3 ps = (uSm[i] * lp).xyz;
  vec3 p = mix(pc, ps, aRand.x * 0.9);          // lagging copies read as motion smear
  vec3 n = normalize(mat3(uCur[i]) * aNormal);
  float waist = smoothstep(uWaist + 0.2, uWaist - 0.08, pc.y);
  float life = fract(aRand.y + uTime * 0.05 * (0.4 + aRand.z));
  float amt = uAura * aRand.z + uDissolve * aRand.x + waist * (0.55 + aRand.y * 0.8);
  p += n * amt * (0.05 + 0.4 * aRand.y);
  p += vec3(sin(uTime * 0.7 + aRand.x * 20.0), cos(uTime * 0.5 + aRand.y * 20.0), sin(uTime * 0.6 + aRand.z * 20.0)) * 0.022 * amt;
  p.y += waist * life * 0.45;
  vec4 mv = viewMatrix * vec4(p, 1.0);
  gl_Position = projectionMatrix * mv;
  gl_PointSize = uPx * (0.55 + 2.4 * amt) * (0.55 + aRand.z * 0.9) / -mv.z;
  float fade = 1.0 - life * 0.65 * step(0.02, amt);
  vA = clamp(0.28 + amt * 0.9, 0.0, 1.0) * fade;
  vHot = clamp(amt * 1.4, 0.0, 1.0);
}
`;

export const particleFragment = /* glsl */ `
precision highp float;
varying float vA; varying float vHot;
void main(){
  float d = length(gl_PointCoord - 0.5);
  float a = smoothstep(0.5, 0.0, d);
  vec3 col = mix(vec3(1.0, 0.82, 0.58), vec3(1.0, 0.52, 0.18), vHot);
  gl_FragColor = vec4(pow(col, vec3(2.2)), a * a * vA);
}
`;

/** Floating glass sheet: screenshot texture, rounded corners, soft edge light. */
export const sheetVertex = /* glsl */ `
varying vec2 vUv; varying vec3 vW;
void main(){ vUv = uv; vec4 w = modelMatrix * vec4(position, 1.0); vW = w.xyz; gl_Position = projectionMatrix * viewMatrix * w; }
`;

export const sheetFragment = /* glsl */ `
precision highp float;
uniform sampler2D uMap; uniform float uOpacity; uniform float uGlow; uniform float uAspect;
varying vec2 vUv; varying vec3 vW;
float rbox(vec2 p, vec2 b, float r){ vec2 q = abs(p) - b + r; return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r; }
void main(){
  vec2 p = (vUv - 0.5) * vec2(uAspect, 1.0);
  float d = rbox(p, vec2(uAspect * 0.5, 0.5), 0.045);
  float mask = 1.0 - smoothstep(-0.004, 0.004, d);
  if (mask < 0.01) discard;
  vec3 tex = texture2D(uMap, vUv).rgb;
  float edge = smoothstep(-0.03, 0.0, d);
  vec3 col = mix(tex, vec3(1.0), 0.06);                       // frosted
  col += vec3(1.0, 0.72, 0.45) * edge * (0.35 + uGlow);       // warm rim
  col *= 0.97 + 0.03 * sin(vUv.y * 600.0);                    // faint scanline
  gl_FragColor = vec4(col, mask * uOpacity);
}
`;

export const haloFragment = /* glsl */ `
precision highp float;
uniform float uTime; uniform float uStrength;
varying vec2 vUv;
${noise}
void main(){
  vec2 p = vUv - 0.5;
  float r = length(p * vec2(1.0, 1.0));
  float n = 0.5;
  float core = exp(-r * r * 15.0);
  float wide = exp(-r * r * 6.0) * 0.16;
  float a = (core * (0.85 + 0.3 * n) + wide) * uStrength * (0.92 + 0.08 * sin(uTime * 1.2));
  vec3 col = mix(vec3(1.0, 0.60, 0.28), vec3(1.0, 0.86, 0.64), core);
  gl_FragColor = vec4(col, clamp(a, 0.0, 1.0));
}
`;

export const backdropFragment = /* glsl */ `
precision highp float;
varying vec2 vUv;
void main(){
  vec3 top = vec3(0.957, 0.953, 0.949);
  vec3 mid = vec3(0.886, 0.890, 0.906);
  vec3 bot = vec3(0.780, 0.792, 0.830);
  vec3 c = mix(bot, mid, smoothstep(0.0, 0.55, vUv.y));
  c = mix(c, top, smoothstep(0.45, 1.0, vUv.y));
  float v = smoothstep(1.15, 0.35, length((vUv - 0.5) * vec2(1.25, 1.0)));
  c = mix(c * 0.93, c, v);
  gl_FragColor = vec4(c, 1.0);
}
`;
