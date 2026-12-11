/**
 * Anime "cel" look for the MToon materials — every knob for the art style lives here.
 *  - 2-tone shading with a hue-shifted shadow colour (pink on skin, cool violet on hair/clothes)
 *  - thin coloured outlines derived from the surface colour (not black)
 *  - soft rim light, hair "angel ring" tinted from the hair colour, darker roots → lighter hair tips
 * Colours are in three.js' linear working space unless noted.
 */
import * as THREE from 'three';
import { MToonMaterial } from '@pixiv/three-vrm';

export type ToonKind = 'skin' | 'hair' | 'cloth';

interface KindStyle {
  /** shadow colour = surface colour × tint (hue shift makes shadows look painted, not grey) */
  shadeTint: [number, number, number];
  /** 0 = soft gradient, 1 = hard cel edge */
  toony: number;
  /** + makes the lit area larger (less shadow) */
  shift: number;
  /** outline width, fraction of the screen height (1.7 × the first values: the 2-heads spec asks for 1.5–2 × lines) */
  outline: number;
  /** outline lightness relative to the surface (HSL, sRGB) */
  outlineLightness: number;
  /** rim light strength (× surface colour, so dark hair gets no grey edge) / sharpness */
  rim: number;
  rimPower: number;
}

export const TOON_STYLE: Record<ToonKind, KindStyle> = {
  skin: { shadeTint: [1.0, 0.76, 0.8], toony: 0.94, shift: 0.2, outline: 0.00255, outlineLightness: 0.62, rim: 0.25, rimPower: 4.5 },
  hair: { shadeTint: [0.7, 0.56, 0.66], toony: 0.9, shift: 0.1, outline: 0.00374, outlineLightness: 0.48, rim: 0.25, rimPower: 4.0 },
  cloth: { shadeTint: [0.74, 0.7, 0.88], toony: 0.9, shift: 0.05, outline: 0.00357, outlineLightness: 0.48, rim: 0.3, rimPower: 4.0 },
};

/** hair gradient: colour multiplier at the roots (top) and at the tips (bottom); >1 brightens */
export const HAIR_GRADIENT = { root: new THREE.Color(0.82, 0.8, 0.86), tip: new THREE.Color(1.35, 1.28, 1.3), start: 0.15, end: 0.75 };
/** angel ring strength and how far it is lightened from the hair colour */
export const ANGEL_RING = { strength: 0.2, lighten: 0.3 };   // soft: a strong ring reads as plastic

export const kindOf = (name: string): ToonKind =>
  name === 'MAT_Skin' ? 'skin' : name === 'MAT_Hair' || name === 'MAT_HairCap' ? 'hair' : 'cloth';

const tmpHsl = { h: 0, s: 0, l: 0 };

/** coloured line: same hue (nudged red), moderately saturated, darker */
export function outlineColorOf(base: THREE.Color, kind: ToonKind): THREE.Color {
  base.getHSL(tmpHsl, THREE.SRGBColorSpace);
  const s = Math.min(0.45, tmpHsl.s * 1.1 + 0.05);
  const l = Math.min(tmpHsl.l * TOON_STYLE[kind].outlineLightness, 0.55);
  return new THREE.Color().setHSL((tmpHsl.h + 0.98) % 1, s, l, THREE.SRGBColorSpace); // hue nudged towards red
}

export function shadeColorOf(base: THREE.Color, kind: ToonKind): THREE.Color {
  const [r, g, b] = TOON_STYLE[kind].shadeTint;
  return new THREE.Color(base.r * r, base.g * g, base.b * b);
}

/** Static per-material parameters (call once when the material is created). */
export function toonParams(kind: ToonKind): Record<string, unknown> {
  const st = TOON_STYLE[kind];
  return {
    shadingToonyFactor: st.toony,
    shadingShiftFactor: st.shift,
    giEqualizationFactor: 0.9,
    parametricRimFresnelPowerFactor: st.rimPower,
    parametricRimLiftFactor: 0,
    rimLightingMixFactor: 1, // rim follows the scene light (no glowing edges in a dark room)
    outlineWidthFactor: st.outline,
    outlineLightingMixFactor: 0.6,
  };
}

/** Colour-dependent parameters (call on creation and whenever the user picks a colour). */
export function applyToonColor(mat: MToonMaterial, base: THREE.Color, kind: ToonKind, matcap?: THREE.Texture) {
  mat.color.copy(base);
  mat.shadeColorFactor.copy(shadeColorOf(base, kind));
  mat.outlineColorFactor.copy(outlineColorOf(base, kind));
  mat.parametricRimColorFactor.copy(base).multiplyScalar(TOON_STYLE[kind].rim);
  if (kind === 'hair' && matcap && !mat.isOutline) {
    base.getHSL(tmpHsl, THREE.SRGBColorSpace);
    const ring = new THREE.Color().setHSL(tmpHsl.h, Math.min(1, tmpHsl.s * 1.1), Math.min(0.9, tmpHsl.l + ANGEL_RING.lighten), THREE.SRGBColorSpace);
    mat.matcapTexture = matcap;
    mat.matcapFactor.copy(ring.multiplyScalar(ANGEL_RING.strength));
  }
}

/** Darker roots → lighter tips, written as a vertex-colour attribute (MToon multiplies lit and shade colour by it). */
export function addHairGradient(geometry: THREE.BufferGeometry) {
  const pos = geometry.attributes.position;
  geometry.computeBoundingBox();
  const bb = geometry.boundingBox!;
  const h = Math.max(1e-4, bb.max.y - bb.min.y);
  const colors = new Float32Array(pos.count * 3);
  const { root, tip, start, end } = HAIR_GRADIENT;
  const c = new THREE.Color();
  for (let i = 0; i < pos.count; i++) {
    const down = (bb.max.y - pos.getY(i)) / h; // 0 = crown, 1 = lowest tip
    const t = THREE.MathUtils.smoothstep(down, start, end);
    c.copy(root).lerp(tip, t);
    colors[i * 3] = c.r;
    colors[i * 3 + 1] = c.g;
    colors[i * 3 + 2] = c.b;
  }
  geometry.setAttribute('color', new THREE.BufferAttribute(colors, 3));
}
