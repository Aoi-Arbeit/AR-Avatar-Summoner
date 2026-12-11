/**
 * Semi-realistic style ("real"): physical materials for the first, realistic part set.
 * The anime/chibi style uses toonStyle.ts.
 *
 * Realism pass ("A"): less CG shine (higher roughness, lower specular / sheen) and a less uniform skin —
 * pores (tiled detail normal), blotchy tone variation, and painted colour zones (redness on cheeks / nose /
 * ears / chin, cooler under-eyes) placed in the face's rest-pose space. All knobs are in REAL_SKIN.
 */
import * as THREE from 'three';

const HIDDEN = new THREE.MeshBasicMaterial({ visible: false });

export const REAL_SKIN = {
  roughness: 1.25,      // × baked roughness map (avg 0.54 → ~0.68)
  specular: 0.33,
  sheen: 0.2,
  poreStrength: 0.8,    // detail normal strength
  poreRepeat: { face: 5, body: 14 },   // detail tiles per UV unit (face UVs are ~3× denser than body UVs)
  mottle: 0.1,          // ± brightness of the blotchy variation
  albedoContrast: 0.6,  // extra power on the albedo map (strengthens lips / existing tone)
  zones: 1.0,           // strength of the painted colour zones
};
const CLOTH = { normalBoost: 1.7, roughnessAdd: 0.08 };

/**
 * Hair: matte (the long hair looked plastic-glossy) + motion in three segments along each strand:
 *  - root: the whole strand swings about its root (lever: the root point stays on the scalp, the rest
 *    turns with it) — this is what makes the hair visibly change angle
 *  - middle: bends smoothly (quadratic ramp) and lags a little → supple curve, not a straight line
 *  - tip: lags most and overshoots → moves the most (e.g. flies up / down on a jump)
 * Each segment is a damped spring driven by the head's velocity. Turning the head (or the character)
 * swings the strands around the head too. Strands rise a little as they swing out, so they keep length.
 */
export const REAL_HAIR = {
  roughness: 0.88,
  specular: 0.14,
  env: 0.3,             // × envIntensity
  breeze: 0.06,         // idle swing angle of whole strands (rad), slow
  vertical: 0.3,        // vertical response of root/mid/tip offsets (the up/down feel comes from `lift`)
  //          stiffness k (1/s²), damping ratio, gain (offset = -velocity × gain), max offset at hang 1 (m)
  root: { k: 45, zeta: 0.6, gain: 0.11, max: 0.07 },
  mid: { k: 32, zeta: 0.45, gain: 0.06, max: 0.04 },
  tip: { k: 22, zeta: 0.32, gain: 0.08, max: 0.06 },
  turn: { k: 30, zeta: 0.4, gain: 0.12, max: 0.45 },   // head / body rotation → strands swing around (rad)
  // lift: strands rotate up and outward about the root (angle, rad). Moving down (landing, crouch) lifts
  // the hair; liftBase is a constant extra angle (more volume from the root even when still).
  lift: { k: 40, zeta: 0.45, gain: 0.55, max: 0.5 },
  liftBase: 0.0,
  liftTipExtra: 0.5,    // tips lift this much more than the root angle (×)
  // each strand (hair card) follows the motion with its own random delay of 0 … strandDelay seconds,
  // so the whole hair does not move as one block (0 = all strands in sync)
  strandDelay: 0.3,
};

export const DELAY_TAPS = 10; // delays sampled at i / 9 × strandDelay, strands blend between neighbours

// shared by every hair material (one avatar per page; the chibi toon hair uses them too: chibiHair.ts)
export const hairUniforms = {
  hairTime: { value: 0 },
  hairRoot: { value: new THREE.Vector3() },
  hairMid: { value: new THREE.Vector3() },
  hairTip: { value: new THREE.Vector3() },
  hairTurn: { value: new THREE.Vector3() },
  hairLift: { value: 0 },
  // the same states, delayed by 0 … strandDelay (DELAY_TAPS samples)
  hairRootH: { value: Array.from({ length: DELAY_TAPS }, () => new THREE.Vector3()) },
  hairMidH: { value: Array.from({ length: DELAY_TAPS }, () => new THREE.Vector3()) },
  hairTipH: { value: Array.from({ length: DELAY_TAPS }, () => new THREE.Vector3()) },
  hairTurnH: { value: Array.from({ length: DELAY_TAPS }, () => new THREE.Vector3()) },
  hairLiftH: { value: new Array<number>(DELAY_TAPS).fill(0) },
  hairLiftTip: { value: REAL_HAIR.liftTipExtra },
  hairBreeze: { value: REAL_HAIR.breeze },
};

/** Vertex-shader strand motion for hair cards (before skinning, in the mesh's bind space). */
function addHairMotion(m: THREE.Material) {
  m.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, hairUniforms);
    shader.vertexShader =
      'uniform float hairTime;\nuniform float hairLiftTip;\nuniform float hairBreeze;\nattribute float strandRand;\n' +
      `uniform vec3 hairRootH[${DELAY_TAPS}];\nuniform vec3 hairMidH[${DELAY_TAPS}];\nuniform vec3 hairTipH[${DELAY_TAPS}];\n` +
      `uniform vec3 hairTurnH[${DELAY_TAPS}];\nuniform float hairLiftH[${DELAY_TAPS}];\n` +
      shader.vertexShader.replace(
        '#include <begin_vertex>',
        `#include <begin_vertex>
  {
    // position along the strand: card UVs have the root at uv.y = 0 and the tip at uv.y = 1
    float t = clamp(uv.y, 0.0, 1.0);
    float wRoot = t;                                              // lever: whole strand turns about the root
    float wMid = pow(max(t - 0.33, 0.0) / 0.67, 2.0);             // smooth bend from the middle
    float wTip = pow(max(t - 0.66, 0.0) / 0.34, 2.0);             // whip at the ends
    // per strand (card) random value 0..1: its delay, amplitude and idle phase — the whole card moves together
    float sr = clamp(strandRand, 0.0, 1.0);
    float ph = sr * 97.0;                                          // per-strand phase
    float vary = 0.8 + 0.4 * fract(sin(sr * 311.7 + 1.3) * 43758.5453); // strands do not move in lockstep
    float dk = sr * ${(DELAY_TAPS - 1).toFixed(1)};
    int d0 = int(floor(dk));
    int d1 = min(d0 + 1, ${DELAY_TAPS - 1});
    float df = dk - float(d0);
    vec3 hairRoot = mix(hairRootH[d0], hairRootH[d1], df);
    vec3 hairMid = mix(hairMidH[d0], hairMidH[d1], df);
    vec3 hairTip = mix(hairTipH[d0], hairTipH[d1], df);
    vec3 hairTurn = mix(hairTurnH[d0], hairTurnH[d1], df);
    float hairLift = mix(hairLiftH[d0], hairLiftH[d1], df);
    float hang = clamp((1.58 - position.y) / 0.45, 0.3, 1.4);     // ≈ strand length / 0.45 m
    float len = max(hang * 0.45 * t, 0.03);                       // distance from the root (m)
    vec3 dyn = (hairRoot * wRoot + hairMid * wMid + hairTip * wTip) * hang * vary;
    // turning: swing around the head (rotation lag × lever from the head centre)
    vec3 rel = position - vec3(0.0, 1.50, 0.0);
    dyn += cross(hairTurn, rel) * (0.6 * wRoot + 0.4 * wTip) * vary;
    // lift: rotate up / outward about the root by an angle — out × s·sinθ + up × s·(1 − cosθ),
    // s = distance from the root, so the root stays put and the whole strand rises from it
    vec2 radial = rel.xz;
    float rl = length(radial);
    vec3 outward = rl > 0.01 ? vec3(radial.x / rl, 0.0, radial.y / rl) : vec3(0.0);
    float th = hairLift * (1.0 + hairLiftTip * wTip) * vary;
    dyn += outward * len * sin(th) + vec3(0.0, len * (1.0 - cos(th)), 0.0);
    // idle: slow swing of whole strands (angle × distance from the root) + a little at the tips
    float sw = hairBreeze * (sin(hairTime * 0.9 + ph * 0.35) + 0.4 * sin(hairTime * 2.1 + ph));
    float sw2 = hairBreeze * cos(hairTime * 0.7 + ph * 0.5);
    dyn += vec3(sw, 0.0, sw2 * 0.6) * len * vary;
    // keep the strand length: swinging out lifts it (arc instead of a stretch)
    float side = length(dyn.xz);
    dyn.y += side * side / (2.0 * len);
    transformed += dyn;
  }`,
      );
  };
  m.customProgramCacheKey = () => 'real-hair-motion6';
}

type Seg = { k: number; zeta: number; gain: number; max: number };
const segState = [0, 1, 2, 3].map(() => ({ x: new THREE.Vector3(), v: new THREE.Vector3() }));
const liftState = { x: 0, v: 0 };
const _p = new THREE.Vector3();
const _q = new THREE.Quaternion();
const _hq = new THREE.Quaternion();
const _dq = new THREE.Quaternion();
const _vel = new THREE.Vector3();
const _omega = new THREE.Vector3();
const _tgt = new THREE.Vector3();
const _a = new THREE.Vector3();
let _prev: THREE.Vector3 | null = null;
// recent states for the per-strand delay (ring buffer: time + root/mid/tip/turn + lift)
const HIST = 64;
const hist = Array.from({ length: HIST }, () => ({
  t: -1e9, root: new THREE.Vector3(), mid: new THREE.Vector3(), tip: new THREE.Vector3(),
  turn: new THREE.Vector3(), lift: 0,
}));
let histHead = -1;
let histCount = 0;

function pushHistory() {
  histHead = (histHead + 1) % HIST;
  histCount = Math.min(histCount + 1, HIST);
  const h = hist[histHead];
  const u = hairUniforms;
  h.t = u.hairTime.value;
  h.root.copy(u.hairRoot.value);
  h.mid.copy(u.hairMid.value);
  h.tip.copy(u.hairTip.value);
  h.turn.copy(u.hairTurn.value);
  h.lift = u.hairLift.value;
}

/** Fill the delayed taps: tap i = state at (now − i / (taps − 1) × strandDelay), linearly interpolated. */
function sampleDelays() {
  const u = hairUniforms;
  const now = u.hairTime.value;
  const maxD = Math.max(0, REAL_HAIR.strandDelay);
  for (let i = 0; i < DELAY_TAPS; i++) {
    const tt = now - (maxD * i) / (DELAY_TAPS - 1);
    // walk back from the newest sample to the pair around tt (clamped to the oldest one)
    let a = hist[histHead];
    let b = a;
    for (let k = 1; k < histCount; k++) {
      const c = hist[(histHead - k + HIST) % HIST];
      b = a;
      a = c;
      if (c.t <= tt) break;
    }
    const span = b.t - a.t;
    const f = span > 1e-6 ? THREE.MathUtils.clamp((tt - a.t) / span, 0, 1) : 1;
    u.hairRootH.value[i].lerpVectors(a.root, b.root, f);
    u.hairMidH.value[i].lerpVectors(a.mid, b.mid, f);
    u.hairTipH.value[i].lerpVectors(a.tip, b.tip, f);
    u.hairTurnH.value[i].lerpVectors(a.turn, b.turn, f);
    u.hairLiftH.value[i] = a.lift + (b.lift - a.lift) * f;
  }
}

/**
 * Per-strand random value (0..1) as a vertex attribute: every hair card is one connected piece of the
 * index buffer, so all its vertices get the same value. Deterministic (same hair → same pattern).
 */
export function addStrandRand(geo: THREE.BufferGeometry) {
  if (geo.getAttribute('strandRand')) return;
  const n = geo.getAttribute('position').count;
  const parent = new Int32Array(n);
  for (let i = 0; i < n; i++) parent[i] = i;
  const find = (x: number) => {
    while (parent[x] !== x) {
      parent[x] = parent[parent[x]];
      x = parent[x];
    }
    return x;
  };
  const idx = geo.getIndex();
  if (idx) {
    for (let i = 0; i + 2 < idx.count; i += 3) {
      const a = find(idx.getX(i));
      const b = find(idx.getX(i + 1));
      const c = find(idx.getX(i + 2));
      if (b !== a) parent[b] = a;
      if (c !== a && find(c) !== a) parent[find(c)] = a;
    }
  } else {
    for (let i = 0; i + 2 < n; i += 3) parent[i + 1] = parent[i + 2] = i;
  }
  const out = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const r = find(i);
    // integer hash of the card's root vertex → 0..1
    let h = Math.imul(r ^ 0x9e3779b9, 0x85ebca6b);
    h ^= h >>> 13;
    h = Math.imul(h, 0xc2b2ae35);
    h ^= h >>> 16;
    out[i] = (h >>> 0) / 4294967296;
  }
  geo.setAttribute('strandRand', new THREE.BufferAttribute(out, 1));
}
let _prevQ: THREE.Quaternion | null = null;

function stepSpring(i: number, sg: Seg, drive: THREE.Vector3, dt: number) {
  const st = segState[i];
  _tgt.copy(drive).multiplyScalar(-sg.gain);
  if (_tgt.length() > sg.max) _tgt.setLength(sg.max);
  const c = 2 * sg.zeta * Math.sqrt(sg.k);
  const n = Math.max(1, Math.ceil(dt / (1 / 120)));
  const h = dt / n;
  for (let s = 0; s < n; s++) {
    _a.copy(_tgt).sub(st.x).multiplyScalar(sg.k).addScaledVector(st.v, -c);
    st.v.addScaledVector(_a, h);
    st.x.addScaledVector(st.v, h);
  }
  if (st.x.length() > sg.max * 1.4) st.x.setLength(sg.max * 1.4);
  return st.x;
}

/** Per frame (semi-real style): advance the breeze and the segment / turning springs. */
export function updateRealHair(dt: number, head: THREE.Object3D | null, root: THREE.Object3D) {
  hairUniforms.hairTime.value += dt;
  if (!head || dt <= 0) return;
  updateSprings(dt, head, root);
  pushHistory();
  sampleDelays();
}

function updateSprings(dt: number, head: THREE.Object3D, root: THREE.Object3D) {
  const idt = 1 / Math.max(dt, 1e-3);
  root.getWorldQuaternion(_q).invert(); // world → the avatar's own space (it can be rotated / scaled in AR)
  // linear velocity of the head
  head.getWorldPosition(_p);
  if (!_prev) _prev = _p.clone();
  _vel.copy(_p).sub(_prev).multiplyScalar(idt);
  _prev.copy(_p);
  _vel.applyQuaternion(_q).divideScalar(Math.max(root.scale.x, 1e-3));
  _vel.y *= REAL_HAIR.vertical;
  // angular velocity of the head (includes turning the whole character)
  head.getWorldQuaternion(_hq);
  if (!_prevQ) _prevQ = _hq.clone();
  _dq.copy(_hq).multiply(_prevQ.invert());
  _prevQ.copy(_hq);
  if (_dq.w < 0) _dq.set(-_dq.x, -_dq.y, -_dq.z, -_dq.w);
  const ang = 2 * Math.acos(Math.min(1, _dq.w));
  const sn = Math.sqrt(Math.max(1 - _dq.w * _dq.w, 0));
  _omega.set(0, 0, 0);
  if (sn > 1e-6) _omega.set(_dq.x / sn, _dq.y / sn, _dq.z / sn).multiplyScalar(ang * idt).applyQuaternion(_q);
  hairUniforms.hairRoot.value.copy(stepSpring(0, REAL_HAIR.root, _vel, dt));
  hairUniforms.hairMid.value.copy(stepSpring(1, REAL_HAIR.mid, _vel, dt));
  hairUniforms.hairTip.value.copy(stepSpring(2, REAL_HAIR.tip, _vel, dt));
  hairUniforms.hairTurn.value.copy(stepSpring(3, REAL_HAIR.turn, _omega, dt));
  // lift angle: moving down (landing / crouching) swings the strands up from the root, rising lowers them
  const L = REAL_HAIR.lift;
  const vy = _vel.y / Math.max(REAL_HAIR.vertical, 1e-3); // undo the vertical scaling above
  const target = THREE.MathUtils.clamp(-vy * L.gain, -L.max * 0.3, L.max);
  const c = 2 * L.zeta * Math.sqrt(L.k);
  const n = Math.max(1, Math.ceil(dt / (1 / 120)));
  for (let s = 0; s < n; s++) {
    liftState.v += (L.k * (target - liftState.x) - c * liftState.v) * (dt / n);
    liftState.x += liftState.v * (dt / n);
  }
  liftState.x = THREE.MathUtils.clamp(liftState.x, -L.max * 0.4, L.max * 1.3);
  hairUniforms.hairLift.value = REAL_HAIR.liftBase + liftState.x;
}

/** 512² tileable detail map: RG = pore normal (xy), B = low-frequency blotches. Deterministic. */
let detailTex: THREE.DataTexture | null = null;
function skinDetailTexture(): THREE.DataTexture {
  if (detailTex) return detailTex;
  const N = 512;
  const h = new Float32Array(N * N);
  let seed = 7;
  const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
  for (let k = 0; k < 9000; k++) {          // pores: small dimples
    const cx = rnd() * N, cy = rnd() * N, r = 0.8 + rnd() * 1.6, d = 0.6 + rnd() * 0.6;
    const R = Math.ceil(r * 2.5);
    for (let y = -R; y <= R; y++)
      for (let x = -R; x <= R; x++) {
        const px = (Math.floor(cx) + x + N) % N, py = (Math.floor(cy) + y + N) % N;
        const dx = Math.floor(cx) + x - cx, dy = Math.floor(cy) + y - cy;
        h[py * N + px] -= d * Math.exp(-(dx * dx + dy * dy) / (r * r));
      }
  }
  for (let i = 0; i < N * N; i++) h[i] += (rnd() - 0.5) * 0.25;   // fine grain
  const data = new Uint8Array(N * N * 4);
  const TAU = Math.PI * 2;
  for (let y = 0; y < N; y++)
    for (let x = 0; x < N; x++) {
      const i = y * N + x;
      const gx = h[y * N + ((x + 1) % N)] - h[y * N + ((x - 1 + N) % N)];
      const gy = h[((y + 1) % N) * N + x] - h[((y - 1 + N) % N) * N + x];
      const u = x / N, v = y / N;
      const blot = 0.5 + 0.22 * Math.sin(TAU * (2 * u + 1 * v) + 1.3) * Math.sin(TAU * (1 * u - 3 * v) + 0.4)
        + 0.14 * Math.sin(TAU * (5 * u + 2 * v) + 2.1) + 0.1 * Math.sin(TAU * (3 * u - 6 * v) + 0.7);
      data[i * 4] = Math.max(0, Math.min(255, 128 - gx * 60));
      data[i * 4 + 1] = Math.max(0, Math.min(255, 128 - gy * 60));
      data[i * 4 + 2] = Math.max(0, Math.min(255, blot * 255));
      data[i * 4 + 3] = 255;
    }
  detailTex = new THREE.DataTexture(data, N, N, THREE.RGBAFormat);
  detailTex.wrapS = detailTex.wrapT = THREE.RepeatWrapping;
  detailTex.magFilter = THREE.LinearFilter;
  detailTex.minFilter = THREE.LinearMipmapLinearFilter;
  detailTex.generateMipmaps = true;
  detailTex.colorSpace = THREE.NoColorSpace;
  detailTex.needsUpdate = true;
  return detailTex;
}

/**
 * Inject pores, blotches and colour zones into a MeshPhysicalMaterial skin.
 * Zones are gaussians in the face's rest-pose (bind) space, measured on face_01:
 * nose tip (0, 1.467, 0.153), eyes at y≈1.50, |x|≈0.03 (metres, three.js Y-up, +Z = front).
 */
function addSkinDetail(m: THREE.MeshPhysicalMaterial, repeat: number) {
  const tex = skinDetailTexture();
  m.onBeforeCompile = (shader) => {
    shader.uniforms.skinDetail = { value: tex };
    shader.uniforms.skinRepeat = { value: repeat };
    shader.uniforms.skinPore = { value: REAL_SKIN.poreStrength };
    shader.uniforms.skinMottle = { value: REAL_SKIN.mottle };
    shader.uniforms.skinContrast = { value: REAL_SKIN.albedoContrast };
    shader.uniforms.skinZones = { value: REAL_SKIN.zones };
    shader.vertexShader = 'varying vec3 vRestPos;\n' + shader.vertexShader.replace(
      '#include <begin_vertex>', '#include <begin_vertex>\n  vRestPos = position;');
    shader.fragmentShader = `varying vec3 vRestPos;
uniform sampler2D skinDetail;
uniform float skinRepeat, skinPore, skinMottle, skinContrast, skinZones;
float zoneG(vec3 p, vec3 c, float r) { vec3 d = p - c; return exp(-dot(d, d) / (r * r)); }
` + shader.fragmentShader
      .replace('#include <map_fragment>', `#include <map_fragment>
#ifdef USE_MAP
  diffuseColor.rgb *= pow(max(sampledDiffuseColor.rgb, vec3(1e-3)), vec3(skinContrast));
  float blot = texture2D(skinDetail, vMapUv * skinRepeat * 0.21).b;
  diffuseColor.rgb *= 1.0 + (blot - 0.5) * 2.0 * skinMottle * vec3(0.7, 1.0, 1.15);
#endif
  {
    vec3 q = vec3(abs(vRestPos.x), vRestPos.yz);
    float red = zoneG(q, vec3(0.046, 1.462, 0.112), 0.024)       // cheeks
              + zoneG(q, vec3(0.0, 1.468, 0.150), 0.013)          // nose tip
              + 0.7 * zoneG(q, vec3(0.016, 1.460, 0.135), 0.010)  // nose wings
              + zoneG(q, vec3(0.078, 1.490, 0.020), 0.026)        // ears
              + 0.5 * zoneG(q, vec3(0.0, 1.398, 0.118), 0.020);   // chin
    float under = zoneG(q, vec3(0.030, 1.484, 0.118), 0.011);     // under the eyes
    float lid = zoneG(q, vec3(0.031, 1.512, 0.116), 0.011);       // upper lids
    vec3 tint = mix(vec3(1.0), vec3(1.0, 0.76, 0.74), clamp(red, 0.0, 1.0) * skinZones);
    tint *= mix(vec3(1.0), vec3(0.90, 0.86, 0.92), under * skinZones);
    tint *= mix(vec3(1.0), vec3(0.93, 0.86, 0.84), lid * skinZones);
    diffuseColor.rgb *= tint;
  }`)
      .replace('normal = normalize( tbn * mapN );', `#ifdef USE_NORMALMAP
  mapN.xy += (texture2D(skinDetail, vNormalMapUv * skinRepeat).rg * 2.0 - 1.0) * skinPore;
#endif
  normal = normalize( tbn * mapN );`);
  };
  m.customProgramCacheKey = () => 'real-skin-' + repeat;
}

/**
 * Upgrade glTF materials for a more realistic look. Each material is cloned per avatar so
 * colour changes never leak into the glTF cache.
 */
export function prepareRealMaterial(src: THREE.Material, opts: { envIntensity?: number }): THREE.Material {
  const s = src as THREE.MeshStandardMaterial;
  const name = s.name.replace(/\.\d+$/, '');
  let m: THREE.MeshStandardMaterial | THREE.MeshPhysicalMaterial;
  if (name === 'MAT_Skin' || name === 'MAT_Cornea' || name === 'MAT_Lens' || name === 'MAT_Hair' || name === 'MAT_Sclera' || name === 'MAT_Eye') {
    if ((s as THREE.MeshPhysicalMaterial).isMeshPhysicalMaterial) {
      m = s.clone();
    } else {
      m = new THREE.MeshPhysicalMaterial();
      THREE.MeshStandardMaterial.prototype.copy.call(m, s);
      m.defines = { STANDARD: '', PHYSICAL: '' };
    }
  } else {
    m = s.clone();
  }
  m.name = name;
  m.userData.origColor = s.color.clone();
  m.envMapIntensity = opts.envIntensity ?? 1.0;
  const p = m as THREE.MeshPhysicalMaterial;
  switch (name) {
    case 'MAT_Skin': {
      // cheap subsurface impression: soft reddish sheen at grazing angles + low specular
      p.sheen = REAL_SKIN.sheen;
      p.sheenRoughness = 0.7;
      p.sheenColor = new THREE.Color(0.55, 0.18, 0.12);
      p.specularIntensity = REAL_SKIN.specular;
      p.roughness = REAL_SKIN.roughness; // multiplied by the baked roughness map
      p.transparent = false;
      p.depthWrite = true;
      p.alphaTest = 0;
      const body = (s.map?.name ?? '').startsWith('body');
      addSkinDetail(p, body ? REAL_SKIN.poreRepeat.body : REAL_SKIN.poreRepeat.face);
      break;
    }
    case 'MAT_Hair':
      p.transparent = false;
      p.alphaTest = 0.5;
      p.alphaToCoverage = true;
      p.side = THREE.DoubleSide;
      p.roughness = REAL_HAIR.roughness;
      p.sheen = 0;
      p.specularIntensity = REAL_HAIR.specular;
      p.envMapIntensity = REAL_HAIR.env * (opts.envIntensity ?? 1);
      addHairMotion(p);
      p.depthWrite = true;
      break;
    case 'MAT_HairCap':
      m.transparent = false;
      m.roughness = 0.9;
      m.envMapIntensity = REAL_HAIR.env * (opts.envIntensity ?? 1);
      break;
    case 'MAT_Lash':
    case 'MAT_Brow':
      m.roughness = 0.85;
      m.envMapIntensity = 0.25;
      m.transparent = false;
      m.alphaTest = name === 'MAT_Brow' ? 0.62 : 0.3; // brow: 0.45 left faint hair cards as dark speckles
      m.alphaToCoverage = true;
      m.side = THREE.DoubleSide;
      m.depthWrite = true;
      break;
    case 'MAT_Cornea':
      p.transparent = true;
      p.opacity = 0.12;
      p.roughness = 0.02;
      p.clearcoat = 1;
      p.clearcoatRoughness = 0.02;
      p.specularIntensity = 1;
      p.depthWrite = false;
      p.envMapIntensity = 1.6 * (opts.envIntensity ?? 1);
      break;
    case 'MAT_Lens':
      p.transparent = true;
      p.opacity = 0.15;
      p.roughness = 0.03;
      p.depthWrite = false;
      break;
    case 'MAT_Eye':
      p.clearcoat = 0.6;
      p.clearcoatRoughness = 0.05;
      break;
    case 'MAT_Sclera':
      p.roughness = 0.35;
      p.sheen = 0.2;
      p.sheenColor = new THREE.Color(0.6, 0.3, 0.3);
      break;
    default:
      // fabrics / shoes / accessories: stronger weave, a little less shine
      m.transparent = false;
      m.side = THREE.DoubleSide;
      if (m.normalMap) m.normalScale = m.normalScale.clone().multiplyScalar(CLOTH.normalBoost);
      if (name !== 'MAT_Shoes') m.roughness = Math.min(1, m.roughness + CLOTH.roughnessAdd);
      break;
  }
  return m;
}

/**
 * Hair: 2-pass rendering — the opaque alpha-tested core (the mesh itself) + a soft alpha-blended fringe.
 * Returns the fringe mesh (already bound to the same skeleton) or null when the mesh has no MAT_Hair.
 */
export function makeHairFringe(mesh: THREE.SkinnedMesh): THREE.SkinnedMesh | null {
  const list = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
  if (!list.some((mm) => mm.name === 'MAT_Hair')) return null;
  addStrandRand(mesh.geometry);
  const soft = list.map((mm) => {
    if (mm.name !== 'MAT_Hair') return HIDDEN;
    const c = mm.clone() as THREE.MeshPhysicalMaterial;
    c.transparent = true;
    c.alphaTest = 0.25; // 0.12 drew faint strand tips as specks around the silhouette
    c.alphaToCoverage = false;
    c.depthWrite = false;
    c.userData = mm.userData;
    addHairMotion(c); // clone() does not copy onBeforeCompile
    return c;
  });
  const fringe = new THREE.SkinnedMesh(mesh.geometry, soft.length === 1 ? soft[0] : soft);
  fringe.name = mesh.name + '_soft';
  fringe.position.copy(mesh.position);
  fringe.quaternion.copy(mesh.quaternion);
  fringe.scale.copy(mesh.scale);
  fringe.frustumCulled = false;
  fringe.renderOrder = 2;
  fringe.castShadow = false;
  fringe.bind(mesh.skeleton, mesh.bindMatrix.clone());
  return fringe;
}
