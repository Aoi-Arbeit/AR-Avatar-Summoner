/** Device-orientation → camera quaternion (fallback mode, spec 3.2-3). */
import * as THREE from 'three';

const zee = new THREE.Vector3(0, 0, 1);
const euler = new THREE.Euler();
const q0 = new THREE.Quaternion();
const q1 = new THREE.Quaternion(-Math.sqrt(0.5), 0, 0, Math.sqrt(0.5)); // look out the back of the device

export class DeviceOrientationCamera {
  private alpha = 0;
  private beta = 90;
  private gamma = 0;
  private screen = 0;
  hasData = false;
  private onOri = (e: DeviceOrientationEvent) => {
    if (e.alpha == null) return;
    this.alpha = e.alpha;
    this.beta = e.beta ?? 0;
    this.gamma = e.gamma ?? 0;
    this.hasData = true;
  };
  private onScreen = () => {
    this.screen = (screen.orientation?.angle ?? (window as any).orientation ?? 0) as number;
  };

  constructor(private camera: THREE.Camera) {}

  /** must be called from a user gesture on iOS (spec 3.2-3) */
  static async requestPermission(): Promise<'granted' | 'denied' | 'unsupported'> {
    const DOE = (window as any).DeviceOrientationEvent;
    if (!DOE) return 'unsupported';
    if (typeof DOE.requestPermission === 'function') {
      try {
        return (await DOE.requestPermission()) === 'granted' ? 'granted' : 'denied';
      } catch {
        return 'denied';
      }
    }
    return 'granted';
  }

  start() {
    this.onScreen();
    window.addEventListener('deviceorientation', this.onOri);
    window.addEventListener('orientationchange', this.onScreen);
    screen.orientation?.addEventListener?.('change', this.onScreen);
  }

  stop() {
    window.removeEventListener('deviceorientation', this.onOri);
    window.removeEventListener('orientationchange', this.onScreen);
    screen.orientation?.removeEventListener?.('change', this.onScreen);
  }

  update() {
    if (!this.hasData) return;
    const d = THREE.MathUtils.DEG2RAD;
    euler.set(this.beta * d, this.alpha * d, -this.gamma * d, 'YXZ');
    this.camera.quaternion.setFromEuler(euler);
    this.camera.quaternion.multiply(q1);
    this.camera.quaternion.multiply(q0.setFromAxisAngle(zee, -this.screen * d));
  }
}
