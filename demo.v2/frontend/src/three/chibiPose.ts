/**
 * Chibi pose nuance, added on top of every motion (after the mixer): arms a little away from the body
 * with the elbows slightly bent, toes a little inwards, head tilted by a few degrees. A stiff, straight
 * stance reads doll-like on a 2-heads character; these small offsets give it charm.
 * Angles are radians, about axes of the avatar (Y up, the character faces +Z, its left is +X).
 */
import * as THREE from 'three';

export const CHIBI_POSE = {
  armOut: 0.22,   // upper arms away from the body
  elbow: 0.3,     // forearms bent forwards
  toeIn: 0.12,    // legs turned so the toes point slightly inwards
  headTilt: 0.06, // head tilted towards the character's left shoulder
};

const qA = new THREE.Quaternion();
const qP = new THREE.Quaternion();
const qR = new THREE.Quaternion();
const axis = new THREE.Vector3();

// bones the current clip does not animate keep their quaternion between frames: undo last frame's offset
const applied = new WeakMap<THREE.Object3D, { before: THREE.Quaternion; after: THREE.Quaternion }>();

/** Rotate `bone` by `angle` about `localAxis` (avatar space) without changing its children's local pose. */
function rotateInAvatar(bone: THREE.Object3D | undefined, root: THREE.Object3D, localAxis: THREE.Vector3, angle: number) {
  if (!bone || !bone.parent) return;
  let rec = applied.get(bone);
  if (rec && bone.quaternion.equals(rec.after)) bone.quaternion.copy(rec.before); // not re-posed by the mixer
  if (!rec) {
    rec = { before: new THREE.Quaternion(), after: new THREE.Quaternion() };
    applied.set(bone, rec);
  }
  rec.before.copy(bone.quaternion);
  root.getWorldQuaternion(qR);
  axis.copy(localAxis).applyQuaternion(qR).normalize();
  qA.setFromAxisAngle(axis, angle);
  bone.parent.updateWorldMatrix(true, false);
  bone.parent.getWorldQuaternion(qP);
  // local' = P⁻¹ · A · P · local
  const inv = qP.clone().invert();
  bone.quaternion.premultiply(inv.multiply(qA).multiply(qP));
  rec.after.copy(bone.quaternion);
}

const X = new THREE.Vector3(1, 0, 0);
const Y = new THREE.Vector3(0, 1, 0);
const Z = new THREE.Vector3(0, 0, 1);

export function applyChibiPose(bones: Map<string, THREE.Object3D>, root: THREE.Object3D) {
  const b = (n: string) => bones.get(`mixamorig${n}`);
  const p = CHIBI_POSE;
  rotateInAvatar(b('LeftArm'), root, Z, p.armOut);
  rotateInAvatar(b('RightArm'), root, Z, -p.armOut);
  rotateInAvatar(b('LeftForeArm'), root, X, -p.elbow);
  rotateInAvatar(b('RightForeArm'), root, X, -p.elbow);
  rotateInAvatar(b('LeftUpLeg'), root, Y, -p.toeIn);
  rotateInAvatar(b('RightUpLeg'), root, Y, p.toeIn);
  rotateInAvatar(b('Head'), root, Z, p.headTilt);
}
