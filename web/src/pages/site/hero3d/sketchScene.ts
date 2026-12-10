// A 3D car drawn as a pencil sketch, in two passes:
// 1. the model renders its surface normals and a light tone (albedo × light) into a texture;
// 2. a full-screen pass draws ink from that texture: outlines where normals or depth jump, and
//    hatching whose layers appear as the tone darkens. Lines wobble like a hand-held pencil, the ink
//    takes the sheet's colour, and everything else stays transparent over the paper.
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { MeshoptDecoder } from "three/examples/jsm/libs/meshopt_decoder.module.js";
import type { CarConfig } from "./car";

export interface AnchorOnScreen {
  n: number;
  /** The balloon's offset from the anchor, in drawing units. */
  ball: [number, number];
  /** Position in the host box, 0..1 from the top left. */
  x: number;
  y: number;
  /** 1 when the anchor's face looks at the viewer, 0 when it is turned away. */
  visible: number;
}

export interface SketchScene {
  dispose(): void;
}

interface Options {
  car: CarConfig;
  reduce: boolean;
  onAnchors?: (anchors: AnchorOnScreen[]) => void;
  onFirstFrame?: () => void;
  onFailure?: () => void;
}

const GEO_VERT = /* glsl */ `
varying vec3 vNormalV;
void main() {
  vNormalV = normalize(normalMatrix * normal);
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}`;

const GEO_FRAG = /* glsl */ `
uniform vec3 uLight;
uniform float uAlbedo;
varying vec3 vNormalV;
void main() {
  vec3 n = normalize(vNormalV);
  if (!gl_FrontFacing) n = -n;
  float diff = max(dot(n, uLight), 0.0);
  float tone = uAlbedo * (0.42 + 0.58 * diff);
  gl_FragColor = vec4(n * 0.5 + 0.5, clamp(tone, 0.0, 1.0));
}`;

const POST_VERT = /* glsl */ `
varying vec2 vUv;
void main() {
  vUv = uv;
  gl_Position = vec4(position.xy, 0.0, 1.0);
}`;

const POST_FRAG = /* glsl */ `
#include <packing>
uniform sampler2D tND;
uniform sampler2D tDepth;
uniform vec2 uRes;
uniform float uDpr;
uniform float uScale; // line weight and hatch spacing follow the drawing's size (1 at 700 CSS px wide)
uniform vec3 uInk;
uniform float uNear;
uniform float uFar;
uniform float uFade;
uniform float uDepthGain; // keeps depth edges the same whatever the lens
varying vec2 vUv;

float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float noise(vec2 p) {
  vec2 i = floor(p), f = fract(p);
  vec2 u = f * f * (3.0 - 2.0 * f);
  return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), u.x), mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), u.x), u.y);
}
vec3 N(vec2 uv) { return texture2D(tND, uv).xyz * 2.0 - 1.0; }
float Z(vec2 uv) { return -perspectiveDepthToViewZ(texture2D(tDepth, uv).x, uNear, uFar); }

// One layer of hatching: lines across direction dir, every sp CSS px, shown where tone < thr.
float layer(vec2 p, vec2 dir, float sp, float tone, float thr, float seed) {
  float x = dot(p, dir);
  float along = dot(p, vec2(-dir.y, dir.x));
  x += (noise(vec2(along * 0.035, seed)) - 0.5) * sp * 0.7; // strokes waver
  float f = fract(x / sp);
  float d = min(f, 1.0 - f) * sp;
  float line = 1.0 - smoothstep(0.25, 0.95, d);
  float broken = smoothstep(0.18, 0.42, noise(vec2(along * 0.06, floor(x / sp) * 3.1 + seed))); // lifts of the pencil
  float amount = 1.0 - smoothstep(thr - 0.16, thr, tone);
  return line * broken * amount;
}

void main() {
  vec2 px = 1.0 / uRes;
  vec2 cssFrag = gl_FragCoord.xy / (uDpr * uScale);
  // Hand wobble: every lookup is displaced by a slow noise field, so straight edges waver.
  vec2 w = vec2(noise(cssFrag / 34.0), noise(cssFrag / 34.0 + 17.0)) - 0.5;
  vec2 uv = vUv + w * 2.4 * px * uDpr * uScale;

  vec2 o = px * max(1.05 * uDpr * uScale, 1.0);
  float dC = texture2D(tDepth, uv).x;
  bool bg = dC >= 0.99999;

  // Outlines: Roberts cross on normals and on depth relative to distance.
  vec3 n1 = N(uv + o), n2 = N(uv - o), n3 = N(uv + vec2(-o.x, o.y)), n4 = N(uv + vec2(o.x, -o.y));
  float nEdge = length(n1 - n2) + length(n3 - n4);
  float z1 = Z(uv + o), z2 = Z(uv - o), z3 = Z(uv + vec2(-o.x, o.y)), z4 = Z(uv + vec2(o.x, -o.y));
  float zc = max(min(min(z1, z2), min(z3, z4)), 1e-3);
  float dEdge = (abs(z1 - z2) + abs(z3 - z4)) / zc * uDepthGain;
  float edge = max(smoothstep(0.55, 1.1, nEdge), smoothstep(0.035, 0.09, dEdge));
  edge *= 0.72 + 0.28 * noise(cssFrag * 0.45); // graphite grain along the line

  // Hatching from the tone the model wrote.
  float tone = texture2D(tND, uv).a;
  float h = 0.0;
  if (!bg) {
    h = max(h, layer(cssFrag, normalize(vec2(1.0, 1.0)), 5.5, tone, 0.66, 1.0));
    h = max(h, layer(cssFrag, normalize(vec2(1.0, -0.8)), 5.5, tone, 0.5, 7.0));
    h = max(h, layer(cssFrag, normalize(vec2(0.25, 1.0)), 4.5, tone, 0.38, 13.0));
  }

  float grain = 0.82 + 0.18 * hash(floor(gl_FragCoord.xy));
  float a = clamp(edge * 0.95 + h * 0.42, 0.0, 1.0) * grain * uFade;
  gl_FragColor = vec4(uInk * a, a);
}`;

/** Light body, darker glass, dark tyres and trim: the tones a designer's sketch uses. */
function albedoOf(material: THREE.Material): number {
  const m = material as THREE.MeshStandardMaterial;
  const name = `${m.name ?? ""}`.toLowerCase();
  if (/glass|window|windscreen|windshield/.test(name) || (m.transparent && m.opacity < 0.9)) return 0.42;
  if (/tyre|tire|rubber/.test(name)) return 0.28;
  const c = m.color ?? new THREE.Color(1, 1, 1);
  const lum = 0.299 * c.r + 0.587 * c.g + 0.114 * c.b;
  if (lum < 0.06) return 0.3;
  return 0.94;
}

function cssColor(value: string, fallback: string): THREE.Color {
  const ctx = document.createElement("canvas").getContext("2d");
  if (!ctx) return new THREE.Color(fallback);
  ctx.fillStyle = fallback;
  ctx.fillStyle = value.trim() || fallback;
  // Kept in sRGB: the shader writes it straight to the canvas, so it matches the page's ink.
  return new THREE.Color().setStyle(ctx.fillStyle as string, THREE.LinearSRGBColorSpace);
}

export async function createSketchScene(host: HTMLElement, opts: Options): Promise<SketchScene> {
  const { car } = opts;
  let dirty = true;
  const canvas = document.createElement("canvas");
  const context = canvas.getContext("webgl2", { antialias: false, alpha: true, premultipliedAlpha: true });
  if (!context) throw new Error("WebGL 2 is unavailable.");

  const renderer = new THREE.WebGLRenderer({ canvas, context });
  let shaderFailed = false;
  renderer.debug.onShaderError = () => { shaderFailed = true; };
  renderer.setClearColor(0x000000, 0);
  renderer.outputColorSpace = THREE.LinearSRGBColorSpace; // the ink colour is written as given
  canvas.className = "hsheet-3d-canvas";
  host.appendChild(canvas);

  const loader = new GLTFLoader();
  loader.setMeshoptDecoder(MeshoptDecoder);
  let gltf;
  try {
    gltf = await loader.loadAsync(car.url);
  } catch (e) {
    renderer.dispose();
    canvas.remove();
    throw e;
  }

  // --- the car, normalised: front along +X, standing on y = 0, centred, length 4 units
  const model = gltf.scene;
  // Lay the car's length along X whatever axis the model was built on; yawOffset then only flips it.
  model.updateMatrixWorld(true);
  const raw = new THREE.Box3().setFromObject(model).getSize(new THREE.Vector3());
  model.rotation.y = (raw.z > raw.x ? Math.PI / 2 : 0) + car.yawOffset;
  model.updateMatrixWorld(true);
  const box = new THREE.Box3().setFromObject(model);
  const size = box.getSize(new THREE.Vector3());
  const centre = box.getCenter(new THREE.Vector3());
  const scale = 4 / Math.max(size.x, size.z);
  const pivot = new THREE.Group();
  const inner = new THREE.Group();
  inner.add(model);
  inner.scale.setScalar(scale);
  inner.position.set(-centre.x * scale, -box.min.y * scale, -centre.z * scale);
  pivot.add(inner);
  const half = new THREE.Vector3(size.x / 2, size.y, size.z / 2).multiplyScalar(scale);

  const light = new THREE.Vector3(-0.45, 0.75, 0.5).normalize();
  const materials: THREE.ShaderMaterial[] = [];
  const cache = new Map<THREE.Material, THREE.ShaderMaterial>();
  const sketchOf = (m: THREE.Material) => {
    let s = cache.get(m);
    if (!s) {
      s = new THREE.ShaderMaterial({
        vertexShader: GEO_VERT,
        fragmentShader: GEO_FRAG,
        uniforms: { uLight: { value: light }, uAlbedo: { value: albedoOf(m) } },
        side: THREE.DoubleSide,
        blending: THREE.NoBlending,
      });
      cache.set(m, s);
      materials.push(s);
    }
    return s;
  };
  model.traverse((o) => {
    const mesh = o as THREE.Mesh;
    if (!mesh.isMesh) return;
    mesh.material = Array.isArray(mesh.material) ? mesh.material.map(sketchOf) : sketchOf(mesh.material);
  });

  const scene = new THREE.Scene();
  scene.add(pivot);
  const camera = new THREE.PerspectiveCamera(car.fov, 1, 0.1, 100);

  // --- pass targets and the full-screen ink pass
  const target = new THREE.WebGLRenderTarget(1, 1, { depthBuffer: true });
  target.depthTexture = new THREE.DepthTexture(1, 1);
  const post = new THREE.ShaderMaterial({
    vertexShader: POST_VERT,
    fragmentShader: POST_FRAG,
    uniforms: {
      tND: { value: target.texture },
      tDepth: { value: target.depthTexture },
      uRes: { value: new THREE.Vector2(1, 1) },
      uDpr: { value: 1 },
      uScale: { value: 1 },
      uInk: { value: new THREE.Color() },
      uNear: { value: camera.near },
      uFar: { value: camera.far },
      uFade: { value: 0 },
      uDepthGain: { value: 1 },
    },
    transparent: true,
    depthTest: false,
    depthWrite: false,
  });
  const quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), post);
  const postScene = new THREE.Scene();
  postScene.add(quad);
  const postCam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);

  const readInk = () => {
    const v = getComputedStyle(host).getPropertyValue("--sheet-ink");
    (post.uniforms.uInk.value as THREE.Color).copy(cssColor(v, "#1d1a14"));
    dirty = true;
  };

  // --- sizing: the car fits the box at any turn, so dragging never crops it
  const fit = () => {
    const w = Math.max(1, host.clientWidth);
    const h = Math.max(1, host.clientHeight);
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    renderer.setPixelRatio(dpr);
    renderer.setSize(w, h, false);
    target.setSize(Math.round(w * dpr), Math.round(h * dpr));
    post.uniforms.uRes.value.set(Math.round(w * dpr), Math.round(h * dpr));
    post.uniforms.uDpr.value = dpr;
    post.uniforms.uScale.value = THREE.MathUtils.clamp(w / 700, 0.5, 1.15);
    camera.aspect = w / h;
    const reach = Math.hypot(half.x, half.z);
    const t = Math.tan(THREE.MathUtils.degToRad(camera.fov) / 2);
    const dist = Math.max(reach / (t * camera.aspect), (half.y * 0.62) / t) + half.z;
    camera.near = dist - reach * 1.5;
    camera.far = dist + reach * 1.5;
    post.uniforms.uNear.value = camera.near;
    post.uniforms.uFar.value = camera.far;
    post.uniforms.uDepthGain.value = dist / 6.6;
    camera.position.set(0, half.y * car.eye, dist);
    camera.lookAt(0, half.y * 0.5, 0);
    camera.updateProjectionMatrix();
    dirty = true;
  };

  // --- motion: a turntable, so the wheels stay level. Idle sway around the resting view; drag to
  // turn; ease back after a pause
  let yaw = car.restYaw;
  let dragging = false;
  let lastX = 0;
  let releasedAt = -Infinity;
  let offsetYaw = 0; // the user's turn, decays back to 0
  const onDown = (e: PointerEvent) => {
    dragging = true;
    lastX = e.clientX;
    canvas.setPointerCapture(e.pointerId);
  };
  const onMove = (e: PointerEvent) => {
    if (!dragging) return;
    offsetYaw += (e.clientX - lastX) * 0.008;
    lastX = e.clientX;
    dirty = true;
  };
  const onUp = (e: PointerEvent) => {
    dragging = false;
    releasedAt = performance.now();
    if (canvas.hasPointerCapture(e.pointerId)) canvas.releasePointerCapture(e.pointerId);
  };
  canvas.addEventListener("pointerdown", onDown);
  canvas.addEventListener("pointermove", onMove);
  canvas.addEventListener("pointerup", onUp);
  canvas.addEventListener("pointercancel", onUp);

  // --- anchors for the drawing notes: each is dropped onto the body itself, because the car's box is
  // wider than its doors (mirrors, arches) and a point on the box would float beside the part
  pivot.updateMatrixWorld(true);
  const ray = new THREE.Raycaster();
  const anchorPoints = car.anchors.map((a) => {
    const onBox = new THREE.Vector3(a.at[0] * half.x, a.at[1] * half.y, a.at[2] * half.z);
    const out = new THREE.Vector3(...a.face);
    ray.set(onBox.clone().addScaledVector(out, 1), out.clone().negate());
    return ray.intersectObject(model, true)[0]?.point ?? onBox;
  });
  const anchorWorld = new THREE.Vector3();
  const anchorNormal = new THREE.Vector3();
  const toCam = new THREE.Vector3();
  const anchorsOnScreen = (): AnchorOnScreen[] =>
    car.anchors.map((a, i) => {
      anchorWorld.copy(anchorPoints[i]).applyMatrix4(pivot.matrixWorld);
      anchorNormal.set(...a.face).transformDirection(pivot.matrixWorld);
      toCam.copy(camera.position).sub(anchorWorld).normalize();
      const facing = anchorNormal.dot(toCam);
      const p = anchorWorld.clone().project(camera);
      return { n: a.n, ball: a.ball, x: (p.x + 1) / 2, y: (1 - p.y) / 2, visible: THREE.MathUtils.smoothstep(facing, 0.02, 0.28) };
    });

  // --- loop: renders only while visible and something changes
  let raf = 0;
  let visible = true;
  let started = 0;
  let firstFrame = false;
  const t0 = performance.now();
  const frame = (now: number) => {
    raf = 0;
    if (!visible || document.hidden) return;
    const t = (now - t0) / 1000;
    if (!opts.reduce && !dragging) {
      const idle = now - releasedAt > 2500;
      if (idle) {
        offsetYaw *= 0.94;
      }
      yaw = car.restYaw + Math.sin((t / car.swayPeriod) * Math.PI * 2) * car.sway;
      dirty = true;
    } else if (opts.reduce && !dragging && now - releasedAt > 2500 && Math.abs(offsetYaw) > 1e-3) {
      offsetYaw *= 0.9;
      dirty = true;
    }
    if (!started) started = now;
    const fade = opts.reduce ? 1 : Math.min(1, (now - started) / 700);
    if (fade < 1) dirty = true;
    post.uniforms.uFade.value = fade;
    if (dirty) {
      pivot.rotation.y = yaw + offsetYaw;
      pivot.updateMatrixWorld(true);
      renderer.setRenderTarget(target);
      renderer.setClearColor(0x000000, 1);
      renderer.clear();
      renderer.render(scene, camera);
      renderer.setRenderTarget(null);
      renderer.setClearColor(0x000000, 0);
      renderer.clear();
      renderer.render(postScene, postCam);
      if (shaderFailed || context.isContextLost()) {
        opts.onFailure?.();
        return;
      }
      opts.onAnchors?.(anchorsOnScreen());
      dirty = false;
      if (!firstFrame) {
        firstFrame = true;
        opts.onFirstFrame?.();
      }
    }
    if (!opts.reduce || dragging || fade < 1 || Math.abs(offsetYaw) > 1e-3) raf = requestAnimationFrame(frame);
  };
  const kick = () => {
    dirty = true;
    if (!raf) raf = requestAnimationFrame(frame);
  };
  canvas.addEventListener("pointerdown", kick);
  canvas.addEventListener("pointermove", () => dragging && kick());

  const ro = new ResizeObserver(() => {
    fit();
    kick();
  });
  ro.observe(host);
  const io = new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    if (visible) kick();
  });
  io.observe(host);
  const onContextLoss = () => opts.onFailure?.();
  canvas.addEventListener("webglcontextlost", onContextLoss);
  const onVisibility = () => !document.hidden && kick();
  document.addEventListener("visibilitychange", onVisibility);
  const mo = new MutationObserver(() => {
    readInk();
    kick();
  });
  mo.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });

  readInk();
  fit();
  kick();

  return {
    dispose() {
      cancelAnimationFrame(raf);
      canvas.removeEventListener("webglcontextlost", onContextLoss);
      ro.disconnect();
      io.disconnect();
      mo.disconnect();
      document.removeEventListener("visibilitychange", onVisibility);
      materials.forEach((m) => m.dispose());
      post.dispose();
      quad.geometry.dispose();
      target.dispose();
      model.traverse((o) => (o as THREE.Mesh).geometry?.dispose());
      renderer.dispose();
      canvas.remove();
    },
  };
}
