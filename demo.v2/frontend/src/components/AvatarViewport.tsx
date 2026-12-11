import { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { styleOf, type PartsConfig, type Presets } from '../api/types';
import { AssetLoader, Avatar, type Motion } from '../three/assembler';
import { addStudioLighting, createRenderer, shadowCatcher } from '../three/stage';

interface Props {
  presets: Presets;
  config: PartsConfig;
  motion: { name: Motion; nonce: number };
}

/** PC creator 3D preview: 360° orbit, zoom, motion switching (spec 3.1-2). */
export function AvatarViewport({ presets, config, motion }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const avatarRef = useRef<Avatar | null>(null);
  const [progress, setProgress] = useState<number | null>(0);
  const [error, setError] = useState<string | null>(null);
  const appliedRef = useRef<string>('');
  // each art style has its own rig / renderer → the scene is rebuilt when the style changes
  const style = styleOf(config);

  useEffect(() => {
    const canvas = canvasRef.current!;
    const renderer = createRenderer(canvas);
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0xe9ecf1);
    scene.fog = new THREE.Fog(0xe9ecf1, 6, 14);
    const sp = presets.styles[style];
    addStudioLighting(scene, renderer, sp.render);
    const floor = new THREE.Mesh(new THREE.CircleGeometry(4, 64), new THREE.MeshStandardMaterial({ color: 0xdfe3ea, roughness: 0.95 }));
    floor.rotation.x = -Math.PI / 2;
    floor.receiveShadow = true;
    scene.add(floor, shadowCatcher(3, 0.25));
    const camera = new THREE.PerspectiveCamera(28, 1, 0.05, 50);
    const k = sp.height / 1.62; // framing was tuned for the 1.62 m semi-real character
    camera.position.set(0.5 * k, 1.2 * k, 4.3 * k);
    const controls = new OrbitControls(camera, canvas);
    controls.target.set(0, 0.86 * k, 0);
    controls.enableDamping = true;
    controls.minDistance = 0.45;
    controls.maxDistance = 7;
    controls.maxPolarAngle = Math.PI * 0.55;
    controls.update();

    const loader = new AssetLoader(presets.draco_decoder_path);
    const avatar = new Avatar(sp, loader, { envIntensity: 1 });
    scene.add(avatar.root);
    avatarRef.current = avatar;
    let disposed = false;
    avatar
      .init()
      .then(() => {
        if (disposed) return;
        appliedRef.current = '';
        window.dispatchEvent(new Event('avatar-ready'));
      })
      .catch((e) => setError(String(e)));

    const resize = () => {
      const r = canvas.parentElement!.getBoundingClientRect();
      renderer.setSize(r.width, r.height, false);
      camera.aspect = r.width / Math.max(1, r.height);
      camera.updateProjectionMatrix();
    };
    const ro = new ResizeObserver(resize);
    ro.observe(canvas.parentElement!);
    resize();
    const clock = new THREE.Clock();
    renderer.setAnimationLoop(() => {
      const dt = Math.min(clock.getDelta(), 0.05);
      avatar.update(dt, camera);
      controls.update();
      renderer.render(scene, camera);
    });
    if (import.meta.env.DEV) (window as any).__avatarDebug = { avatar, camera, controls, renderer, scene };
    return () => {
      disposed = true;
      ro.disconnect();
      renderer.setAnimationLoop(null);
      controls.dispose();
      renderer.dispose();
      avatarRef.current = null;
    };
  }, [presets, style]);

  // apply configuration changes (parts swap / colours / scale)
  useEffect(() => {
    const run = () => {
      const a = avatarRef.current;
      if (!a || !a.mixer) return;
      const key = JSON.stringify(config);
      if (key === appliedRef.current) return;
      appliedRef.current = key;
      setProgress((p) => p ?? 0);
      a.apply(config, (f) => setProgress(f))
        .then(() => setProgress(null))
        .catch((e) => {
          setProgress(null);
          setError('モデルの読み込みに失敗しました: ' + String(e));
        });
    };
    run();
    window.addEventListener('avatar-ready', run);
    return () => window.removeEventListener('avatar-ready', run);
  }, [config]);

  useEffect(() => {
    if (motion.nonce) avatarRef.current?.play(motion.name, 0.35);
  }, [motion]);

  return (
    <div className="viewport">
      <canvas ref={canvasRef} />
      {progress !== null && (
        <div className="loading">
          <div className="bar"><div style={{ width: `${Math.round(progress * 100)}%` }} /></div>
          <span>3Dモデルを読み込み中… {Math.round(progress * 100)}%</span>
        </div>
      )}
      {error && <div className="error-banner">{error}</div>}
      <div className="hint">ドラッグで回転 ・ ホイールでズーム</div>
    </div>
  );
}
