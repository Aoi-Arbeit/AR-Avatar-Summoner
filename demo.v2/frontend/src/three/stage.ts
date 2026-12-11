/** Renderer / lighting setup for both art styles (semi-real PBR and MToon anime, see toonStyle.ts). */
import * as THREE from 'three';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';

export function createRenderer(canvas: HTMLCanvasElement, opts: { alpha?: boolean; xr?: boolean } = {}) {
  const renderer = new THREE.WebGLRenderer({
    canvas,
    antialias: true, // also enables alpha-to-coverage for hair cards
    alpha: !!opts.alpha,
    preserveDrawingBuffer: false,
    powerPreference: 'high-performance',
  });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.NeutralToneMapping; // Khronos PBR Neutral: keeps skin/base colours faithful
  renderer.toneMappingExposure = 1.0;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  if (opts.xr) renderer.xr.enabled = true;
  return renderer;
}

/**
 * Image-based lighting from a neutral studio room + a soft key light with shadows.
 *  - 'pbr' (semi-real): strong back light for a rim on hair/skin (original tuning)
 *  - 'toon' (chibi): MToon adds every light's shade colour even on faces turned away, so a strong back
 *    light washes the flat anime colours out — picked colours should come out ≈ as picked (key + hemi ≈ π)
 */
export function addStudioLighting(scene: THREE.Scene, renderer: THREE.WebGLRenderer, render: 'pbr' | 'toon' = 'toon') {
  const toon = render === 'toon';
  const pmrem = new THREE.PMREMGenerator(renderer);
  const env = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environment = env;
  // semi-real: less flat ambient so the key light models the face (more depth, less 'wax')
  scene.environmentIntensity = toon ? 0.85 : 0.6;
  const key = new THREE.DirectionalLight(toon ? 0xfff6ee : 0xfff1e6, toon ? 2.5 : 2.2);
  key.position.set(-1.6, 3.2, 2.4);
  key.castShadow = true;
  key.shadow.mapSize.set(2048, 2048);
  key.shadow.camera.left = -1.2;
  key.shadow.camera.right = 1.2;
  key.shadow.camera.top = 2.2;
  key.shadow.camera.bottom = -0.3;
  key.shadow.bias = -0.0004;
  key.shadow.normalBias = 0.02;
  key.shadow.radius = 4;
  const rim = new THREE.DirectionalLight(0xdfe8ff, toon ? 0.35 : 1.3);
  rim.position.set(1.8, 2.4, -2.2);
  scene.add(key, rim);
  if (toon) scene.add(new THREE.HemisphereLight(0xffffff, 0x4a5568, 0.6));
  pmrem.dispose();
  return { env, key, rim };
}

/** Radial gradient texture for the fake contact shadow (fallback AR / iOS). */
export function blobShadowTexture(): THREE.Texture {
  const c = document.createElement('canvas');
  c.width = c.height = 128;
  const g = c.getContext('2d')!;
  const grd = g.createRadialGradient(64, 64, 4, 64, 64, 64);
  grd.addColorStop(0, 'rgba(0,0,0,0.55)');
  grd.addColorStop(0.5, 'rgba(0,0,0,0.25)');
  grd.addColorStop(1, 'rgba(0,0,0,0)');
  g.fillStyle = grd;
  g.fillRect(0, 0, 128, 128);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

export function blobShadow(): THREE.Mesh {
  const m = new THREE.Mesh(
    new THREE.PlaneGeometry(0.75, 0.75),
    new THREE.MeshBasicMaterial({ map: blobShadowTexture(), transparent: true, depthWrite: false }),
  );
  m.rotation.x = -Math.PI / 2;
  m.position.y = 0.002;
  m.renderOrder = -1;
  return m;
}

/** Shadow catcher plane (WebXR / creator floor). */
export function shadowCatcher(size = 3, opacity = 0.35): THREE.Mesh {
  const m = new THREE.Mesh(new THREE.PlaneGeometry(size, size), new THREE.ShadowMaterial({ opacity }));
  m.rotation.x = -Math.PI / 2;
  m.receiveShadow = true;
  return m;
}
