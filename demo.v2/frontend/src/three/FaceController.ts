/**
 * Automatic facial animation (spec 2-2):
 *  - natural blinking (2–6 s random, 15 % double blinks), suppressed while the eyes smile
 *  - looking at the camera: additive head rotation (±25° yaw / ±12° pitch) + iris/highlight
 *    texture offset for the remaining angle, plus small saccades every 0.5–2.5 s
 *  - slow micro-motion of brows / mouth corners
 *  - tap / motion reactions (joy · surprise · shy) with 0.25 s in / 1.5 s hold / 0.6 s out
 *
 * The face part is split into several meshes (one per material); every mesh carries the same
 * morph target names, so weights are written to all of them by name.
 */
import * as THREE from 'three';

export type Reaction = 'joy' | 'surprise' | 'shy';

const ALL_MORPHS = [
  'eyeClose_L', 'eyeClose_R', 'eyeSmile_L', 'eyeSmile_R', 'eyeWide_L', 'eyeWide_R',
  'eyeAngry_L', 'eyeAngry_R', 'eyeSad_L', 'eyeSad_R', 'eyeHalf_L', 'eyeHalf_R',
  'browUp', 'browDown', 'browAngry', 'browSad',
  'mouthA', 'mouthI', 'mouthU', 'mouthE', 'mouthO', 'mouthSmile', 'mouthFrown',
];

const HEAD_YAW = THREE.MathUtils.degToRad(25);
const HEAD_PITCH = THREE.MathUtils.degToRad(12);
const EYE_YAW = THREE.MathUtils.degToRad(20);
const EYE_PITCH = THREE.MathUtils.degToRad(12);
const IRIS_U = 0.11; // max texture shift (fraction of the eye box)
const IRIS_V = 0.07;
const BLUSH_BASE = 0.65;

const rand = (a: number, b: number) => a + Math.random() * (b - a);
const smooth = (t: number) => t * t * (3 - 2 * t);

export interface FaceRig {
  head: THREE.Object3D | null;
  /** the object whose orientation defines "forward" (+Z) for the character */
  root: THREE.Object3D;
}

export class FaceController {
  private meshes: THREE.Mesh[] = [];
  private irisMaps: THREE.Texture[] = [];
  private blushMats: THREE.Material[] = [];
  private w = new Map<string, number>();

  private blinkTimer = rand(2, 6);
  private blinkT = -1; // <0: not blinking
  private blinkDouble = false;

  private sacTimer = rand(0.5, 2.5);
  private sacTarget = new THREE.Vector2();
  private sac = new THREE.Vector2();
  private headAdd = new THREE.Quaternion();
  private eye = new THREE.Vector2();
  private time = Math.random() * 100;

  private reaction: Reaction | null = null;
  private rT = 0;

  /**
   * Register all meshes of the face part.
   * irisTextures=false: the eyes are real eyeballs (semi-real style) — gaze is done by the head only.
   */
  setMeshes(meshes: THREE.Mesh[], irisTextures = true) {
    this.meshes = meshes.filter((m) => m.morphTargetDictionary && Object.keys(m.morphTargetDictionary).length);
    this.irisMaps = [];
    this.blushMats = [];
    for (const m of meshes) {
      for (const mat of Array.isArray(m.material) ? m.material : [m.material]) {
        const n = mat.name;
        const map = (mat as THREE.MeshBasicMaterial).map;
        if (irisTextures && (n === 'MAT_Eye' || n === 'MAT_EyeHighlight') && map) {
          map.wrapS = map.wrapT = THREE.ClampToEdgeWrapping;
          map.needsUpdate = true;
          this.irisMaps.push(map);
        }
        if (n === 'MAT_Blush') {
          mat.opacity = BLUSH_BASE;
          this.blushMats.push(mat);
        }
      }
    }
  }

  clear() {
    this.meshes = [];
    this.irisMaps = [];
    this.blushMats = [];
    this.reaction = null;
    this.blinkT = -1;
  }

  react(type?: Reaction) {
    const r = Math.random();
    this.reaction = type ?? (r < 0.45 ? 'joy' : r < 0.75 ? 'surprise' : 'shy');
    this.rT = 0;
  }

  onMotion(motion: string) {
    if (motion === 'wave') this.react('joy');
    if (motion === 'jump') this.react('surprise');
  }

  /** Call after the AnimationMixer has posed the skeleton. */
  update(rig: FaceRig, dt: number, camera: THREE.Camera | null) {
    this.time += dt;
    for (const k of ALL_MORPHS) this.w.set(k, 0);
    const rw = this.reactionWeight(dt);
    this.micro();
    this.applyReaction(rw);
    this.blink(dt);
    this.gaze(rig, dt, camera);
    this.write(rw);
  }

  // ------------------------------------------------------------------ layers
  private add(k: string, v: number) {
    this.w.set(k, (this.w.get(k) ?? 0) + v);
  }

  private micro() {
    const t = this.time;
    const brow = Math.sin(t * 0.7) * 0.06 + Math.sin(t * 1.13 + 1) * 0.04;
    this.add(brow > 0 ? 'browUp' : 'browDown', Math.abs(brow));
    this.add('mouthSmile', 0.12 + Math.sin(t * 0.45 + 2) * 0.08 + Math.sin(t * 0.83 + 3) * 0.04);
  }

  private reactionWeight(dt: number): number {
    if (!this.reaction) return 0;
    this.rT += dt;
    const t = this.rT;
    if (t < 0.25) return smooth(t / 0.25);
    if (t < 1.75) return 1;
    if (t < 2.35) return smooth(1 - (t - 1.75) / 0.6);
    this.reaction = null;
    return 0;
  }

  private applyReaction(k: number) {
    if (!this.reaction || k <= 0) return;
    const both = (n: string, v: number) => {
      this.add(`${n}_L`, v);
      this.add(`${n}_R`, v);
    };
    if (this.reaction === 'joy') {
      both('eyeSmile', k);
      this.add('mouthSmile', 0.7 * k);
      this.add('mouthA', 0.35 * k);
      this.add('browUp', 0.35 * k);
    } else if (this.reaction === 'surprise') {
      both('eyeWide', k);
      this.add('mouthO', 0.8 * k);
      this.add('browUp', 0.9 * k);
    } else {
      both('eyeHalf', 0.35 * k);
      this.add('mouthSmile', 0.5 * k);
      this.add('browSad', 0.4 * k);
    }
  }

  private blink(dt: number) {
    const smiling = (this.w.get('eyeSmile_L') ?? 0) > 0.3;
    if (this.blinkT < 0) {
      this.blinkTimer -= dt;
      if (this.blinkTimer <= 0 && !smiling) {
        this.blinkT = 0;
        this.blinkDouble = Math.random() < 0.15;
      }
      return;
    }
    this.blinkT += dt;
    const close = 0.12;
    const open = 0.1;
    let v: number;
    if (this.blinkT < close) v = this.blinkT / close;
    else v = Math.max(0, 1 - (this.blinkT - close) / open);
    if (this.blinkT >= close + open) {
      if (this.blinkDouble) {
        this.blinkDouble = false;
        this.blinkT = 0;
      } else {
        this.blinkT = -1;
        this.blinkTimer = rand(2, 6);
      }
      v = 0;
    }
    // a blink overrides the open-eye shapes so the lids do not fight each other
    const keep = 1 - v;
    for (const s of ['_L', '_R']) {
      for (const n of ['eyeWide', 'eyeHalf', 'eyeAngry', 'eyeSad']) this.w.set(n + s, (this.w.get(n + s) ?? 0) * keep);
      this.add('eyeClose' + s, v * (1 - (this.w.get('eyeSmile' + s) ?? 0)));
    }
  }

  private gaze(rig: FaceRig, dt: number, camera: THREE.Camera | null) {
    // saccades: small random fixations
    this.sacTimer -= dt;
    if (this.sacTimer <= 0) {
      this.sacTimer = rand(0.5, 2.5);
      this.sacTarget.set(rand(-0.09, 0.09), rand(-0.05, 0.05));
      if (Math.random() < 0.35) this.sacTarget.set(0, 0);
    }
    this.sac.lerp(this.sacTarget, 1 - Math.exp(-25 * dt)); // saccades are fast

    let yaw = 0;
    let pitch = 0;
    const head = rig.head;
    if (camera && head) {
      const hp = new THREE.Vector3();
      head.getWorldPosition(hp);
      const cp = new THREE.Vector3();
      camera.getWorldPosition(cp);
      // direction to the camera in the character's own frame (+Z = forward, +Y = up)
      const rq = new THREE.Quaternion();
      rig.root.getWorldQuaternion(rq);
      const d = cp.sub(hp).applyQuaternion(rq.invert()).normalize();
      yaw = Math.atan2(d.x, d.z);
      pitch = Math.asin(THREE.MathUtils.clamp(d.y, -1, 1));
      if (Math.abs(yaw) > THREE.MathUtils.degToRad(110)) {
        yaw = 0; // camera behind the character → just look ahead
        pitch = 0;
      }
    }
    const hy = THREE.MathUtils.clamp(yaw * 0.6, -HEAD_YAW, HEAD_YAW);
    const hpch = THREE.MathUtils.clamp(pitch * 0.6, -HEAD_PITCH, HEAD_PITCH);

    if (head && head.parent) {
      // additive rotation about the character's up / right axes, applied on top of the animation
      const target = new THREE.Quaternion().setFromEuler(new THREE.Euler(-hpch, hy, 0, 'YXZ'));
      this.headAdd.slerp(target, 1 - Math.exp(-5 * dt));
      const rootQ = new THREE.Quaternion();
      rig.root.getWorldQuaternion(rootQ);
      const parentQ = new THREE.Quaternion();
      head.parent.getWorldQuaternion(parentQ);
      const worldAdd = rootQ.clone().multiply(this.headAdd).multiply(rootQ.clone().invert());
      const local = parentQ.clone().invert().multiply(worldAdd).multiply(parentQ);
      head.quaternion.premultiply(local);
      head.updateMatrixWorld(true);
    }

    // eyes take the rest of the angle
    const appliedYaw = new THREE.Euler().setFromQuaternion(this.headAdd, 'YXZ');
    const ey = THREE.MathUtils.clamp(yaw - appliedYaw.y, -EYE_YAW, EYE_YAW) / EYE_YAW;
    const ep = THREE.MathUtils.clamp(pitch + appliedYaw.x, -EYE_PITCH, EYE_PITCH) / EYE_PITCH;
    const tx = THREE.MathUtils.clamp(ey * IRIS_U + this.sac.x, -IRIS_U, IRIS_U);
    const ty = THREE.MathUtils.clamp(ep * IRIS_V + this.sac.y, -IRIS_V, IRIS_V);
    this.eye.lerp(new THREE.Vector2(tx, ty), 1 - Math.exp(-14 * dt));
    // glTF UVs run top-down, so +V in texture space is downward on the face
    for (const map of this.irisMaps) map.offset.set(-this.eye.x, this.eye.y);
  }

  private write(reactionWeight: number) {
    for (const m of this.meshes) {
      const dict = m.morphTargetDictionary!;
      const infl = m.morphTargetInfluences!;
      for (const [k, v] of this.w) {
        const i = dict[k];
        if (i !== undefined) infl[i] = THREE.MathUtils.clamp(v, 0, 1);
      }
    }
    const shy = this.reaction === 'shy' ? reactionWeight : this.reaction === 'joy' ? 0.4 * reactionWeight : 0;
    for (const mat of this.blushMats) mat.opacity = BLUSH_BASE + (1 - BLUSH_BASE) * shy;
  }
}
