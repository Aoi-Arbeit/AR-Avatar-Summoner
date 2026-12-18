/**
 * Dynamic character assembly (spec 3.2-2).
 *  - one Avatar per art style (StylePresets): 'pbr' = semi-real physical materials, 'toon' = MToon anime
 *  - loads base_rig.glb (armature + clips, no mesh)
 *  - loads only the part .glb files needed by parts_config, in parallel
 *  - re-binds every SkinnedMesh to the base rig's bones  (mesh.bind(baseSkeleton))
 *  - applies colour multiplication on the fixed MAT_* materials
 * Shared by /create (PC) and /ar (smartphone).
 */
import * as THREE from 'three';
import { GLTFLoader, type GLTF } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { DRACOLoader } from 'three/examples/jsm/loaders/DRACOLoader.js';
import { MToonMaterial, MToonMaterialOutlineWidthMode } from '@pixiv/three-vrm';
import {
  VRMSpringBoneCollider,
  VRMSpringBoneColliderShapeSphere,
  VRMSpringBoneJoint,
  VRMSpringBoneManager,
} from '@pixiv/three-vrm-springbone';
import type { ColorKey, Colors, PartsConfig, StylePresets } from '../api/types';
import { FaceController, type Reaction } from './FaceController';
import { addHairGradient, applyToonColor, kindOf, toonParams } from './toonStyle';
import { makeHairFringe, prepareRealMaterial, updateRealHair } from './realMaterials';
import { addChibiHairMotion, prepareChibiHair } from './chibiHair';
import { applyChibiPose } from './chibiPose';

export type Motion = 'idle' | 'wave' | 'jump' | 'walk';
type Slot = 'face' | 'body' | 'hair' | 'acc_head' | 'acc_face_body';

// "MAT_Skin_body" (body part) is the same skin as "MAT_Skin" (face part)
const baseName = (n: string) => n.replace(/\.\d+$/, '').replace(/^MAT_Skin_body$/, 'MAT_Skin');

/** which material names each colour key multiplies */
const COLOR_TARGETS: Record<ColorKey, string[]> = {
  hair_color: ['MAT_Hair', 'MAT_HairCap', 'MAT_Brow'],
  eye_color: ['MAT_Eye'],
  skin_color: ['MAT_Skin'],
  top_color: ['MAT_Top'],
  bottom_color: ['MAT_Bottom'],
  shoes_color: ['MAT_Shoes'],
  accessory_color: ['MAT_Accessory'],
};

/** face-plate materials that should use MeshBasicMaterial (no shading, no outline) */
const FACE_PLATE_MATS = new Set([
  'MAT_EyeWhite', 'MAT_Eye', 'MAT_EyeHighlight', 'MAT_EyeLine',
  'MAT_Brow', 'MAT_Mouth', 'MAT_MouthLine', 'MAT_Blush', 'MAT_Nose',
]);

const MATCAP_SIZE = 128;
/** default skin tone (linear), same as the face part's MAT_Skin factor */
const SKIN_DEFAULT = new THREE.Color(1.0, 0.8, 0.7);

/**
 * Matcap for the anime "angel ring" on hair. MToon ADDS the matcap to the colour, so everything
 * except the highlight band must be black (a grey matcap washed the hair out to light grey).
 */
function createMatcapTexture(): THREE.DataTexture {
  const size = MATCAP_SIZE;
  const data = new Uint8Array(size * size * 4);
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const u = (x / (size - 1)) * 2 - 1;
      const v = (y / (size - 1)) * 2 - 1;
      const r = Math.sqrt(u * u + v * v);
      // thin arc in the upper half (normals tilted towards the sky)
      // MToon's sphere UV maps upward normals to v < 0 (bottom rows), so the band lives at v < 0
      const band = Math.max(0, 1 - Math.abs(r - 0.66) / 0.06) * Math.max(0, Math.min(1, (-v - 0.1) / 0.2));
      const fade = Math.max(0, 1 - Math.abs(u) / 0.85);
      const val = Math.round(255 * Math.min(1, Math.pow(band * fade, 0.8) * 1.2));
      const i = (y * size + x) * 4;
      data[i] = data[i + 1] = data[i + 2] = val;
      data[i + 3] = 255;
    }
  }
  const tex = new THREE.DataTexture(data, size, size, THREE.RGBAFormat, THREE.UnsignedByteType);
  tex.needsUpdate = true;
  return tex;
}

const matcapTexture = createMatcapTexture();

export class AssetLoader {
  private loader: GLTFLoader;
  private cache = new Map<string, Promise<GLTF>>();
  readonly manager: THREE.LoadingManager;

  constructor(dracoPath: string, manager = new THREE.LoadingManager()) {
    this.manager = manager;
    const draco = new DRACOLoader(manager);
    draco.setDecoderPath(dracoPath);
    this.loader = new GLTFLoader(manager);
    this.loader.setDRACOLoader(draco);
  }

  load(url: string, onProgress?: (loaded: number, total: number) => void): Promise<GLTF> {
    let p = this.cache.get(url);
    if (!p) {
      p = new Promise<GLTF>((resolve, reject) =>
        this.loader.load(url, resolve, (e) => onProgress?.(e.loaded, e.total), reject),
      );
      this.cache.set(url, p);
      p.catch(() => this.cache.delete(url));
    }
    return p;
  }
}

export interface AvatarOptions {
  envIntensity?: number;
  castShadow?: boolean;
}

export class Avatar {
  /** root added to the scene; scale = parts_config.scale */
  readonly root = new THREE.Group();
  /** rig hierarchy (bones) from base_rig.glb */
  private rig!: THREE.Object3D;
  private bones = new Map<string, THREE.Object3D>();
  /** each bone's quaternion as the mixer left it, before the procedural layers (chibi pose, gaze) */
  private mixerPose: { bone: THREE.Object3D; q: THREE.Quaternion }[] = [];
  private clips = new Map<string, THREE.AnimationClip>();
  mixer!: THREE.AnimationMixer;
  private actions = new Map<string, THREE.AnimationAction>();
  private current: THREE.AnimationAction | null = null;
  private slots = new Map<Slot, { url: string; meshes: THREE.SkinnedMesh[] }>();
  private config: PartsConfig | null = null;
  private loadToken = 0;
  /** meshes usable for raycasting (tap detection) */
  readonly pickables: THREE.Object3D[] = [];
  private faceController = new FaceController();
  private springManager: VRMSpringBoneManager | null = null;
  private colliderGroup: { colliders: VRMSpringBoneCollider[]; name: string } = { colliders: [], name: 'body' };
  private colliderBones: { head?: THREE.Object3D; neck?: THREE.Object3D; chest?: THREE.Object3D } = {};

  constructor(
    private presets: StylePresets,
    private loader: AssetLoader,
    private opts: AvatarOptions = {},
  ) {
    this.root.name = 'Avatar';
  }

  async init(onProgress?: (f: number) => void) {
    const g = await this.loader.load(this.presets.base_rig_url, (l, t) => t && onProgress?.(l / t));
    this.rig = g.scene;
    this.root.add(this.rig);
    this.rig.traverse((o) => this.bones.set(o.name, o));
    this.rig.traverse((o) => {
      // base_rig.glb has no skin, so its joints load as plain Object3Ds: pick them by name
      if (o.name.startsWith('mixamorig')) this.mixerPose.push({ bone: o, q: o.quaternion.clone() });
    });
    this.createColliders();
    for (const c of g.animations) this.clips.set(c.name, c);
    this.mixer = new THREE.AnimationMixer(this.rig);
    this.mixer.addEventListener('finished', (e) => {
      if ((e.action as THREE.AnimationAction) === this.current && this.current?.getClip().name !== 'idle') this.play('idle', 0.35);
    });
    this.play('idle', 0);
  }

  // ------------------------------------------------------------------ parts
  private urlFor(slot: Slot, cfg: PartsConfig): string | null {
    const c = this.presets.categories;
    const find = (cat: keyof typeof c, id: number) => c[cat].find((p) => p.id === id)?.model_url ?? null;
    switch (slot) {
      case 'face': return find('face', cfg.face);
      case 'body': return find('body', cfg.body);
      case 'hair': return find('hair', cfg.hair);
      case 'acc_head': return cfg.accessories[0] ? find('accessories_head', cfg.accessories[0]) : null;
      case 'acc_face_body': return cfg.accessories[1] ? find('accessories_face_body', cfg.accessories[1]) : null;
    }
  }

  /** Apply a full configuration: swaps only the slots that changed, then colours/scale. */
  async apply(cfg: PartsConfig, onProgress?: (f: number) => void) {
    const token = ++this.loadToken;
    const slots: Slot[] = ['face', 'body', 'hair', 'acc_head', 'acc_face_body'];
    const wanted = slots.map((s) => [s, this.urlFor(s, cfg)] as const);
    const toLoad = wanted.filter(([s, u]) => u && this.slots.get(s)?.url !== u) as [Slot, string][];
    const progress = new Map<string, number>();
    const report = () => {
      if (!onProgress || !toLoad.length) return;
      let sum = 0;
      for (const [, u] of toLoad) sum += progress.get(u) ?? 0;
      onProgress(sum / toLoad.length);
    };
    const loaded = await Promise.all(
      toLoad.map(async ([s, u]) => {
        const g = await this.loader.load(u, (l, t) => {
          if (t) progress.set(u, l / t);
          report();
        });
        progress.set(u, 1);
        report();
        return [s, u, g] as const;
      }),
    );
    if (token !== this.loadToken) return;
    for (const [s, u] of wanted) {
      if (!u) this.clearSlot(s);
    }
    for (const [s, u, g] of loaded) {
      this.clearSlot(s);
      const meshes = this.attach(g, s);
      this.slots.set(s, { url: u, meshes });
      if (s === 'face') this.faceController.setMeshes(meshes, this.toon);
    }
    this.config = structuredClone(cfg);
    this.applyColors(cfg.colors);
    this.root.scale.setScalar(cfg.scale ?? 1);
  }

  private clearSlot(s: Slot) {
    const cur = this.slots.get(s);
    if (!cur) return;
    for (const m of cur.meshes) {
      m.removeFromParent();
      const i = this.pickables.indexOf(m);
      if (i >= 0) this.pickables.splice(i, 1);
    }
    if (s === 'hair') {
      this.springManager = null;
    }
    if (s === 'face') this.faceController.clear();
    this.slots.delete(s);
  }

  /** Clone the part's skinned meshes and bind them to the base rig skeleton. */
  private attach(g: GLTF, slot: Slot): THREE.SkinnedMesh[] {
    const out: THREE.SkinnedMesh[] = [];
    g.scene.updateMatrixWorld(true);
    g.scene.traverse((o) => {
      const src = o as THREE.SkinnedMesh;
      if (!src.isSkinnedMesh) return;
      const bones = src.skeleton.bones.map((b) => {
        const t = this.bones.get(b.name);
        if (!t) throw new Error(`bone ${b.name} missing in base rig`);
        return t as THREE.Bone;
      });
      const srcMats = Array.isArray(src.material) ? src.material : [src.material];
      let mesh: THREE.SkinnedMesh;
      if (this.toon) {
        const prepared = srcMats.map((m) => prepareMaterial(m, this.opts)).flat();
        const geo = src.geometry.clone();
        if (slot === 'hair') {
          addHairGradient(geo);
          prepareChibiHair(geo); // tip motion without bones (chibiHair.ts)
          prepared.forEach((m) => addChibiHairMotion(m, geo));
        }
        const { geometry, materials } = setupOutlineGeometry(geo, prepared);
        mesh = new THREE.SkinnedMesh(geometry, materials);
      } else {
        const mats = srcMats.map((m) => prepareRealMaterial(m, this.opts));
        mesh = new THREE.SkinnedMesh(src.geometry, mats.length === 1 ? mats[0] : mats);
      }
      mesh.name = src.name;
      if (src.morphTargetDictionary) {
        // GLTFLoader puts the target names on the original mesh only; copy them so expressions resolve by name
        mesh.morphTargetDictionary = { ...src.morphTargetDictionary };
        mesh.morphTargetInfluences = new Array(Object.keys(src.morphTargetDictionary).length).fill(0);
      }
      mesh.matrixAutoUpdate = true;
      src.matrixWorld.decompose(mesh.position, mesh.quaternion, mesh.scale);
      mesh.frustumCulled = false;
      mesh.castShadow = this.opts.castShadow ?? true;
      mesh.receiveShadow = true;
      this.rig.add(mesh);
      mesh.bind(new THREE.Skeleton(bones, src.skeleton.boneInverses), src.bindMatrix.clone());
      out.push(mesh);
      this.pickables.push(mesh);
      const fringe = this.toon ? null : makeHairFringe(mesh);
      if (fringe) {
        this.rig.add(fringe);
        out.push(fringe);
      }
    });
    if (slot === 'hair') {
      this.setupHairSpring(g);
    }
    return out;
  }

  // ------------------------------------------------------------------ colours
  applyColors(colors: Colors) {
    this.root.traverse((o) => {
      const m = o as THREE.Mesh;
      if (!m.isMesh) return;
      const mats = Array.isArray(m.material) ? m.material : [m.material];
      for (const mat of mats) {
        const name = baseName(mat.name);
        const orig: THREE.Color | undefined = mat.userData.origColor;
        if (!orig) continue;
        const m = mat as THREE.Material & { color: THREE.Color };
        let applied = false;
        for (const key of Object.keys(COLOR_TARGETS) as ColorKey[]) {
          if (!COLOR_TARGETS[key].includes(name)) continue;
          const hex = colors[key];
          if (hex) {
            if (mat instanceof MToonMaterial) {
              applyToonColor(mat, new THREE.Color(hex), kindOf(name), matcapTexture);
            } else {
              m.color.set(hex); // sRGB hex -> linear working space
            }
            if (name === 'MAT_Brow') m.color.lerp(new THREE.Color(0.1, 0.075, 0.06), 0.35);
            applied = true;
          }
        }
        if (!applied) {
          if (mat instanceof MToonMaterial) {
            applyToonColor(mat, orig, kindOf(name), matcapTexture);
          } else {
            m.color.copy(orig);
          }
        }
      }
    });
    if (this.config) this.config.colors = { ...colors };
  }

  setScale(s: number) {
    this.root.scale.setScalar(s);
  }

  // ------------------------------------------------------------------ animation
  play(name: Motion, fade = 0.3) {
    const clip = this.clips.get(name);
    if (!clip) return;
    let a = this.actions.get(name);
    if (!a) {
      a = this.mixer.clipAction(clip);
      if (name !== 'idle' && name !== 'walk') {
        a.setLoop(THREE.LoopOnce, 1);
        a.clampWhenFinished = true;
      }
      this.actions.set(name, a);
    }
    a.reset().setEffectiveWeight(1).play();
    if (this.current && this.current !== a) this.current.crossFadeTo(a, fade, false);
    this.current = a;
    if (name === 'wave' || name === 'jump') this.faceController.onMotion(name);
  }

  get motion(): string {
    return this.current?.getClip().name ?? 'idle';
  }

  update(dt: number, camera?: THREE.Camera) {
    // The mixer only writes a bone when its animated value changed since the last frame (PropertyMixer),
    // so a held key (walk's still head, the top of the wave) would keep last frame's procedural offsets
    // and the additive layers below would pile up every frame (the head spun round). Undo them first.
    for (const p of this.mixerPose) p.bone.quaternion.copy(p.q);
    this.mixer?.update(dt);
    for (const p of this.mixerPose) p.q.copy(p.bone.quaternion);
    if (this.toon) applyChibiPose(this.bones, this.root); // small offsets for charm (chibiPose.ts)
    const head = this.bones.get('mixamorigHead') ?? null;
    this.faceController.update({ head, root: this.root }, dt, camera ?? null);
    updateRealHair(dt, head, this.root); // hair has no spring bones: shader strand motion (semi-real cards / chibi mesh)
    this.updateColliders();
    this.springManager?.update(dt);
  }

  /** Trigger a tap reaction on the face. */
  react(type?: Reaction) {
    this.faceController.react(type);
  }

  /** world-space height of the character (for camera framing) */
  height(): number {
    return this.presets.height * this.root.scale.x;
  }

  /** MToon anime shading (chibi) or physical materials (semi-real) */
  get toon(): boolean {
    return this.presets.render === 'toon';
  }

  /** bones map (for controllers) */
  getBone(name: string): THREE.Object3D | undefined {
    return this.bones.get(name);
  }

  // ------------------------------------------------------------------ hair spring bones
  private createColliders() {
    const head = this.bones.get('mixamorigHead');
    const neck = this.bones.get('mixamorigNeck');
    const chest = this.bones.get('mixamorigSpine2');
    if (!head || !neck || !chest) return;
    this.colliderBones = { head, neck, chest };

    const make = (b: THREE.Object3D, radius: number, offset: THREE.Vector3) => {
      const col = new VRMSpringBoneCollider(new VRMSpringBoneColliderShapeSphere({ radius, offset }));
      b.add(col);
      return col;
    };

    this.colliderGroup = {
      name: 'body',
      colliders: [
        make(head, 0.10, new THREE.Vector3(0, 0.06, 0)),
        make(neck, 0.055, new THREE.Vector3(0, 0, 0)),
        make(chest, 0.12, new THREE.Vector3(0, 0.04, 0.02)),
      ],
    };
  }

  private updateColliders() {
    this.colliderBones.head?.updateWorldMatrix(true, false);
    this.colliderBones.neck?.updateWorldMatrix(true, false);
    this.colliderBones.chest?.updateWorldMatrix(true, false);
    for (const c of this.colliderGroup.colliders) {
      c.updateWorldMatrix(false, true);
    }
  }

  private setupHairSpring(g: GLTF) {
    type SpringMeta = { chains: string[][]; stiffness: number; drag: number; gravity: number; hitRadius: number };
    const found: SpringMeta[] = [];
    g.scene.traverse((o) => {
      if (o.userData && o.userData.vrmSpringBone) {
        found.push(o.userData.vrmSpringBone as SpringMeta);
      }
    });
    const meta = found[0];
    if (!meta || !meta.chains || meta.chains.length === 0) return;

    this.springManager = new VRMSpringBoneManager();
    const gravityDir = new THREE.Vector3(0, -1, 0);
    const settings = {
      stiffness: meta.stiffness,
      dragForce: meta.drag,
      gravityPower: meta.gravity,
      gravityDir,
      hitRadius: meta.hitRadius,
    };
    for (const chain of meta.chains) {
      for (let i = 0; i < chain.length - 1; i++) {
        const bone = this.bones.get(chain[i]);
        const child = this.bones.get(chain[i + 1]);
        if (!bone || !child) continue;
        this.springManager.addJoint(new VRMSpringBoneJoint(bone, child, settings, [this.colliderGroup]));
      }
    }
    this.springManager.setInitState();
  }
}

// ---------------------------------------------------------------------------- materials

interface PreparedGeometry {
  geometry: THREE.BufferGeometry;
  materials: THREE.Material | THREE.Material[];
}

/**
 * Duplicate geometry groups so the mesh can render with two materials:
 * base MToon (group 0) and outline MToon (group 1).
 */
function setupOutlineGeometry(geometry: THREE.BufferGeometry, prepared: THREE.Material[]): PreparedGeometry {
  if (prepared.length === 1) {
    return { geometry, materials: prepared[0] };
  }
  if (prepared.length !== 2) {
    console.warn('setupOutlineGeometry: expected 1 or 2 prepared materials, got', prepared.length);
    return { geometry, materials: prepared };
  }
  if (geometry.groups.length === 0) {
    const count = geometry.index?.count ?? geometry.attributes.position.count;
    geometry.addGroup(0, count, 0);
    geometry.addGroup(0, count, 1);
  } else if (geometry.groups.length === 1) {
    const { start, count } = geometry.groups[0];
    geometry.clearGroups();
    geometry.addGroup(start, count, 0);
    geometry.addGroup(start, count, 1);
  } else {
    // already has multiple groups; assume last group covers full mesh and mirror it for outline
    const last = geometry.groups[geometry.groups.length - 1];
    geometry.addGroup(last.start, last.count, 1);
  }
  return { geometry, materials: prepared };
}

/**
 * Convert a glTF material to the anime style.
 * - Face plates use MeshBasicMaterial (no shading, transparent, no outline).
 * - Everything else uses MToonMaterial with a matching outline pass.
 */
function prepareMaterial(src: THREE.Material, opts: AvatarOptions): THREE.Material | THREE.Material[] {
  const s = src as THREE.MeshStandardMaterial;
  const name = baseName(s.name);

  if (FACE_PLATE_MATS.has(name)) {
    const srcMap = (s as THREE.MeshStandardMaterial).map ?? null;
    const animated = name === 'MAT_Eye' || name === 'MAT_EyeHighlight';
    const m = new THREE.MeshBasicMaterial({
      color: s.color ? s.color.clone() : new THREE.Color(0xffffff),
      map: animated && srcMap ? srcMap.clone() : srcMap,
      transparent: true,
      alphaTest: 0.02,
      depthWrite: false,
      side: THREE.DoubleSide,
    });
    m.toneMapped = false; // same flat colours as the MToon parts
    m.name = name;
    m.userData.origColor = s.color ? s.color.clone() : new THREE.Color(0xffffff);
    return m;
  }

  // face and body parts must share one skin tone (body_*.glb was exported with a grey factor)
  const baseColor = name === 'MAT_Skin' ? SKIN_DEFAULT.clone() : s.color ? s.color.clone() : new THREE.Color(0xffffff);
  const kind = kindOf(name);

  const params: Record<string, unknown> = {
    // no map / normal map: the baked fabric noise and grey hair-strand stripes made colours dull and
    // realistic; flat painted colour + outlines + gradient read as an illustration
    map: null,
    outlineWidthMode: MToonMaterialOutlineWidthMode.ScreenCoordinates,
    ...toonParams(kind), // outline width is a fraction of the screen height (1.2 covered the whole screen)
    vertexColors: kind === 'hair', // root → tip gradient (addHairGradient)
  };

  const base = new MToonMaterial(params);
  base.name = name;
  base.toneMapped = false; // keep the picked colours flat like an illustration
  base.userData.origColor = baseColor.clone();
  applyToonColor(base, baseColor, kind, matcapTexture);

  const outline = new MToonMaterial({ ...params, isOutline: true });
  outline.side = THREE.BackSide; // inverted hull: only the expanded back faces may draw (front faces covered the model)
  outline.name = name + '_outline';
  outline.toneMapped = false;
  outline.userData.origColor = baseColor.clone();
  outline.userData.isOutline = true;
  applyToonColor(outline, baseColor, kind);

  return [base, outline];
}

export function defaultConfig(p: StylePresets): PartsConfig {
  const d = p.default_parts;
  return {
    style: p.key,
    face: d.face,
    body: d.body,
    hair: d.hair,
    accessories: [d.accessories[0], d.accessories[1]] as [number, number],
    scale: d.scale,
    colors: { ...p.default_colors },
  };
}
