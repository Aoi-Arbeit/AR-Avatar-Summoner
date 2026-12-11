/**
 * vrm-catalog-plugin.ts — VRM モデルの自動カタログ化 Vite プラグイン
 * ============================================================
 * 1. `public/models/*.vrm` を走査し、仮想モジュール `virtual:vrm-catalog` として
 *    フロントエンドへ一覧（id / ラベル / URL）を提供する。
 *    ラベルは VRM 内のメタ情報（VRM1: VRMC_vrm.meta.name / VRM0: VRM.meta.title）を使う。
 * 2. 開発サーバー中は models フォルダを監視し、.vrm の追加・削除・更新で自動リロードする。
 * 3. 環境変数 VRM_IMPORT_DIR（例: VRoid Studio の書き出し先）を指定すると、
 *    そのフォルダに置かれた .vrm を models フォルダへ自動コピーする。
 */
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import type { Plugin, ViteDevServer } from 'vite'

const VIRTUAL_ID = 'virtual:vrm-catalog'
const RESOLVED_ID = '\0' + VIRTUAL_ID
const MAX_VRM_BYTES = 100 * 1024 * 1024

export type VrmCatalogEntry = { id: string; label: string; file: string; url: string }

/** 既存データ互換: avatar.vrm は従来の 'avatar-a' として扱う */
const LEGACY_IDS: Record<string, string> = { avatar: 'avatar-a' }

/** ファイル名（拡張子なし）から URL・ID に安全な ID を作る */
export function fileToId(file: string): string {
  const stem = path.basename(file, path.extname(file))
  if (LEGACY_IDS[stem]) return LEGACY_IDS[stem]
  const id = stem.toLowerCase().replace(/[^a-z0-9_-]+/g, '-').replace(/^-+|-+$/g, '')
  return id || 'model'
}

/** GLB の JSON チャンクから VRM のモデル名を読む。読めなければ null。 */
export function readVrmName(filePath: string): string | null {
  let fd: number | null = null
  try {
    fd = fs.openSync(filePath, 'r')
    const header = Buffer.alloc(20)
    fs.readSync(fd, header, 0, 20, 0)
    if (header.toString('ascii', 0, 4) !== 'glTF') return null
    const jsonLength = header.readUInt32LE(12)
    if (header.toString('ascii', 16, 20) !== 'JSON' || jsonLength > 32 * 1024 * 1024) return null
    const json = Buffer.alloc(jsonLength)
    fs.readSync(fd, json, 0, jsonLength, 20)
    const gltf = JSON.parse(json.toString('utf8'))
    const name = gltf?.extensions?.VRMC_vrm?.meta?.name ?? gltf?.extensions?.VRM?.meta?.title
    return typeof name === 'string' && name.trim() ? name.trim().slice(0, 40) : null
  } catch {
    return null
  } finally {
    if (fd !== null) fs.closeSync(fd)
  }
}

export function scanModels(modelsDir: string): VrmCatalogEntry[] {
  if (!fs.existsSync(modelsDir)) return []
  const used = new Set<string>()
  return fs
    .readdirSync(modelsDir)
    .filter((file) => file.toLowerCase().endsWith('.vrm'))
    .sort()
    .map((file) => {
      let id = fileToId(file)
      for (let n = 2; used.has(id); n++) id = `${fileToId(file)}-${n}`
      used.add(id)
      const label = readVrmName(path.join(modelsDir, file)) ?? path.basename(file, path.extname(file))
      return { id, label, file, url: `/models/${encodeURIComponent(file)}` }
    })
    .sort((a, b) => (a.id === 'avatar-a' ? -1 : b.id === 'avatar-a' ? 1 : 0))
}

function expandHome(p: string) {
  return p.startsWith('~') ? path.join(os.homedir(), p.slice(1)) : p
}

/** import フォルダの .vrm を models フォルダへコピー（同名・同サイズ・新しくない場合はスキップ） */
function importVrm(src: string, modelsDir: string, log: (msg: string) => void) {
  if (!src.toLowerCase().endsWith('.vrm')) return
  try {
    const stat = fs.statSync(src)
    if (!stat.isFile() || stat.size > MAX_VRM_BYTES) return
    const dest = path.join(modelsDir, path.basename(src))
    if (fs.existsSync(dest)) {
      const d = fs.statSync(dest)
      if (d.size === stat.size && d.mtimeMs >= stat.mtimeMs) return
    }
    fs.mkdirSync(modelsDir, { recursive: true })
    fs.copyFileSync(src, dest)
    log(`[vrm-catalog] imported ${path.basename(src)}`)
  } catch {
    // 書き出し途中などで読めない場合は次の change イベントで再試行される
  }
}

export function vrmCatalogPlugin(options: { importDir?: string } = {}): Plugin {
  let modelsDir = ''
  return {
    name: 'vrm-catalog',
    configResolved(config) {
      modelsDir = path.join(config.publicDir, 'models')
    },
    resolveId(id) {
      return id === VIRTUAL_ID ? RESOLVED_ID : undefined
    },
    load(id) {
      if (id !== RESOLVED_ID) return undefined
      return `export default ${JSON.stringify(scanModels(modelsDir))}`
    },
    configureServer(server: ViteDevServer) {
      const log = (msg: string) => server.config.logger.info(msg)
      const reload = (file: string) => {
        if (!file.toLowerCase().endsWith('.vrm') || path.dirname(file) !== modelsDir) return
        const mod = server.moduleGraph.getModuleById(RESOLVED_ID)
        if (mod) server.moduleGraph.invalidateModule(mod)
        server.ws.send({ type: 'full-reload' })
      }
      server.watcher.add(modelsDir)
      server.watcher.on('add', reload)
      server.watcher.on('unlink', reload)
      server.watcher.on('change', reload)

      if (options.importDir) {
        const importDir = path.resolve(expandHome(options.importDir))
        if (!fs.existsSync(importDir)) {
          server.config.logger.warn(`[vrm-catalog] VRM_IMPORT_DIR not found: ${importDir}`)
          return
        }
        for (const file of fs.readdirSync(importDir)) importVrm(path.join(importDir, file), modelsDir, log)
        server.watcher.add(importDir)
        const onImport = (file: string) => {
          if (path.dirname(file) === importDir) importVrm(file, modelsDir, log)
        }
        server.watcher.on('add', onImport)
        server.watcher.on('change', onImport)
        log(`[vrm-catalog] watching ${importDir} for .vrm files`)
      }
    },
  }
}
