/**
 * Screenshot helpers (spec 3.2-4). Everything stays in device memory (spec 7.3).
 */
import * as THREE from 'three';

/** Fallback mode: composite the <video> frame (object-fit: cover) and the WebGL canvas. */
export function compositeFallback(video: HTMLVideoElement, glCanvas: HTMLCanvasElement, render: () => void): Promise<Blob> {
  const w = glCanvas.width;
  const h = glCanvas.height;
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  const g = c.getContext('2d')!;
  const vw = video.videoWidth || w;
  const vh = video.videoHeight || h;
  const s = Math.max(w / vw, h / vh);
  const dw = vw * s;
  const dh = vh * s;
  g.drawImage(video, (w - dw) / 2, (h - dh) / 2, dw, dh);
  render(); // draw in the same task so the drawing buffer is still valid
  g.drawImage(glCanvas, 0, 0, w, h);
  return new Promise((res, rej) => c.toBlob((b) => (b ? res(b) : rej(new Error('toBlob'))), 'image/png'));
}

/**
 * WebXR + Camera Access API: render the camera texture and the scene into an offscreen target.
 * Call inside the XR animation frame.
 */
export function compositeXR(
  renderer: THREE.WebGLRenderer,
  frame: XRFrame,
  refSpace: XRReferenceSpace,
  scene: THREE.Scene,
): Blob | Promise<Blob> | null {
  const session = frame.session;
  const pose = frame.getViewerPose(refSpace);
  const view = pose?.views[0] as (XRView & { camera?: { width: number; height: number } }) | undefined;
  if (!view || !view.camera) return null;
  const gl = renderer.getContext() as WebGL2RenderingContext;
  const binding = new (window as any).XRWebGLBinding(session, gl);
  const glTex: WebGLTexture | null = binding.getCameraImage(view.camera);
  if (!glTex) return null;
  const w = view.camera.width;
  const h = view.camera.height;
  // wrap the raw GL texture for three
  const camTex = new THREE.Texture();
  (renderer.properties.get(camTex) as any).__webglTexture = glTex;
  (renderer.properties.get(camTex) as any).__webglInit = true;
  const bgScene = new THREE.Scene();
  const quad = new THREE.Mesh(
    new THREE.PlaneGeometry(2, 2),
    new THREE.ShaderMaterial({
      uniforms: { t: { value: camTex } },
      vertexShader: 'varying vec2 vUv; void main(){ vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }',
      fragmentShader: 'uniform sampler2D t; varying vec2 vUv; void main(){ gl_FragColor = texture2D(t, vUv); }',
      depthTest: false,
      depthWrite: false,
    }),
  );
  bgScene.add(quad);
  const ortho = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  const xrCam = renderer.xr.getCamera().cameras[0] ?? renderer.xr.getCamera();
  const cam = new THREE.PerspectiveCamera();
  cam.projectionMatrix.copy(xrCam.projectionMatrix);
  cam.projectionMatrixInverse.copy(xrCam.projectionMatrixInverse);
  cam.matrixWorld.copy(xrCam.matrixWorld);
  cam.matrixWorldInverse.copy(xrCam.matrixWorldInverse);
  cam.matrixAutoUpdate = false;
  const rt = new THREE.WebGLRenderTarget(w, h, { colorSpace: THREE.SRGBColorSpace });
  const prevXR = renderer.xr.enabled;
  const prevTarget = renderer.getRenderTarget();
  const prevAutoClear = renderer.autoClear;
  renderer.xr.enabled = false;
  renderer.setRenderTarget(rt);
  renderer.autoClear = false;
  renderer.clear();
  renderer.render(bgScene, ortho);
  renderer.clearDepth();
  renderer.render(scene, cam);
  const px = new Uint8Array(w * h * 4);
  renderer.readRenderTargetPixels(rt, 0, 0, w, h, px);
  renderer.setRenderTarget(prevTarget);
  renderer.autoClear = prevAutoClear;
  renderer.xr.enabled = prevXR;
  rt.dispose();
  quad.geometry.dispose();
  (quad.material as THREE.Material).dispose();
  // flip vertically into a 2D canvas
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  const g = c.getContext('2d')!;
  const img = g.createImageData(w, h);
  for (let y = 0; y < h; y++) img.data.set(px.subarray((h - 1 - y) * w * 4, (h - y) * w * 4), y * w * 4);
  g.putImageData(img, 0, 0);
  return new Promise((res, rej) => c.toBlob((b) => (b ? res(b) : rej(new Error('toBlob'))), 'image/png'));
}

export async function saveBlob(blob: Blob, filename: string) {
  const file = new File([blob], filename, { type: 'image/png' });
  const nav = navigator as Navigator & { canShare?: (d: unknown) => boolean };
  if (nav.canShare?.({ files: [file] })) {
    try {
      await nav.share({ files: [file], title: 'AR Avatar' });
      return;
    } catch {
      /* user cancelled → fall back to download */
    }
  }
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}
