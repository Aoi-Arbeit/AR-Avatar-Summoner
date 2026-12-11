/**
 * Chibi (toon) hair motion: the chibi hair is one merged mesh (no strand cards, no bones), so the strand
 * motion of the semi-real hair is reused in the vertex shader with weights computed from the mesh:
 *  - hairW (0..1): 0 at the crown / cap, 1 at the lowest tips — how much a vertex follows the springs
 *  - strandRand (0..1): a smooth value around the head (not per vertex: the merged mesh must not tear),
 *    used for the 0 … REAL_HAIR.strandDelay delay and the idle phase, so the hair moves in a soft wave
 * The springs, their history and the delay taps are the semi-real ones (realMaterials.ts, updateRealHair).
 */
import * as THREE from 'three';
import { DELAY_TAPS, hairUniforms } from './realMaterials';

export const CHIBI_HAIR = {
  amount: 1.6,     // × the semi-real offsets, scaled to the chibi strand length
  turn: 0.8,       // swing around the head when it turns
  lift: 0.6,       // × the semi-real lift angle (strands rise from the root on landing / crouching)
  breeze: 0.05,    // idle swing angle (rad)
  start: 0.15,     // hairW starts at this fraction of the hair height below the head centre
};

const chibiParams = {
  chibiAmount: { value: CHIBI_HAIR.amount },
  chibiTurn: { value: CHIBI_HAIR.turn },
  chibiLift: { value: CHIBI_HAIR.lift },
  chibiBreeze: { value: CHIBI_HAIR.breeze },
};

/** Write hairW / strandRand and remember the head centre and the strand length (geometry.userData). */
export function prepareChibiHair(geo: THREE.BufferGeometry) {
  const pos = geo.attributes.position;
  geo.computeBoundingBox();
  const bb = geo.boundingBox!;
  const H = Math.max(1e-4, bb.max.y - bb.min.y);
  const center = new THREE.Vector3((bb.min.x + bb.max.x) / 2, bb.min.y + H * 0.55, (bb.min.z + bb.max.z) / 2);
  const y0 = center.y - H * CHIBI_HAIR.start; // above this the cap stays put
  const len = Math.max(0.02, y0 - bb.min.y);
  const w = new Float32Array(pos.count);
  const r = new Float32Array(pos.count);
  for (let i = 0; i < pos.count; i++) {
    const t = THREE.MathUtils.clamp((y0 - pos.getY(i)) / len, 0, 1);
    w[i] = t * t * (3 - 2 * t);
    const a = Math.atan2(pos.getX(i) - center.x, pos.getZ(i) - center.z);
    r[i] = THREE.MathUtils.clamp(0.5 + 0.32 * Math.sin(3 * a + 0.7) + 0.16 * Math.sin(7 * a + 2.1), 0, 1);
  }
  geo.setAttribute('hairW', new THREE.BufferAttribute(w, 1));
  geo.setAttribute('strandRand', new THREE.BufferAttribute(r, 1));
  geo.userData.chibiHair = { center, len };
}

/** Add the motion to a hair material (MToon base or outline pass); keeps the material's own hooks. */
export function addChibiHairMotion(m: THREE.Material, geo: THREE.BufferGeometry) {
  const info = geo.userData.chibiHair as { center: THREE.Vector3; len: number } | undefined;
  if (!info) return;
  const own = { chibiCenter: { value: info.center.clone() }, chibiLen: { value: info.len } };
  const prevCompile = m.onBeforeCompile.bind(m);
  const prevKey = m.customProgramCacheKey.bind(m);
  m.onBeforeCompile = (shader, renderer) => {
    prevCompile(shader, renderer);
    Object.assign(shader.uniforms, hairUniforms, chibiParams, own);
    const T = DELAY_TAPS;
    shader.vertexShader = shader.vertexShader.replace(
      'void main() {',
      `attribute float hairW;
attribute float strandRand;
uniform float hairTime;
uniform vec3 hairRootH[${T}];
uniform vec3 hairMidH[${T}];
uniform vec3 hairTipH[${T}];
uniform vec3 hairTurnH[${T}];
uniform float hairLiftH[${T}];
uniform vec3 chibiCenter;
uniform float chibiLen, chibiAmount, chibiTurn, chibiLift, chibiBreeze;
void main() {`,
    ).replace(
      '#include <begin_vertex>',
      `#include <begin_vertex>
  {
    float w = hairW;
    float sr = clamp(strandRand, 0.0, 1.0);
    float dk = sr * ${(T - 1).toFixed(1)};
    int d0 = int(floor(dk));
    int d1 = min(d0 + 1, ${T - 1});
    float df = dk - float(d0);
    vec3 hR = mix(hairRootH[d0], hairRootH[d1], df);
    vec3 hM = mix(hairMidH[d0], hairMidH[d1], df);
    vec3 hT = mix(hairTipH[d0], hairTipH[d1], df);
    vec3 hTurn = mix(hairTurnH[d0], hairTurnH[d1], df);
    float hL = mix(hairLiftH[d0], hairLiftH[d1], df);
    float k = chibiLen / 0.45 * chibiAmount;                 // semi-real offsets are tuned for 0.45 m strands
    vec3 dyn = (hR * w + hM * w * w + hT * w * w * w) * k;
    vec3 rel = position - chibiCenter;
    dyn += cross(hTurn, rel) * w * chibiTurn;
    float len = chibiLen * w;
    vec2 radial = rel.xz;
    float rl = length(radial);
    vec3 outward = rl > 0.001 ? vec3(radial.x / rl, 0.0, radial.y / rl) : vec3(0.0);
    float th = hL * chibiLift;
    dyn += outward * len * sin(th) + vec3(0.0, len * (1.0 - cos(th)), 0.0);
    float sw = chibiBreeze * sin(hairTime * 0.9 + sr * 6.2832);
    float sw2 = chibiBreeze * cos(hairTime * 0.7 + sr * 4.0);
    dyn += vec3(sw, 0.0, sw2 * 0.6) * len;
    float side = length(dyn.xz);
    dyn.y += side * side / (2.0 * max(len, 0.01));
    transformed += dyn;
  }`,
    );
  };
  m.customProgramCacheKey = () => prevKey() + ',chibi-hair-motion1';
}
