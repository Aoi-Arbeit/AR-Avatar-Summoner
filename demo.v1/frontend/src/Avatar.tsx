/**
 * Avatar.tsx — 共有アバター描画コンポーネント
 * ============================================================
 * キャラクターメイキング画面（PC）とAR召喚画面（スマホ）で
 * 同一の描画ロジックを共有するための単一コンポーネント。
 *
 * 【インターフェース】
 * ```tsx
 * import { Avatar } from './Avatar'
 *
 * <Avatar
 *   selection={{ face: 2, body: 1, hair: 1, acc_1: 0, acc_2: 0, color_hex: '#ff8fb3' }}
 *   className="preview-canvas"   // 任意: canvas へ追加する class
 *   background="#17151e"          // 任意: 透明ARの場合は null
 *   interactive={true}            // 任意: OrbitControls の有効化（PCプレビュー用）
 *   animate={true}                // 任意: 待機アニメーション（呼吸・まばたき）
 *   position={[0, 0, -2]}         // 任意: 配置位置（ARモード用）
 *   rotation={[0, 0, 0]}          // 任意: 配置回転
 *   scale={1.0}                   // 任意: 配置スケール
 *   vrmUrl="/models/avatar.vrm"   // 任意: VRM URL。null で VRM を使わない
 *   partsUrl={{ face: '/assets/face1.glb', ... }} // 任意: GLB アセットURL
 * />
 * ```
 *
 * 【PartsSelection 型（VRoid / VRM 前提の意味）】
 * - face       : 表情ID → VRM 標準表情に対応
 *                (1:ニュートラル / 2:笑顔(happy/joy) / 3:リラックス(relaxed/fun)
 *                 4:驚き(surprised) / 5:困り顔・悲しみ(sad/sorrow))
 * - color_hex  : 髪色。マテリアル名に "hair" を含む部分へ適用（VRoid の命名に対応）
 * - body / hair / acc_1 / acc_2 : 体型・髪型・アクセサリー。VRoid 前提では
 *                モデル内に焼き込まれているため VRM には反映されない。
 *                （手続きモデルへのフォールバック時のみ形状に反映）
 *
 * 【VRM 人型モデル（VRoid Studio）】
 * - `frontend/public/models/avatar.vrm`（または VITE_AVATAR_VRM_URL）を
 *   @pixiv/three-vrm で読み込み、VRChat 系の人型アバターとして描画する。
 * - 読み込みは vrmUrl / partsUrl の変更時のみ。表情・髪色・位置・回転・
 *   スケールの変更ではモデルを再読み込みしない。
 * - 読み込み後はモデルの身長に合わせてカメラを自動調整する。
 * - VRM が無い・読み込み失敗時は GLB → 手続きモデルの順にフォールバック。
 *
 * 【手続きモデル（フォールバック）】
 * - VRM / GLB が未供給のときの暫定描画（仕様書 §6 の暫定対応）。
 * - 原点 = 足元中心 (0,0,0) / 1 unit = 1 meter。
 */
import { useEffect, useRef, useState } from 'react'
import * as THREE from '../node_modules/@types/three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { VRMLoaderPlugin, VRMUtils, type VRM } from '@pixiv/three-vrm'

/**
 * 既定の VRM モデルURL。`frontend/public/models/avatar.vrm` に配置する。
 * 環境変数 VITE_AVATAR_VRM_URL で差し替え可能。
 */
export const DEFAULT_VRM_URL: string =
  (import.meta.env.VITE_AVATAR_VRM_URL as string | undefined) ?? '/models/avatar.vrm'

/** パーツ選択状態。App.tsx の Selection と同一構造。 */
export type PartsSelection = {
  face: number
  body: number
  hair: number
  acc_1: number
  acc_2: number
  color_hex: string
  /** 以下は VRM 用の追加カラー（#RRGGBB）。未指定・空文字ならモデル本来の色 */
  eye_hex?: string
  skin_hex?: string
  top_hex?: string
  bottom_hex?: string
  shoes_hex?: string
  /** アクセサリーの色（未指定ならアクセサリーごとの既定色） */
  acc_hex?: string
}

/** GLB アセットURL の任意マップ。キーはパーツカテゴリ、値は .glb パス。 */
export type PartsUrlMap = Partial<Record<'face' | 'body' | 'hair' | 'acc_1' | 'acc_2', string>>

export type AvatarProps = {
  /** パーツ選択状態（必須） */
  selection: PartsSelection
  /** canvas に追加で付与する class 名 */
  className?: string
  /** 背景色。AR 合成時は null で透明化（既定: '#17151e'） */
  background?: string | null
  /** ドラッグ回転を有効にするか（既定: true。ARモードでは false を推奨） */
  interactive?: boolean
  /** 待機アニメーション（呼吸・まばたき）をするか（既定: true） */
  animate?: boolean
  /** 配置位置 [x, y, z]。ARモード（background=null）で使用 */
  position?: [number, number, number]
  /** 配置回転 [x, y, z]（ラジアン）。ARモードで使用 */
  rotation?: [number, number, number]
  /** 配置スケール。ARモードで使用 */
  scale?: number
  /** ダンスアニメーションを有効にするか（既定: false）。dance 未指定時は 'groove' を踊る */
  isDancing?: boolean
  /** 踊るダンスの種類。null / 未指定なら isDancing に従う */
  dance?: DanceId | null
  /**
   * 撮影用に描画内容を保持する（AR 合成写真で必要）。
   * WebGL は既定で描画後にバッファを破棄するため、true でないと合成画像に写らない。
   */
  preserveDrawing?: boolean
  /** GLB アセットURL マップ。未指定または読み込み失敗時は手続きモデルを使用 */
  partsUrl?: PartsUrlMap
  /**
   * 人型 VRM モデルのURL（既定: DEFAULT_VRM_URL）。
   * 読み込めない場合は partsUrl → 手続きモデルの順にフォールバックする。null で VRM を使わない。
   */
  vrmUrl?: string | null
  /** VRM 読み込み完了時に、モデルで色変更できる部位などを通知する */
  onModelInfo?: (info: { colorSlots: ColorSlot[] }) => void
  /** アクセシビリティ用ラベル */
  ariaLabel?: string
}

/** オブジェクト配下の Mesh のジオメトリ・マテリアルを破棄する */
function disposeChildren(root: THREE.Object3D) {
  root.traverse((object) => {
    if (object instanceof THREE.Mesh) {
      object.geometry.dispose()
      const materials = Array.isArray(object.material) ? object.material : [object.material]
      materials.forEach((material) => material.dispose())
    }
  })
}

/** 仕様書 §6 準拠: 原点は足元中心・1unit=1m の暫定手続きモデルを組み立てる */
function buildProceduralAvatar(root: THREE.Group, selection: PartsSelection) {
  const makeMaterial = (color: string, roughness = 0.72) =>
    new THREE.MeshStandardMaterial({ color, roughness })
  const skin = makeMaterial('#f2c6a5')
  const outfit = makeMaterial('#7c63b8')
  const dark = makeMaterial('#30283a')
  const hairMat = makeMaterial(selection.color_hex)

  const addMesh = (
    geometry: THREE.BufferGeometry,
    material: THREE.Material,
    x: number,
    y: number,
    z: number,
    sx = 1,
    sy = 1,
    sz = 1,
  ) => {
    const mesh = new THREE.Mesh(geometry, material)
    mesh.position.set(x, y, z)
    mesh.scale.set(sx, sy, sz)
    root.add(mesh)
    return mesh
  }

  // --- body（胴体・腕・脚）: 常に表示 ---
  // VRChat風：頭身比を下げ、体を小さく丸く
  addMesh(new THREE.CapsuleGeometry(0.3, 0.55, 16, 32), outfit, 0, 0.55, 0, selection.body === 2 ? 0.7 : selection.body === 3 ? 1.0 : 0.85, 1, 0.6)
  addMesh(new THREE.CapsuleGeometry(0.08, 0.38, 8, 20), skin, -0.38, 0.7, 0).rotation.z = -0.55
  addMesh(new THREE.CapsuleGeometry(0.08, 0.38, 8, 20), skin, 0.38, 0.7, 0).rotation.z = 0.55
  addMesh(new THREE.CapsuleGeometry(0.1, 0.38, 8, 20), dark, -0.16, 0.16, 0)
  addMesh(new THREE.CapsuleGeometry(0.1, 0.38, 8, 20), dark, 0.16, 0.16, 0)

  // --- face（頭・目・口）: 常に表示 ---
  // VRChat風：頭を大きく、目を大きく、頬を赤く、ハイライトを入れる
  addMesh(new THREE.SphereGeometry(0.62, 48, 36), skin, 0, 2.15, 0, selection.face === 2 ? 0.75 : selection.face === 3 ? 1.0 : 0.95, 1.25, 1.0)
  const eyeScale = selection.face === 3 ? 1.8 : selection.face === 2 ? 1.0 : 1.4
  for (const x of [-0.22, 0.22]) addMesh(new THREE.SphereGeometry(0.11, 32, 24), dark, x, 2.18, 0.5, eyeScale, eyeScale, 1)
  // 目ハイライト（可愛さのポイント）
  for (const x of [-0.22, 0.22]) addMesh(new THREE.SphereGeometry(0.04, 14, 12), new THREE.MeshBasicMaterial({ color: '#ffffff' }), x - 0.02, 2.19, 0.53, 0.5, 0.5, 0.5)
  addMesh(new THREE.SphereGeometry(0.12, 32, 24), makeMaterial('#e88c91'), 0, selection.face === 2 ? 2.0 : 2.02, 0.55, selection.face === 3 ? 2.1 : 1.7, selection.face === 2 ? 0.35 : 0.8, 0.8)
  // 頬（赤らめ）
  for (const x of [-0.29, 0.29]) addMesh(new THREE.SphereGeometry(0.09, 24, 18), makeMaterial('#ffb3c1'), x, 2.05, 0.46, 1.2, 1.0, 1.0)

  // --- hair（髪）: 常に表示 + 選択IDで変化 ---
  // ボリューム感のある髪
  addMesh(new THREE.SphereGeometry(0.64, 40, 28, 0, Math.PI * 2, 0, Math.PI * 0.55), hairMat, 0, 2.38, -0.04, 1.2, 1.2, 1.2)
  if (selection.hair === 2) addMesh(new THREE.SphereGeometry(0.26, 28, 22), hairMat, 0.4, 2.05, -0.2, 1.1, 2.4, 1.0)
  if (selection.hair === 3) addMesh(new THREE.SphereGeometry(0.28, 28, 22), hairMat, -0.44, 1.9, -0.16, 1.1, 2.7, 1.0)
  if (selection.hair === 4) {
    // ツインテール風：左右にボリューム
    addMesh(new THREE.SphereGeometry(0.24, 24, 20), hairMat, 0.38, 2.0, -0.12, 1.1, 2.1, 1.0)
    addMesh(new THREE.SphereGeometry(0.24, 24, 20), hairMat, -0.38, 2.0, -0.12, 1.1, 2.1, 1.0)
  }
  if (selection.hair === 5) {
    // ショートボブ：横に広がる
    addMesh(new THREE.SphereGeometry(0.66, 32, 24, 0, Math.PI * 2, 0, Math.PI * 0.5), hairMat, 0, 2.15, 0.06, 1.3, 1.1, 0.9)
  }

  // --- accessories（アクセサリー）: ID 0 は「なし」 ---
  if (selection.acc_1 === 1) {
    const cap = makeMaterial('#f2a65a')
    // キャップ：より丸く、つばをつける
    addMesh(new THREE.SphereGeometry(0.4, 28, 20, 0, Math.PI * 2, 0, Math.PI / 2), cap, 0, 2.45, 0)
    addMesh(new THREE.CylinderGeometry(0.42, 0.42, 0.03, 32), cap, 0, 2.45, 0.1)
  }
  if (selection.acc_1 === 2) {
    const hp = makeMaterial('#2a2233')
    // ヘッドホン：ヘッドバンド＋イヤーパッド
    addMesh(new THREE.TorusGeometry(0.52, 0.05, 8, 32, Math.PI), hp, 0, 2.05, 0)
    for (const x of [-0.55, 0.55]) addMesh(new THREE.SphereGeometry(0.14, 20, 16), hp, x, 2.05, 0)
  }
  if (selection.acc_1 === 3) {
    const ribbon = makeMaterial('#ff69b4')
    // リボン：頭の上に可愛らしく
    addMesh(new THREE.SphereGeometry(0.16, 20, 16), ribbon, 0, 2.5, 0)
    addMesh(new THREE.CylinderGeometry(0.05, 0.05, 0.12, 16), ribbon, 0, 2.44, 0)
  }
  if (selection.acc_1 === 4) {
    const beret = makeMaterial('#8b4a6b')
    // ベレー帽：頭にふんわり
    addMesh(new THREE.SphereGeometry(0.42, 28, 20, 0, Math.PI * 2, 0, Math.PI / 2), beret, 0, 2.42, -0.05)
    addMesh(new THREE.CylinderGeometry(0.44, 0.44, 0.03, 32), beret, 0, 2.42, 0.05)
  }
  if (selection.acc_2 === 1) {
    // メガネ：丸く可愛らしく
    for (const x of [-0.18, 0.18]) addMesh(new THREE.TorusGeometry(0.09, 0.02, 8, 24), dark, x, 2.08, 0.48)
    addMesh(new THREE.CylinderGeometry(0.02, 0.02, 0.4, 16), dark, 0, 2.08, 0.48).rotation.y = Math.PI / 2
  }
  if (selection.acc_2 === 2) {
    // イヤリング：小さく可愛らしく
    for (const x of [-0.28, 0.28]) addMesh(new THREE.SphereGeometry(0.05, 16, 12), makeMaterial('#ffb3c1'), x, 2.02, 0.15)
  }
  if (selection.acc_2 === 3) {
    const gold = makeMaterial('#f2c75c')
    // ネックレス：胸元に小さく
    addMesh(new THREE.TorusGeometry(0.18, 0.015, 8, 24), gold, 0, 1.55, 0.1)
    addMesh(new THREE.SphereGeometry(0.04, 12, 10), gold, 0, 1.55, 0.28)
  }
  if (selection.acc_2 === 4) {
    const band = makeMaterial('#ff6b6b')
    // リストバンド：両手首に
    for (const x of [-0.45, 0.45]) addMesh(new THREE.TorusGeometry(0.07, 0.03, 8, 20), band, x, 0.75, 0)
  }
}

/**
 * GLB パーツを読み込み、avatar グループに追加する。
 * 読み込みに失敗した場合は false を返し、呼び出し側で手続きモデルにフォールバックする。
 */
async function loadGlbParts(
  avatar: THREE.Group,
  selection: PartsSelection,
  partsUrl: PartsUrlMap,
): Promise<boolean> {
  const loader = new GLTFLoader()
  const categories: Array<'face' | 'body' | 'hair' | 'acc_1' | 'acc_2'> = ['face', 'body', 'hair', 'acc_1', 'acc_2']
  let loaded = 0

  for (const cat of categories) {
    const url = partsUrl[cat]
    if (!url) continue
    const id = selection[cat]
    if (id <= 0) continue

    try {
      const gltf = await loader.loadAsync(url)
      const model = gltf.scene.clone()
      model.scale.setScalar(1.0)
      model.position.set(0, 0, 0)
      avatar.add(model)
      loaded++
    } catch {
      // 個別パーツの読み込み失敗は無視し、手続きモデルで補完
    }
  }

  return loaded > 0
}

/** 色を変更できる部位。VRoid Studio のマテリアル名（例: Tops_01_CLOTH）で判定する。 */
export type ColorSlot = 'hair' | 'eye' | 'skin' | 'top' | 'bottom' | 'shoes'
const MATERIAL_PATTERNS: Record<ColorSlot, RegExp> = {
  hair: /hair/i,
  eye: /eyeiris|_iris/i,
  skin: /skin/i,
  top: /tops|onepiece|onepice|outer|jacket|coat/i,
  bottom: /bottoms|skirt|pants/i,
  shoes: /shoes|boots/i,
}
const SLOTS = Object.keys(MATERIAL_PATTERNS) as ColorSlot[]

type Tintable = THREE.Material & { color?: THREE.Color; shadeColorFactor?: THREE.Color }

/**
 * 部位ごとの色を適用する。テクスチャに乗算されるため、白っぽい部位ほど指定色に近くなる。
 * 未指定の部位はモデル本来の色に戻す。
 */
function applyColors(vrm: VRM, sel: PartsSelection) {
  const colors: Record<ColorSlot, string | undefined> = {
    hair: sel.color_hex,
    eye: sel.eye_hex,
    skin: sel.skin_hex,
    top: sel.top_hex,
    bottom: sel.bottom_hex,
    shoes: sel.shoes_hex,
  }
  vrm.scene.traverse((object) => {
    if (!(object instanceof THREE.Mesh)) return
    const materials = Array.isArray(object.material) ? object.material : [object.material]
    for (const material of materials) {
      const slot = SLOTS.find((s) => MATERIAL_PATTERNS[s].test(material.name))
      if (!slot) continue
      const target = material as Tintable
      const saved = material.userData as { origColor?: THREE.Color; origShade?: THREE.Color }
      if (target.color && !saved.origColor) saved.origColor = target.color.clone()
      if (target.shadeColorFactor && !saved.origShade) saved.origShade = target.shadeColorFactor.clone()
      const hex = colors[slot]
      if (hex) {
        target.color?.set(hex)
        target.shadeColorFactor?.set(hex).multiplyScalar(0.7)
      } else {
        if (saved.origColor) target.color?.copy(saved.origColor)
        if (saved.origShade) target.shadeColorFactor?.copy(saved.origShade)
      }
    }
  })
}

/** モデルに含まれる色変更可能な部位（UI で無効表示に使う） */
export function detectColorSlots(vrm: VRM): ColorSlot[] {
  const found = new Set<ColorSlot>()
  vrm.scene.traverse((object) => {
    if (!(object instanceof THREE.Mesh)) return
    const materials = Array.isArray(object.material) ? object.material : [object.material]
    for (const m of materials) for (const s of SLOTS) if (MATERIAL_PATTERNS[s].test(m.name)) found.add(s)
  })
  return SLOTS.filter((s) => found.has(s))
}

// ------------------------------------------------------------
// アクセサリー（VRM の骨に取り付ける手続きモデル）
// ------------------------------------------------------------

/** 頭につけるアクセサリー（acc_1）。0 = なし */
export const HEAD_ACCESSORIES = [
  { id: 1, name: 'キャップ' },
  { id: 2, name: 'ヘッドホン' },
  { id: 3, name: 'リボン' },
  { id: 4, name: 'ベレー帽' },
  { id: 5, name: 'ネコミミ' },
  { id: 6, name: 'ティアラ' },
]
/** 顔・体につけるアクセサリー（acc_2）。0 = なし */
export const BODY_ACCESSORIES = [
  { id: 1, name: 'メガネ' },
  { id: 2, name: 'イヤリング' },
  { id: 3, name: 'ネックレス' },
  { id: 4, name: 'リストバンド' },
  { id: 5, name: 'チョーカー' },
  { id: 6, name: 'サングラス' },
]

type Anchor = 'head' | 'neck' | 'chest' | 'leftHand' | 'rightHand' | 'leftLowerArm' | 'rightLowerArm' | 'leftEye' | 'rightEye'
type AnchorInfo = { node: THREE.Object3D; inv: THREE.Matrix4; pos: THREE.Vector3 }
/** 立ち姿（レストポーズ）時の骨の位置。アバターグループ座標系（+Z が正面、+Y が上）。 */
type Rig = { bones: Partial<Record<Anchor, AnchorInfo>>; height: number; headR: number }

/** レストポーズで骨の位置を記録する。アクセサリー配置の基準に使う。 */
function buildRig(vrm: VRM, avatar: THREE.Group): Rig {
  vrm.update(0)
  avatar.updateMatrixWorld(true)
  const toAvatar = avatar.matrixWorld.clone().invert()
  const h = vrm.humanoid
  const sources: Record<Anchor, THREE.Object3D | null> = {
    head: h.getRawBoneNode('head'),
    neck: h.getRawBoneNode('neck'),
    chest: h.getRawBoneNode('upperChest') ?? h.getRawBoneNode('chest') ?? h.getRawBoneNode('spine'),
    leftHand: h.getRawBoneNode('leftHand'),
    rightHand: h.getRawBoneNode('rightHand'),
    leftLowerArm: h.getRawBoneNode('leftLowerArm'),
    rightLowerArm: h.getRawBoneNode('rightLowerArm'),
    leftEye: h.getRawBoneNode('leftEye'),
    rightEye: h.getRawBoneNode('rightEye'),
  }
  const bones: Rig['bones'] = {}
  for (const [key, node] of Object.entries(sources) as [Anchor, THREE.Object3D | null][]) {
    if (!node) continue
    const m = toAvatar.clone().multiply(node.matrixWorld)
    bones[key] = { node, inv: m.clone().invert(), pos: new THREE.Vector3().setFromMatrixPosition(m) }
  }
  const box = new THREE.Box3().setFromObject(vrm.scene).applyMatrix4(toAvatar)
  const height = Math.max(0.3, box.max.y - box.min.y)
  return { bones, height, headR: height * 0.072 }
}

/** アバター座標系で組んだ object を、レストポーズを基準に骨の子として取り付ける */
function attachToBone(rig: Rig, anchor: Anchor, object: THREE.Object3D): THREE.Object3D | null {
  const bone = rig.bones[anchor]
  if (!bone) return null
  object.updateMatrix()
  bone.inv.clone().multiply(object.matrix).decompose(object.position, object.quaternion, object.scale)
  bone.node.add(object)
  return object
}

/** 選択中のアクセサリーを生成して骨に取り付ける。生成したオブジェクトを返す（破棄用）。 */
function buildVrmAccessories(rig: Rig, sel: PartsSelection): THREE.Object3D[] {
  const r = rig.headR
  const head = rig.bones.head?.pos
  if (!head) return []
  const mat = (fallback: string, opts: THREE.MeshStandardMaterialParameters = {}) =>
    new THREE.MeshStandardMaterial({ color: sel.acc_hex || fallback, roughness: 0.55, ...opts })
  const fixed = (color: string, opts: THREE.MeshStandardMaterialParameters = {}) =>
    new THREE.MeshStandardMaterial({ color, roughness: 0.4, ...opts })
  const mesh = (geo: THREE.BufferGeometry, material: THREE.Material, x = 0, y = 0, z = 0) => {
    const m = new THREE.Mesh(geo, material)
    m.position.set(x, y, z)
    return m
  }
  // 頭の中心と目の高さ（目の骨があれば使う）
  const center = head.clone().add(new THREE.Vector3(0, r * 0.95, 0))
  const le = rig.bones.leftEye?.pos
  const re = rig.bones.rightEye?.pos
  const eye = le && re ? le.clone().add(re).multiplyScalar(0.5) : center.clone().add(new THREE.Vector3(0, -r * 0.2, r * 0.55))
  const eyeHalf = le && re ? Math.max(r * 0.25, Math.abs(le.x - re.x) / 2) : r * 0.33
  const faceFront = eye.z + r * 0.42

  const created: THREE.Object3D[] = []
  const add = (anchor: Anchor, group: THREE.Group) => {
    if (attachToBone(rig, anchor, group)) created.push(group)
  }

  // --- 頭（acc_1） ---
  const g = new THREE.Group()
  g.position.copy(center)
  switch (sel.acc_1) {
    case 1: { // キャップ
      const m = mat('#f2a65a')
      const crown = mesh(new THREE.SphereGeometry(r * 1.22, 32, 16, 0, Math.PI * 2, 0, Math.PI / 2), m, 0, r * 0.25, -r * 0.05)
      crown.scale.y = 0.85
      const brim = mesh(new THREE.CylinderGeometry(r * 0.75, r * 0.75, r * 0.07, 32), m, 0, r * 0.28, r * 0.95)
      brim.scale.z = 0.8
      brim.rotation.x = 0.12
      g.add(crown, brim)
      break
    }
    case 2: { // ヘッドホン
      const m = mat('#2a2233')
      const band = mesh(new THREE.TorusGeometry(r * 1.25, r * 0.08, 10, 40, Math.PI), m, 0, -r * 0.05, 0)
      g.add(band)
      for (const sx of [-1, 1]) {
        const cup = mesh(new THREE.CylinderGeometry(r * 0.38, r * 0.38, r * 0.28, 24), m, sx * r * 1.18, -r * 0.2, 0)
        cup.rotation.z = Math.PI / 2
        g.add(cup)
      }
      break
    }
    case 3: { // リボン
      const m = mat('#ff69b4')
      const bow = new THREE.Group()
      for (const sx of [-1, 1]) {
        const loop = mesh(new THREE.SphereGeometry(r * 0.28, 20, 14), m, sx * r * 0.3, 0, 0)
        loop.scale.set(1.3, 0.9, 0.45)
        bow.add(loop)
      }
      bow.add(mesh(new THREE.SphereGeometry(r * 0.13, 14, 10), m))
      bow.position.set(r * 0.7, r * 0.85, -r * 0.1)
      bow.rotation.z = -0.4
      g.add(bow)
      break
    }
    case 4: { // ベレー帽
      const m = mat('#8b4a6b')
      const top = mesh(new THREE.SphereGeometry(r * 1.32, 32, 18), m, -r * 0.1, r * 0.8, -r * 0.05)
      top.scale.y = 0.42
      top.rotation.z = 0.18
      g.add(top, mesh(new THREE.CylinderGeometry(r * 0.05, r * 0.07, r * 0.2, 10), m, -r * 0.05, r * 1.35, 0))
      break
    }
    case 5: { // ネコミミ
      const m = mat('#3a3040')
      const inner = fixed('#ffb3c1')
      for (const sx of [-1, 1]) {
        const ear = new THREE.Group()
        const outer = mesh(new THREE.ConeGeometry(r * 0.36, r * 0.7, 16), m)
        outer.scale.z = 0.45
        const pink = mesh(new THREE.ConeGeometry(r * 0.22, r * 0.45, 16), inner, 0, -r * 0.08, r * 0.08)
        pink.scale.z = 0.3
        ear.add(outer, pink)
        ear.position.set(sx * r * 0.62, r * 1.05, -r * 0.05)
        ear.rotation.z = -sx * 0.35
        g.add(ear)
      }
      break
    }
    case 6: { // ティアラ
      const m = mat('#f2c75c', { metalness: 0.7, roughness: 0.3 })
      const ring = mesh(new THREE.TorusGeometry(r * 0.8, r * 0.05, 8, 40, Math.PI), m, 0, r * 0.75, r * 0.05)
      ring.rotation.x = -Math.PI / 2 + 0.35
      ring.rotation.z = Math.PI
      g.add(ring)
      for (let i = -2; i <= 2; i++) {
        const a = (i / 2) * 0.9
        const spike = mesh(new THREE.ConeGeometry(r * 0.08, r * (i === 0 ? 0.42 : 0.26), 8), m)
        spike.position.set(Math.sin(a) * r * 0.8, r * 0.95, Math.cos(a) * r * 0.75)
        g.add(spike)
      }
      g.add(mesh(new THREE.SphereGeometry(r * 0.08, 12, 10), fixed('#7fd4ff', { metalness: 0.2, roughness: 0.1 }), 0, r * 0.95, r * 0.88))
      break
    }
  }
  if (g.children.length) add('head', g)

  // --- 顔・体（acc_2） ---
  switch (sel.acc_2) {
    case 1:
    case 6: { // メガネ / サングラス
      const frame = mat(sel.acc_2 === 6 ? '#111111' : '#30283a', { metalness: 0.3 })
      const gl = new THREE.Group()
      gl.position.set(eye.x, eye.y, faceFront)
      for (const sx of [-1, 1]) {
        gl.add(mesh(new THREE.TorusGeometry(r * 0.22, r * 0.025, 8, 28), frame, sx * eyeHalf, 0, 0))
        if (sel.acc_2 === 6) {
          const lens = mesh(new THREE.CircleGeometry(r * 0.21, 28), fixed('#1a1a24', { transparent: true, opacity: 0.75 }), sx * eyeHalf, 0, 0)
          gl.add(lens)
        }
        const temple = mesh(new THREE.CylinderGeometry(r * 0.02, r * 0.02, r * 0.75, 6), frame, sx * (eyeHalf + r * 0.24), 0, -r * 0.37)
        temple.rotation.x = Math.PI / 2
        gl.add(temple)
      }
      const bridge = mesh(new THREE.CylinderGeometry(r * 0.02, r * 0.02, Math.max(r * 0.05, eyeHalf * 2 - r * 0.44), 6), frame)
      bridge.rotation.z = Math.PI / 2
      gl.add(bridge)
      add('head', gl)
      break
    }
    case 2: { // イヤリング
      const m = mat('#f2c75c', { metalness: 0.7, roughness: 0.3 })
      const er = new THREE.Group()
      er.position.copy(center)
      for (const sx of [-1, 1]) {
        er.add(mesh(new THREE.TorusGeometry(r * 0.06, r * 0.015, 6, 16), m, sx * r * 0.9, -r * 0.55, 0))
        er.add(mesh(new THREE.SphereGeometry(r * 0.07, 12, 10), fixed('#ffb3c1'), sx * r * 0.9, -r * 0.68, 0))
      }
      add('head', er)
      break
    }
    case 3: { // ネックレス
      const neck = rig.bones.neck?.pos ?? head
      const m = mat('#f2c75c', { metalness: 0.7, roughness: 0.3 })
      const nl = new THREE.Group()
      nl.position.set(neck.x, neck.y - r * 0.15, neck.z + r * 0.05)
      const chain = mesh(new THREE.TorusGeometry(r * 0.5, r * 0.025, 6, 40), m)
      chain.rotation.x = Math.PI / 2 - 0.5
      nl.add(chain, mesh(new THREE.SphereGeometry(r * 0.09, 12, 10), fixed('#ff6b9a', { roughness: 0.2 }), 0, -r * 0.24, r * 0.47))
      add('chest', nl)
      break
    }
    case 4: { // リストバンド
      const m = mat('#ff6b6b')
      for (const side of ['left', 'right'] as const) {
        const hand = rig.bones[`${side}Hand`]?.pos
        const fore = rig.bones[`${side}LowerArm`]?.pos
        if (!hand || !fore) continue
        const dir = hand.clone().sub(fore).normalize()
        const band = new THREE.Group()
        band.position.copy(hand.clone().addScaledVector(dir, -r * 0.25))
        band.quaternion.setFromUnitVectors(new THREE.Vector3(0, 0, 1), dir)
        band.add(mesh(new THREE.TorusGeometry(r * 0.28, r * 0.09, 10, 24), m))
        add(`${side}LowerArm`, band)
      }
      break
    }
    case 5: { // チョーカー
      const neck = rig.bones.neck?.pos ?? head
      const m = mat('#2a2233')
      const ch = new THREE.Group()
      ch.position.set(neck.x, neck.y + (head.y - neck.y) * 0.4, neck.z)
      const ring = mesh(new THREE.TorusGeometry(r * 0.4, r * 0.06, 8, 32), m)
      ring.rotation.x = Math.PI / 2
      ch.add(ring, mesh(new THREE.SphereGeometry(r * 0.08, 12, 10), fixed('#f2c75c', { metalness: 0.7 }), 0, -r * 0.05, r * 0.44))
      add('neck', ch)
      break
    }
  }
  return created
}

function disposeAccessories(objects: THREE.Object3D[]) {
  for (const object of objects) {
    object.removeFromParent()
    object.traverse((child) => {
      if (child instanceof THREE.Mesh) {
        child.geometry.dispose()
        ;(Array.isArray(child.material) ? child.material : [child.material]).forEach((m) => m.dispose())
      }
    })
  }
}

/**
 * face ID → VRM 標準表情の候補名（VRM1.0 名 → VRM0 名の順で探す）。
 * VRoid Studio の VRM0 書き出しでは joy/fun/sorrow、VRM1.0 では happy/relaxed/sad になる。
 */
const EXPRESSION_BY_FACE: Record<number, string[] | undefined> = {
  1: undefined, // ニュートラル
  2: ['happy', 'joy'],
  3: ['relaxed', 'fun'],
  4: ['surprised', 'surprise'],
  5: ['sad', 'sorrow'],
}
const MANAGED_EXPRESSIONS = ['happy', 'joy', 'relaxed', 'fun', 'surprised', 'surprise', 'sad', 'sorrow', 'angry']

/** 選択中の表情だけを適用し、それ以外の表情をリセットする。 */
function applyExpression(vrm: VRM, faceId: number) {
  const mgr = vrm.expressionManager as
    | (NonNullable<VRM['expressionManager']> & { expressionMap?: Record<string, unknown> })
    | undefined
  if (!mgr) return
  for (const name of MANAGED_EXPRESSIONS) {
    try { mgr.setValue(name, 0) } catch { /* 表情が無いモデル */ }
  }
  const candidates = EXPRESSION_BY_FACE[faceId] ?? []
  const map = mgr.expressionMap
  for (const name of candidates) {
    if (map && !(name in map)) continue
    try { mgr.setValue(name, 0.85) } catch { /* ignore */ }
    break
  }
}

/** VRM を読み込む。失敗時は null。 */
async function loadVrm(url: string): Promise<VRM | null> {
  const loader = new GLTFLoader()
  loader.register((parser) => new VRMLoaderPlugin(parser))
  try {
    const gltf = await loader.loadAsync(url)
    const vrm = gltf.userData.vrm as VRM | undefined
    if (!vrm) return null
    VRMUtils.removeUnnecessaryVertices(gltf.scene)
    VRMUtils.combineSkeletons(gltf.scene)
    VRMUtils.rotateVRM0(vrm) // VRM0.x モデルを +Z（カメラ側）向きに揃える
    vrm.scene.traverse((object) => {
      object.frustumCulled = false
    })
    return vrm
  } catch {
    return null
  }
}

/** T ポーズを自然な立ち姿へ。腕を下ろし、肘を軽く曲げる。 */
function applyRestPose(vrm: VRM) {
  const h = vrm.humanoid
  const set = (bone: Parameters<typeof h.getNormalizedBoneNode>[0], x: number, y: number, z: number) => {
    h.getNormalizedBoneNode(bone)?.rotation.set(x, y, z)
  }
  set('leftUpperArm', 0, 0, -1.2)
  set('rightUpperArm', 0, 0, 1.2)
  set('leftLowerArm', 0, -0.25, 0)
  set('rightLowerArm', 0, 0.25, 0)
}

// ------------------------------------------------------------
// モーション（待機＋ダンス）
// ------------------------------------------------------------

/** ダンスの種類 */
export type DanceId = 'sway' | 'step' | 'wave' | 'clap' | 'cheer' | 'groove'
export const DANCES: { id: DanceId; name: string }[] = [
  { id: 'sway', name: 'ゆらゆら' },
  { id: 'step', name: 'サイドステップ' },
  { id: 'wave', name: '手を振る' },
  { id: 'clap', name: 'ハンズアップ' },
  { id: 'cheer', name: '応援' },
  { id: 'groove', name: 'ノリノリ' },
]

type PoseBone =
  | 'hips' | 'spine' | 'chest' | 'neck' | 'head'
  | 'leftUpperArm' | 'rightUpperArm' | 'leftLowerArm' | 'rightLowerArm' | 'leftHand' | 'rightHand'
  | 'leftUpperLeg' | 'rightUpperLeg' | 'leftLowerLeg' | 'rightLowerLeg'
type Pose = Partial<Record<PoseBone, [number, number, number]>> & { hipsY?: number }
const POSE_BONES: PoseBone[] = [
  'hips', 'spine', 'chest', 'neck', 'head', 'leftUpperArm', 'rightUpperArm', 'leftLowerArm', 'rightLowerArm',
  'leftHand', 'rightHand', 'leftUpperLeg', 'rightUpperLeg', 'leftLowerLeg', 'rightLowerLeg',
]

/** 待機姿勢（呼吸・首の揺れ）。正規化ボーン空間: +Z 正面。 */
function idlePose(t: number): Pose {
  const breath = Math.sin(t * 1.6)
  return {
    chest: [breath * 0.015, 0, 0],
    neck: [0, Math.sin(t * 0.5) * 0.08, Math.sin(t * 0.37) * 0.03],
    leftUpperArm: [0, 0, -1.2 + breath * 0.02],
    rightUpperArm: [0, 0, 1.2 - breath * 0.02],
    leftLowerArm: [0, -0.25, 0],
    rightLowerArm: [0, 0.25, 0],
  }
}

/**
 * ダンスごとの「待機姿勢からの差分」。
 * 腕: z で上下（左は +、右は − で上がる）、x で前後（− が前）。肘: y で前に曲がる（左 −、右 +）。
 * 脚: x が − で前へ、膝は + で曲がる。hipsY で上下動（メートル）。
 */
function dancePose(id: DanceId, t: number): Pose {
  const beat = (bpm: number) => (t * bpm) / 60 * Math.PI * 2
  switch (id) {
    case 'sway': { // ゆったり左右に揺れる
      const b = beat(80) / 2
      const s = Math.sin(b)
      return {
        hips: [0, s * 0.08, s * 0.06],
        spine: [0, 0, -s * 0.05],
        chest: [0, -s * 0.06, -s * 0.05],
        head: [0, s * 0.1, -s * 0.08],
        leftUpperArm: [Math.sin(b + 0.6) * 0.15, 0, 0.12 + s * 0.08],
        rightUpperArm: [-Math.sin(b + 0.6) * 0.15, 0, -0.12 + s * 0.08],
        leftLowerArm: [0, -0.25, 0],
        rightLowerArm: [0, 0.25, 0],
        leftUpperLeg: [0, 0, s > 0 ? s * 0.05 : 0],
        rightUpperLeg: [0, 0, s < 0 ? s * 0.05 : 0],
        hipsY: -Math.abs(s) * 0.012,
      }
    }
    case 'step': { // 左右にステップ、膝でリズム
      const b = beat(108)
      const side = Math.sin(b / 2)
      const bounce = Math.abs(Math.sin(b / 2))
      const lLift = Math.max(0, -Math.sin(b / 2))
      const rLift = Math.max(0, Math.sin(b / 2))
      return {
        hips: [0, side * 0.12, side * 0.05],
        chest: [0.05, -side * 0.1, -side * 0.04],
        head: [0, side * 0.08, side * 0.05],
        leftUpperArm: [-0.25 - side * 0.3, 0, 0.1],
        rightUpperArm: [-0.25 + side * 0.3, 0, -0.1],
        leftLowerArm: [0, -0.7, 0],
        rightLowerArm: [0, 0.7, 0],
        leftUpperLeg: [-lLift * 0.45, 0, lLift * 0.08],
        rightUpperLeg: [-rLift * 0.45, 0, -rLift * 0.08],
        leftLowerLeg: [lLift * 0.8, 0, 0],
        rightLowerLeg: [rLift * 0.8, 0, 0],
        hipsY: -(1 - bounce) * 0.03,
      }
    }
    case 'wave': { // 右手を振る
      const b = beat(150)
      const s = Math.sin(t * 1.2)
      return {
        hips: [0, 0, s * 0.03],
        chest: [0, -0.12, -0.04],
        head: [0, -0.1, 0.06 + s * 0.04],
        rightUpperArm: [-0.3, 0, -1.3],
        rightLowerArm: [0, -0.25, -1.4 + Math.sin(b) * 0.35],
        rightHand: [0, 0, Math.sin(b) * 0.2],
        leftUpperArm: [0, 0, 0.05],
      }
    }
    case 'clap': { // 両手を上げてリズムに乗る（ハンズアップ）
      const b = beat(120)
      const open = (Math.sin(b) + 1) / 2 // 0 で手が合う
      const bounce = Math.abs(Math.sin(b / 2))
      return {
        chest: [0.04, 0, 0],
        head: [Math.sin(b) * 0.04, 0, 0],
        leftUpperArm: [-0.85, 0, 0.15 + open * 0.15],
        rightUpperArm: [-0.85, 0, -0.15 - open * 0.15],
        leftLowerArm: [0, -1.25 + open * 0.3, 0],
        rightLowerArm: [0, 1.25 - open * 0.3, 0],
        leftUpperLeg: [-0.12 * (1 - bounce), 0, 0],
        rightUpperLeg: [-0.12 * (1 - bounce), 0, 0],
        leftLowerLeg: [0.25 * (1 - bounce), 0, 0],
        rightLowerLeg: [0.25 * (1 - bounce), 0, 0],
        hipsY: -(1 - bounce) * 0.025,
      }
    }
    case 'cheer': { // 腕を交互に突き上げて跳ねる
      const b = beat(126)
      const l = (Math.sin(b) + 1) / 2
      const r = 1 - l
      const hop = Math.max(0, Math.sin(b * 2))
      return {
        chest: [-0.06, Math.sin(b) * 0.08, 0],
        head: [-0.08, Math.sin(b) * 0.06, 0],
        leftUpperArm: [-0.2, 0, 1.2 + l * 1.6],
        rightUpperArm: [-0.2, 0, -1.2 - r * 1.6],
        leftLowerArm: [0, -0.9 * (1 - l), 0],
        rightLowerArm: [0, 0.9 * (1 - r), 0],
        leftUpperLeg: [-0.15 * (1 - hop), 0, 0.04],
        rightUpperLeg: [-0.15 * (1 - hop), 0, -0.04],
        leftLowerLeg: [0.3 * (1 - hop), 0, 0],
        rightLowerLeg: [0.3 * (1 - hop), 0, 0],
        hipsY: hop * 0.04 - (1 - hop) * 0.03,
      }
    }
    case 'groove': { // 体全体でリズムに乗る
      const b = beat(116)
      const s = Math.sin(b)
      const s2 = Math.sin(b / 2)
      const down = (1 - Math.cos(b)) / 2
      return {
        hips: [0, s2 * 0.2, s2 * 0.08],
        spine: [0.05 * down, -s2 * 0.08, -s2 * 0.06],
        chest: [0.06 * down, -s2 * 0.12, -s2 * 0.06],
        neck: [0.12 * down - 0.04, 0, 0],
        head: [0, s2 * 0.1, s2 * 0.1],
        leftUpperArm: [-0.35 - s * 0.25, 0, 0.15 + s2 * 0.1],
        rightUpperArm: [-0.35 + s * 0.25, 0, -0.15 + s2 * 0.1],
        leftLowerArm: [0, -0.9 - s * 0.2, 0],
        rightLowerArm: [0, 0.9 - s * 0.2, 0],
        leftUpperLeg: [-0.25 * down, 0, 0.05],
        rightUpperLeg: [-0.25 * down, 0, -0.05],
        leftLowerLeg: [0.5 * down, 0, 0],
        rightLowerLeg: [0.5 * down, 0, 0],
        hipsY: -down * 0.05,
      }
    }
  }
}

/** モーションの状態（ダンスの切り替えをなめらかにフェードする） */
type MotionState = { current: DanceId | null; weight: number; hipsBaseY: number | null }

function updateMotion(vrm: VRM, state: MotionState, target: DanceId | null, t: number, dt: number) {
  // 別のダンスへは一度フェードアウトしてから切り替える
  if (state.current !== target) {
    state.weight = Math.max(0, state.weight - dt / 0.35)
    if (state.weight === 0) state.current = target
  } else if (state.current) {
    state.weight = Math.min(1, state.weight + dt / 0.5)
  }
  const w = state.weight * state.weight * (3 - 2 * state.weight) // smoothstep
  const base = idlePose(t)
  const dance = state.current ? dancePose(state.current, t) : {}
  const h = vrm.humanoid
  for (const name of POSE_BONES) {
    const node = h.getNormalizedBoneNode(name === 'chest' ? (h.getNormalizedBoneNode('chest') ? 'chest' : 'spine') : name)
    if (!node) continue
    const a = base[name] ?? [0, 0, 0]
    const d = dance[name] ?? [0, 0, 0]
    node.rotation.set(a[0] + d[0] * w, a[1] + d[1] * w, a[2] + d[2] * w)
  }
  const hips = h.getNormalizedBoneNode('hips')
  if (hips) {
    if (state.hipsBaseY === null) state.hipsBaseY = hips.position.y
    hips.position.y = state.hipsBaseY + (dance.hipsY ?? 0) * w
  }
  // 約4秒ごとに0.15秒のまばたき
  const phase = t % 4
  vrm.expressionManager?.setValue('blink', phase < 0.15 ? Math.sin((phase / 0.15) * Math.PI) : 0)
}

/** 読み込んだモデルの身長に合わせてカメラと注視点を調整する */
function fitCameraToModel(vrm: VRM, camera: THREE.PerspectiveCamera, controls: OrbitControls | null) {
  const box = new THREE.Box3().setFromObject(vrm.scene)
  const height = Math.max(0.3, box.max.y - box.min.y)
  const centerX = (box.min.x + box.max.x) / 2
  if (controls) controls.target.set(centerX, height * 0.55, 0)
  camera.position.set(centerX, height * 0.6, height * 2.4)
  controls?.update()
}

/**
 * 共有アバターコンポーネント。
 * メイキング画面のプレビューとAR召喚画面の描画をこれ一本に統一する。
 */
export function Avatar({
  selection,
  className,
  background = '#17151e',
  interactive = true,
  animate = true,
  position = [0, 0, -2],
  rotation = [0, 0, 0],
  scale = 1,
  partsUrl,
  vrmUrl = DEFAULT_VRM_URL,
  isDancing = false,
  dance,
  preserveDrawing = false,
  onModelInfo,
  ariaLabel = '3D character preview',
}: AvatarProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const selectionRef = useRef(selection)
  selectionRef.current = selection
  const positionRef = useRef(position)
  positionRef.current = position
  const rotationRef = useRef(rotation)
  rotationRef.current = rotation
  const scaleRef = useRef(scale)
  scaleRef.current = scale
  const animateRef = useRef(animate)
  animateRef.current = animate
  const danceRef = useRef<DanceId | null>(null)
  danceRef.current = dance ?? (isDancing ? 'groove' : null)
  const avatarRef = useRef<THREE.Group | null>(null)
  const vrmRef = useRef<VRM | null>(null)
  const modelKindRef = useRef<'vrm' | 'glb' | 'procedural' | 'none'>('none')
  const rigRef = useRef<Rig | null>(null)
  const accessoriesRef = useRef<THREE.Object3D[]>([])
  const [modelLoaded, setModelLoaded] = useState(false)
  // 呼び出し側が毎回新しいオブジェクトを渡しても、内容が変わったときだけ再適用する
  const selectionKey = JSON.stringify(selection)

  // シーン・モデルの構築。背景・操作方法・モデルURLが変わるときだけ再構築する。
  // 位置・回転・スケール・表情・髪色の変更ではモデルを再読み込みしない。
  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const scene = new THREE.Scene()
    const isAr = background === null
    if (!isAr) scene.background = new THREE.Color(background)
    const camera = new THREE.PerspectiveCamera(35, 1, 0.1, 100)
    if (isAr) {
      // ARモード：カメラを少し上から見下ろす角度で配置（足元中心モデルに合わせる）
      camera.position.set(0, 1.6, 3.5)
      camera.lookAt(0, 1.0, 0)
    } else {
      camera.position.set(0, 1.25, 5.8)
    }
    const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: isAr, preserveDrawingBuffer: preserveDrawing })
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 3))
    renderer.outputColorSpace = THREE.SRGBColorSpace
    renderer.toneMapping = THREE.ACESFilmicToneMapping
    renderer.toneMappingExposure = 1.15

    let controls: OrbitControls | null = null
    if (interactive && !isAr) {
      controls = new OrbitControls(camera, renderer.domElement)
      controls.enableDamping = true
      controls.enabled = true
      controls.target.set(0, 1.05, 0)
      controls.minDistance = 2
      controls.maxDistance = 8
    }

    scene.add(new THREE.HemisphereLight(0xe8dcff, 0x332840, 2))
    const keyLight = new THREE.DirectionalLight(0xffe3d1, 3)
    keyLight.position.set(3, 5, 4)
    scene.add(keyLight)
    const fill = new THREE.PointLight(0xa78bfa, 18, 12)
    fill.position.set(-3, 2, 1)
    scene.add(fill)

    if (!isAr) {
      const floor = new THREE.Mesh(
        new THREE.CircleGeometry(2.2, 64),
        new THREE.MeshBasicMaterial({ color: '#262230' }),
      )
      floor.rotation.x = -Math.PI / 2
      floor.position.y = -0.03
      scene.add(floor)
    }

    const avatar = new THREE.Group()
    avatarRef.current = avatar
    scene.add(avatar)

    // 読み込み優先順位: VRM（人型モデル）→ GLB パーツ → 手続きモデル
    let cancelled = false
    let loadedVrm: VRM | null = null
    const clearChildren = () => {
      for (const child of [...avatar.children]) {
        avatar.remove(child)
        disposeChildren(child)
      }
    }
    const buildFallback = () => {
      if (partsUrl) {
        modelKindRef.current = 'glb'
        loadGlbParts(avatar, selectionRef.current, partsUrl).then((ok) => {
          if (cancelled) return
          if (!ok) {
            clearChildren()
            modelKindRef.current = 'procedural'
            buildProceduralAvatar(avatar, selectionRef.current)
          }
          setModelLoaded(true)
        })
      } else {
        modelKindRef.current = 'procedural'
        buildProceduralAvatar(avatar, selectionRef.current)
        setModelLoaded(true)
      }
    }
    if (vrmUrl) {
      loadVrm(vrmUrl).then((loaded) => {
        if (cancelled) {
          if (loaded) VRMUtils.deepDispose(loaded.scene)
          return
        }
        if (!loaded) {
          buildFallback()
          return
        }
        loadedVrm = loaded
        vrmRef.current = loaded
        modelKindRef.current = 'vrm'
        applyRestPose(loaded)
        applyColors(loaded, selectionRef.current)
        applyExpression(loaded, selectionRef.current.face)
        avatar.add(loaded.scene)
        if (!isAr) fitCameraToModel(loaded, camera, controls)
        rigRef.current = buildRig(loaded, avatar)
        accessoriesRef.current = buildVrmAccessories(rigRef.current, selectionRef.current)
        onModelInfo?.({ colorSlots: detectColorSlots(loaded) })
        setModelLoaded(true)
      })
    } else {
      buildFallback()
    }

    const resize = () => {
      const { width, height } = canvas.getBoundingClientRect()
      if (!width || !height) return
      renderer.setSize(width, height, false)
      camera.aspect = width / height
      camera.updateProjectionMatrix()
    }
    const observer = new ResizeObserver(resize)
    observer.observe(canvas)
    resize()

    let frame = 0
    let tick = 0
    const clock = new THREE.Clock()
    const motion: MotionState = { current: null, weight: 0, hipsBaseY: null }
    const render = () => {
      frame = requestAnimationFrame(render)
      const delta = clock.getDelta()
      if (controls) controls.update()
      // 配置は毎フレーム ref から適用（スライダー操作でシーンを再構築しないため）
      const p = positionRef.current
      const r = rotationRef.current
      avatar.position.set(p[0], p[1], p[2])
      avatar.rotation.set(r[0], r[1], r[2])
      avatar.scale.setScalar(scaleRef.current)
      const vrm = vrmRef.current
      if (vrm) {
        // 人型モデルは浮遊させず、呼吸・まばたきで自然に見せる
        if (animateRef.current) updateMotion(vrm, motion, danceRef.current, clock.elapsedTime, delta)
        vrm.update(delta)
      } else if (animateRef.current) {
        avatar.position.y = p[1] + Math.sin(tick++ * 0.025) * 0.025
        if (danceRef.current) {
          avatar.rotation.y = Math.sin(tick * 0.1) * 0.4
          avatar.rotation.z = Math.sin(tick * 0.05) * 0.1
        }
      }
      renderer.render(scene, camera)
    }
    render()

    return () => {
      cancelled = true
      vrmRef.current = null
      rigRef.current = null
      accessoriesRef.current = []
      modelKindRef.current = 'none'
      avatarRef.current = null
      cancelAnimationFrame(frame)
      observer.disconnect()
      if (loadedVrm) VRMUtils.deepDispose(loadedVrm.scene)
      controls?.dispose()
      renderer.dispose()
      scene.traverse((object) => {
        if (object instanceof THREE.Mesh) {
          object.geometry.dispose()
          const materials = Array.isArray(object.material) ? object.material : [object.material]
          materials.forEach((material) => material.dispose())
        }
      })
    }
  }, [background, interactive, vrmUrl, partsUrl, preserveDrawing])

  // 表情・髪色はモデルを再読み込みせずに適用する。
  // 手続きモデルのときはメッシュを組み直してパーツ変更を反映する。
  useEffect(() => {
    const vrm = vrmRef.current
    if (vrm) {
      applyColors(vrm, selection)
      applyExpression(vrm, selection.face)
      if (rigRef.current) {
        disposeAccessories(accessoriesRef.current)
        accessoriesRef.current = buildVrmAccessories(rigRef.current, selection)
      }
      return
    }
    const avatar = avatarRef.current
    if (avatar && modelKindRef.current === 'procedural') {
      for (const child of [...avatar.children]) {
        avatar.remove(child)
        disposeChildren(child)
      }
      buildProceduralAvatar(avatar, selection)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectionKey])

  return (
    <canvas
      ref={canvasRef}
      className={className}
      aria-label={ariaLabel}
      data-model-loaded={modelLoaded ? 'true' : 'false'}
      style={{
        display: 'block',
        width: '100%',
        height: '100%',
        background: isArProp(background) ? 'transparent' : undefined,
      } as React.CSSProperties & { background?: string }}
    />
  )
}

function isArProp(background: string | null | undefined): background is null {
  return background === null
}
