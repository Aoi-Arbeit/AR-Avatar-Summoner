/**
 * vrm.ts — VRoid Studio で書き出した VRM モデルのカタログ
 * ============================================================
 * `frontend/public/models/` に置いた .vrm は vrm-catalog-plugin により自動で一覧化される。
 * - ID はファイル名から生成（例: `my-chara.vrm` → `my-chara`）。
 *   互換性のため `avatar.vrm` は従来の `avatar-a` として扱う。
 * - ラベルは VRM 内のモデル名（VRoid Studio のエクスポート時に設定する名前）。
 * - 開発サーバー起動中にファイルを追加・削除すると自動でリロードされる。
 * - VRM_IMPORT_DIR を設定すると、そのフォルダ（VRoid の書き出し先）から自動取り込みする。
 */
import catalog from 'virtual:vrm-catalog'

export type VrmModel = {
  id: string
  label: string
  description: string
  url: string
}

/** 従来モデルの説明文（バックエンドのプリセットが参照する ID） */
const DESCRIPTIONS: Record<string, string> = {
  'avatar-a': 'スタンダード。明るく親しみやすい印象',
  'avatar-b': 'クール。落ち着いた大人っぽい印象',
  'avatar-c': 'キュート。元気で可愛い印象',
}

const envAvatarUrl = import.meta.env.VITE_AVATAR_VRM_URL as string | undefined

const discovered: VrmModel[] = catalog.map((entry) => ({
  id: entry.id,
  label: entry.label,
  description: DESCRIPTIONS[entry.id] ?? 'VRoid Studio で作成したキャラクター',
  url: entry.id === 'avatar-a' && envAvatarUrl ? envAvatarUrl : entry.url,
}))

/** モデルが1つも無い場合も既定エントリを残す（図形モデルで表示される） */
export const VRM_MODELS: VrmModel[] = discovered.length
  ? discovered
  : [{ id: 'avatar-a', label: 'キャラA', description: DESCRIPTIONS['avatar-a'], url: envAvatarUrl ?? '/models/avatar.vrm' }]

export const DEFAULT_VRM_ID = VRM_MODELS[0].id

/** vrm_id から VRM の URL を返す。未知の ID は既定モデルにする。 */
export function resolveVrmUrl(vrmId?: string | null): string {
  const model = VRM_MODELS.find((item) => item.id === vrmId) ?? VRM_MODELS[0]
  return model.url
}

/** vrm_id が既知のモデルか。 */
export function isKnownVrmId(vrmId?: string | null): boolean {
  return VRM_MODELS.some((item) => item.id === vrmId)
}
