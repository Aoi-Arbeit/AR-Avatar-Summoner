/**
 * AR viewer engine: preview → WebXR (plane detection) or fallback (camera + gyro).
 */
import * as THREE from 'three';
import { XREstimatedLight } from 'three/examples/jsm/webxr/XREstimatedLight.js';
import type { PartsConfig, Presets, StyleKey } from '../api/types';
import { AssetLoader, Avatar } from '../three/assembler';
import { addStudioLighting, blobShadow, createRenderer, shadowCatcher } from '../three/stage';
import { compositeFallback, compositeXR, saveBlob } from './capture';
import { DeviceOrientationCamera } from './orientation';

export type Mode = 'preview' | 'webxr' | 'fallback';
export type PermIssue = 'camera' | 'gyro' | null;

export interface EngineEvents {
  onMode?: (m: Mode) => void;
  onStatus?: (text: string | null) => void;
  onPlaced?: (placed: boolean) => void;
  onCaptureUnsupported?: () => void;
}

const MIN_S = 0.5;
const MAX_S = 2.0;

export class ArEngine {
  renderer: THREE.WebGLRenderer;
  scene = new THREE.Scene();
  camera = new THREE.PerspectiveCamera(60, 1, 0.01, 50);
  avatar: Avatar;
  mode: Mode = 'preview';
  private studio: ReturnType<typeof addStudioLighting>;
  private holder = new THREE.Group(); // position / yaw / gesture scale
  private shadowBlob = blobShadow();
  private catcher = shadowCatcher(2.5, 0.38);
  private reticle: THREE.Mesh;
  private clock = new THREE.Clock();
  private placed = false;
  private hitSource: XRHitTestSource | null = null;
  private xrLight: XREstimatedLight | null = null;
  private refSpace: XRReferenceSpace | null = null;
  private orient: DeviceOrientationCamera | null = null;
  private stream: MediaStream | null = null;
  private captureReq: ((b: Blob | null) => void) | null = null;
  private reactionFlip = false;
  private baseScale = 1;
  /** character height at scale 1 (preview framing) */
  private previewH = 1.62;

  constructor(
    private canvas: HTMLCanvasElement,
    private video: HTMLVideoElement,
    private overlay: HTMLElement,
    presets: Presets,
    style: StyleKey,
    private ev: EngineEvents = {},
  ) {
    const sp = presets.styles[style];
    this.renderer = createRenderer(canvas, { alpha: true, xr: true });
    this.studio = addStudioLighting(this.scene, this.renderer, sp.render);
    this.scene.background = new THREE.Color(0xe9ecf1);
    this.avatar = new Avatar(sp, new AssetLoader(presets.draco_decoder_path), { envIntensity: 1 });
    this.previewH = sp.height;
    this.holder.add(this.avatar.root, this.shadowBlob);
    this.scene.add(this.holder);
    this.reticle = new THREE.Mesh(
      new THREE.RingGeometry(0.09, 0.12, 40).rotateX(-Math.PI / 2),
      new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.9 }),
    );
    this.reticle.matrixAutoUpdate = false;
    this.reticle.visible = false;
    this.scene.add(this.reticle);
    this.previewCamera();
    this.resize();
    window.addEventListener('resize', this.resize);
    this.bindGestures();
    this.renderer.setAnimationLoop(this.loop);
  }

  /** preview framing scaled to the style's height (tuned for the 1.62 m semi-real character) */
  private previewCamera() {
    const k = this.previewH / 1.62;
    this.camera.position.set(0, 1.25 * k, 2.6 * k);
    this.camera.lookAt(0, 0.9 * k, 0);
  }

  async load(cfg: PartsConfig, onProgress: (f: number) => void) {
    await this.avatar.init((f) => onProgress(f * 0.1));
    await this.avatar.apply(cfg, (f) => onProgress(0.1 + f * 0.9));
    // gesture scale lives on holder; avatar.root keeps the saved scale
    this.baseScale = cfg.scale;
    this.avatar.setScale(1);
    this.holder.scale.setScalar(cfg.scale);
  }

  private resize = () => {
    const w = window.innerWidth;
    const h = window.innerHeight;
    if (!this.renderer.xr.isPresenting) this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
  };

  // ------------------------------------------------------------------ WebXR (standard mode)
  static async xrSupported(): Promise<boolean> {
    try {
      return !!(await (navigator as any).xr?.isSessionSupported('immersive-ar'));
    } catch {
      return false;
    }
  }

  async startWebXR() {
    const xr = (navigator as any).xr;
    const session: XRSession = await xr.requestSession('immersive-ar', {
      requiredFeatures: ['hit-test'],
      optionalFeatures: ['dom-overlay', 'light-estimation', 'camera-access', 'local-floor'],
      domOverlay: { root: this.overlay },
    });
    this.renderer.xr.setReferenceSpaceType('local');
    await this.renderer.xr.setSession(session);
    this.mode = 'webxr';
    this.ev.onMode?.('webxr');
    this.scene.background = null;
    this.placed = false;
    this.holder.visible = false;
    this.shadowBlob.visible = false;
    this.catcher.visible = true;
    this.holder.add(this.catcher);
    this.studio.key.castShadow = true;
    this.ev.onStatus?.('床や机にスマホを向けて、リングが出たらタップして配置');
    const viewer = await session.requestReferenceSpace('viewer');
    this.hitSource = (await session.requestHitTestSource?.({ space: viewer })) ?? null;
    this.refSpace = this.renderer.xr.getReferenceSpace();
    // light estimation (spec 3.2-3): swap studio IBL for the estimated environment
    try {
      this.xrLight = new XREstimatedLight(this.renderer);
      this.xrLight.addEventListener('estimationstart', () => {
        this.scene.add(this.xrLight!);
        this.scene.remove(this.studio.rim);
        if (this.xrLight!.environment) this.scene.environment = this.xrLight!.environment;
      });
      this.xrLight.addEventListener('estimationend', () => {
        this.scene.remove(this.xrLight!);
        this.scene.add(this.studio.rim);
        this.scene.environment = this.studio.env;
      });
    } catch {
      this.xrLight = null;
    }
    // without dom-overlay, screen taps arrive as XR 'select'
    session.addEventListener('select', () => {
      if (!(session as any).domOverlayState) this.tapAt(null);
    });
    session.addEventListener('end', () => {
      this.hitSource?.cancel?.();
      this.hitSource = null;
      this.reticle.visible = false;
      if (this.mode === 'webxr') this.toPreview();
    });
  }

  // ------------------------------------------------------------------ fallback (iOS etc.)
  async startFallback(): Promise<PermIssue> {
    // both permission prompts must come from this button press (spec 3.2-3)
    const gyro = await DeviceOrientationCamera.requestPermission();
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: 'environment' }, width: { ideal: 1920 }, height: { ideal: 1080 } },
        audio: false,
      });
    } catch {
      return 'camera';
    }
    this.video.srcObject = this.stream;
    this.video.setAttribute('playsinline', '');
    this.video.muted = true;
    await this.video.play().catch(() => undefined);
    this.mode = 'fallback';
    this.ev.onMode?.('fallback');
    this.scene.background = null;
    this.renderer.setClearColor(0x000000, 0);
    this.camera.fov = 62;
    this.camera.position.set(0, 1.35, 0); // assume the phone is held at ~1.35 m
    this.camera.rotation.set(0, 0, 0);
    this.holder.visible = true;
    this.shadowBlob.visible = true;
    this.catcher.removeFromParent();
    if (gyro === 'granted') {
      this.orient = new DeviceOrientationCamera(this.camera);
      this.orient.start();
    }
    // place 2 m in front of the current heading once orientation data arrives
    this.placed = false;
    setTimeout(() => this.placeInFront(gyro === 'granted' ? 350 : 0), 0);
    this.ev.onStatus?.(gyro === 'granted' ? null : 'ジャイロが使えないため固定表示です');
    return gyro === 'denied' ? 'gyro' : null;
  }

  private placeInFront(delay = 0) {
    const place = () => {
      this.orient?.update();
      const fwd = new THREE.Vector3(0, 0, -1).applyQuaternion(this.camera.quaternion);
      fwd.y = 0;
      if (fwd.lengthSq() < 1e-4) fwd.set(0, 0, -1);
      fwd.normalize().multiplyScalar(2.0);
      this.holder.position.set(fwd.x, 0, fwd.z);
      this.holder.rotation.y = Math.atan2(-fwd.x, -fwd.z);
      this.placed = true;
      this.ev.onPlaced?.(true);
    };
    setTimeout(place, delay);
  }

  stopFallback() {
    this.orient?.stop();
    this.orient = null;
    this.stream?.getTracks().forEach((t) => t.stop());
    this.stream = null;
    this.video.srcObject = null;
  }

  private toPreview() {
    this.stopFallback();
    this.mode = 'preview';
    this.ev.onMode?.('preview');
    this.scene.background = new THREE.Color(0xe9ecf1);
    this.scene.environment = this.studio.env;
    this.holder.visible = true;
    this.shadowBlob.visible = true;
    this.catcher.removeFromParent();
    this.holder.position.set(0, 0, 0);
    this.holder.rotation.set(0, 0, 0);
    this.camera.fov = 60;
    this.previewCamera();
    this.resize();
  }

  async exitAR() {
    if (this.mode === 'webxr') await this.renderer.xr.getSession()?.end();
    else if (this.mode === 'fallback') this.toPreview();
  }

  resetPlacement() {
    if (this.mode === 'webxr') {
      this.placed = false;
      this.holder.visible = false;
      this.reticle.visible = false;
      this.ev.onPlaced?.(false);
      this.ev.onStatus?.('床や机にスマホを向けて、リングが出たらタップして配置');
      return;
    }
    if (this.mode === 'fallback') {
      this.placed = false;
      this.holder.position.set(0, 0, 0);
      this.holder.rotation.set(0, 0, 0);
      this.holder.scale.setScalar(this.baseScale);
      this.placeInFront(this.orient ? 350 : 0);
      return;
    }
    // preview
    this.holder.position.set(0, 0, 0);
    this.holder.rotation.set(0, 0, 0);
    this.holder.scale.setScalar(this.baseScale);
  }

  /** WebXR mode without camera access → switch to fallback rendering for photos */
  async switchToFallbackForPhoto(): Promise<PermIssue> {
    if (this.mode === 'webxr') {
      this.mode = 'preview';
      await this.renderer.xr.getSession()?.end();
    }
    return this.startFallback();
  }

  // ------------------------------------------------------------------ loop
  private loop = (_t: number, frame?: XRFrame) => {
    const dt = Math.min(this.clock.getDelta(), 0.05);
    this.avatar.update(dt, this.renderer.xr.isPresenting ? this.renderer.xr.getCamera() : this.camera);
    if (this.mode === 'fallback') this.orient?.update();
    if (frame && this.hitSource && this.refSpace && !this.placed) {
      const hits = frame.getHitTestResults(this.hitSource);
      if (hits.length) {
        const pose = hits[0].getPose(this.refSpace);
        if (pose) {
          this.reticle.visible = true;
          this.reticle.matrix.fromArray(pose.transform.matrix);
        }
      } else this.reticle.visible = false;
    }
    if (frame && this.captureReq && this.refSpace) {
      const res = compositeXR(this.renderer, frame, this.refSpace, this.scene);
      const cb = this.captureReq;
      this.captureReq = null;
      if (!res) cb(null);
      else Promise.resolve(res).then(cb, () => cb(null));
    }
    this.renderer.render(this.scene, this.camera);
  };

  // ------------------------------------------------------------------ gestures (spec 3.2-4)
  private bindGestures() {
    const el = this.overlay;
    const pts = new Map<number, { x: number; y: number }>();
    let start: { t: number; x: number; y: number; moved: boolean } | null = null;
    let two: { d: number; mx: number; my: number; scale: number; pos: THREE.Vector3 } | null = null;
    const isUi = (e: PointerEvent) => (e.target as HTMLElement).closest('button, a, input, .ui');
    el.addEventListener('beforexrselect', (e) => e.preventDefault()); // we handle taps via pointer events
    el.addEventListener('pointerdown', (e) => {
      if (isUi(e)) return;
      pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (pts.size === 1) start = { t: performance.now(), x: e.clientX, y: e.clientY, moved: false };
      if (pts.size === 2) {
        const [a, b] = [...pts.values()];
        two = { d: Math.hypot(a.x - b.x, a.y - b.y), mx: (a.x + b.x) / 2, my: (a.y + b.y) / 2, scale: this.holder.scale.x, pos: this.holder.position.clone() };
        if (start) start.moved = true;
      }
    });
    el.addEventListener('pointermove', (e) => {
      const p = pts.get(e.pointerId);
      if (!p) return;
      const dx = e.clientX - p.x;
      p.x = e.clientX;
      p.y = e.clientY;
      if (pts.size === 1 && start) {
        if (Math.hypot(e.clientX - start.x, e.clientY - start.y) > 8) start.moved = true;
        if (start.moved) this.holder.rotation.y += dx * 0.012; // 1 finger: Y rotation
      } else if (pts.size === 2 && two) {
        const [a, b] = [...pts.values()];
        const d = Math.hypot(a.x - b.x, a.y - b.y);
        const s = THREE.MathUtils.clamp((two.scale * d) / Math.max(1, two.d), MIN_S, MAX_S); // pinch: 0.5–2.0
        this.holder.scale.setScalar(s);
        if (this.mode !== 'webxr') {
          // 2-finger drag: move on the floor (fallback mode)
          const mx = (a.x + b.x) / 2 - two.mx;
          const my = (a.y + b.y) / 2 - two.my;
          const right = new THREE.Vector3(1, 0, 0).applyQuaternion(this.camera.quaternion);
          right.y = 0;
          right.normalize();
          const fwd = new THREE.Vector3(0, 0, -1).applyQuaternion(this.camera.quaternion);
          fwd.y = 0;
          fwd.normalize();
          const k = 0.004 * Math.max(1, this.holder.position.distanceTo(this.camera.position));
          this.holder.position.copy(two.pos).addScaledVector(right, mx * k).addScaledVector(fwd, -my * k);
        }
      }
    });
    const up = (e: PointerEvent) => {
      if (!pts.has(e.pointerId)) return;
      pts.delete(e.pointerId);
      if (pts.size < 2) two = null;
      if (pts.size === 0 && start && !start.moved && performance.now() - start.t < 300) this.tapAt({ x: e.clientX, y: e.clientY });
      if (pts.size === 0) start = null;
    };
    el.addEventListener('pointerup', up);
    el.addEventListener('pointercancel', up);
  }

  private tapAt(p: { x: number; y: number } | null) {
    if (this.mode === 'webxr' && !this.placed) {
      if (!this.reticle.visible) return;
      const m = this.reticle.matrix;
      const pos = new THREE.Vector3().setFromMatrixPosition(m);
      this.holder.position.copy(pos);
      const cam = this.renderer.xr.getCamera();
      const cp = new THREE.Vector3().setFromMatrixPosition(cam.matrixWorld);
      this.holder.rotation.set(0, Math.atan2(cp.x - pos.x, cp.z - pos.z), 0);
      this.holder.visible = true;
      this.placed = true;
      this.reticle.visible = false;
      this.ev.onPlaced?.(true);
      this.ev.onStatus?.('キャラをタップでリアクション・ドラッグで向き・ピンチで大きさ');
      return;
    }
    if (!p) {
      this.react();
      return;
    }
    const ndc = new THREE.Vector2((p.x / window.innerWidth) * 2 - 1, -(p.y / window.innerHeight) * 2 + 1);
    const cam = this.renderer.xr.isPresenting ? (this.renderer.xr.getCamera().cameras[0] ?? this.camera) : this.camera;
    const rc = new THREE.Raycaster();
    rc.setFromCamera(ndc, cam);
    // skinned meshes: bounding sphere test is unreliable while animating → test a capsule-ish box
    const box = new THREE.Box3().setFromObject(this.avatar.root, false);
    if (rc.ray.intersectsBox(box)) this.react();
  }

  react(which?: 'wave' | 'jump') {
    const m = which ?? (this.reactionFlip ? 'jump' : 'wave');
    this.reactionFlip = !this.reactionFlip;
    this.avatar.react();
    this.avatar.play(m, 0.3);
  }

  // ------------------------------------------------------------------ screenshot
  async capture(): Promise<'saved' | 'unsupported'> {
    const name = `avatar_${new Date().toISOString().replace(/[:.]/g, '-')}.png`;
    if (this.mode === 'webxr') {
      const blob = await new Promise<Blob | null>((res) => (this.captureReq = res));
      if (!blob) {
        this.ev.onCaptureUnsupported?.();
        return 'unsupported';
      }
      await saveBlob(blob, name);
      return 'saved';
    }
    if (this.mode === 'fallback') {
      const blob = await compositeFallback(this.video, this.canvas, () => this.renderer.render(this.scene, this.camera));
      await saveBlob(blob, name);
      return 'saved';
    }
    // preview: canvas only
    const blob = await new Promise<Blob>((res) => {
      this.renderer.render(this.scene, this.camera);
      this.canvas.toBlob((b) => res(b!), 'image/png');
    });
    await saveBlob(blob, name);
    return 'saved';
  }

  dispose() {
    window.removeEventListener('resize', this.resize);
    this.renderer.setAnimationLoop(null);
    this.renderer.xr.getSession()?.end();
    this.stopFallback();
    this.renderer.dispose();
  }

  get savedScale() {
    return this.baseScale;
  }
}
