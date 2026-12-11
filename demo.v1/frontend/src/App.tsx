import { useCallback, useEffect, useState } from 'react'
import { QRCodeSVG } from 'qrcode.react'
import { Avatar, HEAD_ACCESSORIES, BODY_ACCESSORIES, type ColorSlot } from './Avatar'
import Mobile from './Mobile'
import { VRM_MODELS, DEFAULT_VRM_ID, isKnownVrmId } from './vrm'

/**
 * VRoid Studio で作成した VRM モデルを前提とした設定。
 * face   : 表情ID（1 ニュートラル / 2 笑顔 / 3 リラックス / 4 驚き / 5 困り顔）
 * vrm_id : 使用する VRM モデル（frontend/public/models/ に配置したファイル）
 * 体型・髪型・アクセサリーは VRM 内に含まれるため、ここでは選ばない。
 * color_hex : 髪色（マテリアル名 "hair" へ適用）
 */
type Category = 'face' | 'body' | 'hair' | 'acc_1' | 'acc_2'
type ExtraColorKey = 'eye_hex' | 'skin_hex' | 'top_hex' | 'bottom_hex' | 'shoes_hex' | 'acc_hex'
type Selection = Record<Category, number> & { color_hex: string } & Partial<Record<ExtraColorKey, string>>

/** 色変更 UI の定義（slot はモデル内に該当部位があるかの判定に使う） */
const colorControls: { key: ExtraColorKey; label: string; slot?: ColorSlot; fallback: string }[] = [
  { key: 'eye_hex', label: '瞳', slot: 'eye', fallback: '#6aa8ff' },
  { key: 'skin_hex', label: '肌', slot: 'skin', fallback: '#ffe8dc' },
  { key: 'top_hex', label: 'トップス', slot: 'top', fallback: '#ffffff' },
  { key: 'bottom_hex', label: 'ボトムス', slot: 'bottom', fallback: '#3a3a4a' },
  { key: 'shoes_hex', label: '靴', slot: 'shoes', fallback: '#3a3a4a' },
  { key: 'acc_hex', label: 'アクセサリー', fallback: '#f2a65a' },
]
const EXTRA_COLOR_FIELDS: Record<ExtraColorKey, string> = {
  eye_hex: 'eye_color', skin_hex: 'skin_color', top_hex: 'top_color', bottom_hex: 'bottom_color', shoes_hex: 'shoes_color', acc_hex: 'accessory_color',
}
/** parts_config から追加カラーを取り出す */
function colorsFromParts(parts: Record<string, unknown>): Partial<Selection> {
  const out: Partial<Selection> = {}
  for (const [key, field] of Object.entries(EXTRA_COLOR_FIELDS) as [ExtraColorKey, string][]) {
    const v = parts[field]
    out[key] = typeof v === 'string' ? v : undefined
  }
  return out
}
type CharacterResult = { character_id: string; access_code: string; qr_payload?: string }

/** UIで選択する表情の一覧（VRM 標準表情に対応） */
const faceOptions: { id: number; name: string }[] = [
  { id: 1, name: 'ニュートラル' },
  { id: 2, name: '笑顔' },
  { id: 3, name: 'リラックス' },
  { id: 4, name: '驚き' },
  { id: 5, name: '困り顔' },
]

const initial: Selection = { face: 2, body: 1, hair: 1, acc_1: 0, acc_2: 0, color_hex: '#ff8fb3' }
const mobilePath = '/ar'
const initialPose = { position: [0, 0, 0] as [number, number, number], rotation: [0, 0, 0] as [number, number, number], scale: 1 }

function createMobileUrl(characterId: string, accessCode: string) {
  const url = new URL(mobilePath, window.location.origin)
  url.searchParams.set('id', characterId)
  url.searchParams.set('code', accessCode)
  return url.toString()
}

type CharacterPreset = {
  label: string
  selection: Partial<Selection>
  persona?: Partial<{ personality: string; first_person: string; speaking_style: string }>
  name?: string
}

/** 表情＋髪色＋人格を一括で適用するプリセット（VRM 前提：モデルは別枠で選択） */
const characterPresets: CharacterPreset[] = [
  { label: '明るい元気', selection: { face: 2, color_hex: '#ff8fb3' }, persona: { personality: '明るくて好奇心旺盛', first_person: 'わたし', speaking_style: '語尾に「だよ！」' }, name: 'ヒナ' },
  { label: 'クール', selection: { face: 1, color_hex: '#37d0ff' }, persona: { personality: 'クールで落ち着いている', first_person: 'ボク', speaking_style: '淡々と話す' }, name: 'レイ' },
  { label: '魔法少女', selection: { face: 2, color_hex: '#ff7ad1' }, persona: { personality: '元気いっぱいで正義感が強い', first_person: 'わたし', speaking_style: '語尾に「〜なの！」' }, name: 'マジカル' },
  { label: '爽やか', selection: { face: 2, color_hex: '#35d0a0' }, persona: { personality: '明るくてアクティブ', first_person: 'オレ', speaking_style: '語尾に「だぜ！」' }, name: 'ソラ' },
  { label: 'エレガント', selection: { face: 3, color_hex: '#d9c08a' }, persona: { personality: 'おっとり上品', first_person: '私', speaking_style: '丁寧語で話す' }, name: 'レディ' },
  { label: '無口・探偵', selection: { face: 5, color_hex: '#7a8ba8' }, persona: { personality: '無口で観察眼が鋭い', first_person: 'ボク', speaking_style: '短く端的に話す' }, name: 'タン' },
  { label: 'ツンデレ', selection: { face: 1, color_hex: '#f07b7b' }, persona: { personality: '素直になれないが根は優しい', first_person: 'わたし', speaking_style: '「べ、別に〜」が口癖' }, name: 'ツナ' },
  { label: '驚きっ子', selection: { face: 4, color_hex: '#f9c74f' }, persona: { personality: '何にでも驚く素直な子', first_person: 'ぼく', speaking_style: '感嘆詞が多い' }, name: 'パチ' },
]

function Creator() {
  const [selection, setSelection] = useState(initial)
  const [vrmId, setVrmId] = useState<string>(DEFAULT_VRM_ID)
  const [name, setName] = useState('')
  const [persona, setPersona] = useState({ personality: '', first_person: 'わたし', speaking_style: '' })
  const [pose, setPose] = useState(initialPose)
  const [colorSlots, setColorSlots] = useState<ColorSlot[] | null>(null)

  const applyPreset = useCallback((preset: CharacterPreset) => {
    setSelection((current) => ({ ...current, ...preset.selection }))
    if (preset.persona) setPersona((current) => ({ ...current, ...preset.persona }))
    if (preset.name) setName(preset.name)
  }, [])

  // セッション復元：モバイル画面で認証したキャラクター情報をクリエイター画面でも復元
  useEffect(() => {
    try {
      const raw = sessionStorage.getItem('avatar-ar-session')
      if (!raw) return
      const data = JSON.parse(raw)
      const character = data.character
      if (!character) return
      setName(character.name || '')
      const parts = character.parts_config
      if (parts) {
        setSelection((current) => ({
          ...current,
          face: parts.face ?? current.face,
          body: parts.body ?? current.body,
          hair: parts.hair ?? current.hair,
          acc_1: parts.accessories?.[0] ?? current.acc_1,
          acc_2: parts.accessories?.[1] ?? current.acc_2,
          color_hex: parts.hair_color ?? current.color_hex,
          ...colorsFromParts(parts),
        }))
        if (parts.vrm_id && isKnownVrmId(parts.vrm_id)) setVrmId(parts.vrm_id)
      }
      if (character.agent_persona) {
        setPersona((current) => ({ ...current, ...character.agent_persona }))
      }
    } catch {
      /* session storage may be disabled or corrupted */
    }
  }, [])
  const [result, setResult] = useState<CharacterResult | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [prompt, setPrompt] = useState('')
  const [aiBusy, setAiBusy] = useState(false)
  const [aiMessage, setAiMessage] = useState('')

  const update = (key: keyof Selection, value: number | string | undefined) => setSelection((current) => ({ ...current, [key]: value }))
  const save = async () => {
    setBusy(true)
    setError('')
    setResult(null)
    try {
      const response = await fetch('/api/v1/characters', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: name.trim() || 'NoName',
          parts_config: {
            face: selection.face,
            body: selection.body,
            hair: selection.hair,
            accessories: [selection.acc_1, selection.acc_2],
            hair_color: selection.color_hex,
            vrm_id: vrmId,
            ...Object.fromEntries((Object.entries(EXTRA_COLOR_FIELDS) as [ExtraColorKey, string][]).filter(([key]) => selection[key]).map(([key, field]) => [field, selection[key]])),
          },
          agent_persona: persona,
        }),
      })
      const data = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(data.detail || `保存に失敗しました (${response.status})`)
      if (!data.character_id || !data.access_code) throw new Error('APIレスポンスにキャラクターIDまたはアクセスコードがありません')
      setResult(data)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '保存に失敗しました。バックエンドの起動状態を確認してください。')
    } finally {
      setBusy(false)
    }
  }

  const generatePreset = async () => {
    if (!prompt.trim()) return
    setAiBusy(true)
    setAiMessage('')
    try {
      const response = await fetch('/api/v1/agent/generate-preset', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ instruction: prompt.trim() }),
      })
      const data = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(data.detail || `AI提案を取得できません (${response.status})`)
      const parts = data.parts_config || data
      if (parts.face != null || parts.body != null || parts.hair != null) {
        setSelection((current) => ({ ...current, face: parts.face ?? current.face, body: parts.body ?? current.body, hair: parts.hair ?? current.hair, acc_1: parts.accessories?.[0] ?? 0, acc_2: parts.accessories?.[1] ?? 0, color_hex: parts.hair_color || current.color_hex }))
        if (parts.vrm_id && isKnownVrmId(parts.vrm_id)) setVrmId(parts.vrm_id)
      }
      if (data.persona) {
        setPersona((current) => ({ ...current, ...data.persona }))
        if (data.persona.character_name) setName(data.persona.character_name)
      }
      setAiMessage('提案をプレビューに反映しました。')
    } catch (cause) {
      setAiMessage(cause instanceof Error ? cause.message : 'AI提案に失敗しました。')
    } finally {
      setAiBusy(false)
    }
  }

  return (
    <main className="app-shell">
      <header className="topbar">
        <a className="brand" href="#top"><span className="brand-mark">A</span><span>AVATAR<span className="brand-light"> / STUDIO</span></span></a>
        <div className="topbar-right"><span className="online-dot" /> CREATOR STUDIO <span className="version">BETA 01</span></div>
      </header>
      <div className="workspace" id="top">
        <section className="intro">
          <div className="eyebrow"><span>01</span> CHARACTER DESIGN</div>
          <h1>Make it<br /><em>your own.</em></h1>
          <p>VRoid Studio の VRM を読み込んで、あなただけの相棒をデザインしよう。<br />表情と髪色を整えて、スマートフォンでキャラクターを表示できます。</p>
        </section>
        <div className="creator-grid">
          <section className="preview-column">
            <div className="section-heading"><div><span className="step">01 / PREVIEW</span><h2>キャラクタープレビュー</h2></div><span className="drag-hint">DRAG TO ROTATE ↗</span></div>
            <div className="preview-frame"><div className="preview-grid" /><div className="preview-glow" /><Avatar selection={selection} className="preview-canvas" position={pose.position} rotation={pose.rotation} scale={pose.scale} vrmUrl={VRM_MODELS.find((item) => item.id === vrmId)?.url} onModelInfo={(info) => setColorSlots(info.colorSlots)} /><div className="preview-label"><span className="online-dot" /> LIVE PREVIEW</div><div className="preview-index">{vrmId.toUpperCase()}</div></div>
            <div className="preview-caption"><span>VRM（VRoid Studio）を表示しています。</span><span>3D VIEWER · 360°</span></div>
            <div className="pose-panel"><div className="section-heading"><div><span className="step">01.5 / POSE</span><h2>ポーズ・配置調整</h2></div><span className="drag-hint">スライダーで位置・角度・大きさを調整</span></div>
              <div className="pose-row"><label>位置 X<input type="range" min="-2" max="2" step="0.1" value={pose.position[0]} onChange={(e) => setPose({ ...pose, position: [parseFloat(e.target.value), pose.position[1], pose.position[2]] }) } /></label><label>位置 Y<input type="range" min="-2" max="2" step="0.1" value={pose.position[1]} onChange={(e) => setPose({ ...pose, position: [pose.position[0], parseFloat(e.target.value), pose.position[2]] }) } /></label><label>位置 Z<input type="range" min="-4" max="-1" step="0.1" value={pose.position[2]} onChange={(e) => setPose({ ...pose, position: [pose.position[0], pose.position[1], parseFloat(e.target.value)] }) } /></label></div>
              <div className="pose-row"><label>回転 X<input type="range" min="-180" max="180" step="5" value={pose.rotation[0]} onChange={(e) => setPose({ ...pose, rotation: [parseFloat(e.target.value) * Math.PI / 180, pose.rotation[1], pose.rotation[2]] }) } /></label><label>回転 Y<input type="range" min="-180" max="180" step="5" value={pose.rotation[1] * 180 / Math.PI} onChange={(e) => setPose({ ...pose, rotation: [pose.rotation[0], parseFloat(e.target.value) * Math.PI / 180, pose.rotation[2]] }) } /></label><label>回転 Z<input type="range" min="-180" max="180" step="5" value={pose.rotation[2] * 180 / Math.PI} onChange={(e) => setPose({ ...pose, rotation: [pose.rotation[0], pose.rotation[1], parseFloat(e.target.value) * Math.PI / 180] }) } /></label></div>
              <div className="pose-row"><label>スケール<input type="range" min="0.5" max="2" step="0.1" value={pose.scale} onChange={(e) => setPose({ ...pose, scale: parseFloat(e.target.value) }) } /></label><button className="pose-reset" onClick={() => setPose(initialPose)}>リセット</button></div>
            </div>
            <div className="name-field"><label htmlFor="character-name">CHARACTER NAME</label><input id="character-name" value={name} onChange={(event) => setName(event.target.value)} maxLength={50} placeholder="キャラクターの名前" /></div>
            <div className="persona-card"><div className="persona-title"><span className="sparkle">✳</span><div><strong>キャラクターの個性</strong><small>ARで話すときの性格を設定</small></div></div><label>性格<input value={persona.personality} onChange={(e) => setPersona({ ...persona, personality: e.target.value })} placeholder="例：好奇心旺盛で明るい" /></label><div className="persona-row"><label>一人称<input value={persona.first_person} onChange={(e) => setPersona({ ...persona, first_person: e.target.value })} placeholder="わたし" /></label><label>話し方<input value={persona.speaking_style} onChange={(e) => setPersona({ ...persona, speaking_style: e.target.value })} placeholder="例：語尾に「だよ！」" /></label></div></div>
          </section>
          <section className="editor-column">
            <div className="section-heading"><div><span className="step">02 / CUSTOMIZE</span><h2>表情とモデルを選ぶ</h2></div><span className="parts-count">EXPRESSION</span></div>
            <div className="ai-card"><div className="ai-card-top"><span className="ai-icon">✳</span><div><strong>AI STYLIST</strong><small>イメージからコーディネートを提案</small></div><span className="ai-tag">BETA</span></div><div className="ai-input-row"><input value={prompt} onChange={(e) => setPrompt(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') void generatePreset() }} placeholder="例：夏っぽくて爽やかな冒険者" /><button onClick={() => void generatePreset()} disabled={aiBusy || !prompt.trim()} aria-label="AIスタイリストに提案を依頼">{aiBusy ? '…' : '↗'}</button></div>{aiMessage && <p className="ai-message">{aiMessage}</p>}</div>
            <div className="preset-panel"><div className="section-heading"><div><span className="step">PRESETS</span><h2>キャラクタープリセット</h2></div><span className="drag-hint">表情・髪色・性格を一括適用</span></div>
              <div className="preset-row">{characterPresets.map((preset) => <button key={preset.label} className="preset-button" onClick={() => void applyPreset(preset)}><span className="preset-name">{preset.label}</span><span className="preset-arrow">▸</span></button>)}</div>
            </div>
            <div className="parts-list">
              <div className="part-section">
                <div className="part-title"><span className="part-number">01</span><div><h3>モデル（VRM）</h3><p>VRoid Studio で作成したキャラクター。体型・髪型・アクセサリーはモデル内に含まれます</p></div></div>
                <div className="option-row">{VRM_MODELS.map((model) => <button key={model.id} className={`option ${vrmId === model.id ? 'selected' : ''}`} onClick={() => setVrmId(model.id)}><span className="option-art"><span>✳</span></span><span className="option-name">{model.label}</span>{vrmId === model.id && <span className="selected-dot" />}</button>)}</div>
                <p className="model-note">配置先: {VRM_MODELS.find((item) => item.id === vrmId)?.url}。ファイルが無い場合は暫定の図形モデルで表示されます。</p>
              </div>
              <div className="part-section">
                <div className="part-title"><span className="part-number">02</span><div><h3>表情</h3><p>VRM の標準表情を選択します</p></div></div>
                <div className="option-row">{faceOptions.map((option) => <button key={option.id} className={`option ${selection.face === option.id ? 'selected' : ''}`} onClick={() => update('face', option.id)}><span className="option-art"><span>◡</span></span><span className="option-name">{option.name}</span>{selection.face === option.id && <span className="selected-dot" />}</button>)}</div>
              </div>
              {([['03', '頭のアクセサリー', 'acc_1', HEAD_ACCESSORIES], ['04', '顔・体のアクセサリー', 'acc_2', BODY_ACCESSORIES]] as const).map(([no, title, key, list]) => (
                <div className="part-section" key={key}>
                  <div className="part-title"><span className="part-number">{no}</span><div><h3>{title}</h3><p>モデルの骨に取り付けるので動きに追従します</p></div></div>
                  <div className="option-row">{[{ id: 0, name: 'なし' }, ...list].map((option) => <button key={option.id} className={`option ${selection[key] === option.id ? 'selected' : ''}`} onClick={() => update(key, option.id)}><span className="option-art"><span>{option.id === 0 ? '—' : '◇'}</span></span><span className="option-name">{option.name}</span>{selection[key] === option.id && <span className="selected-dot" />}</button>)}</div>
                </div>
              ))}
            </div>
            <div className="color-control"><div><h3>ヘアカラー</h3><p>髪のマテリアルに色を適用します</p></div><label className="color-picker"><span className="color-swatch" style={{ backgroundColor: selection.color_hex }} /><input type="color" value={selection.color_hex} onChange={(e) => update('color_hex', e.target.value)} aria-label="ヘアカラーを選択" /><span>{selection.color_hex.toUpperCase()}</span></label></div>
            {colorControls.map(({ key, label, slot, fallback }) => {
              const available = !slot || !colorSlots || colorSlots.includes(slot)
              const value = selection[key]
              return (
                <div className="color-control" key={key} style={available ? undefined : { opacity: 0.45 }}>
                  <div><h3>{label}</h3><p>{available ? (value ? '白っぽい部位ほど指定色に近くなります' : 'モデル本来の色') : 'このモデルには該当部位がありません'}</p></div>
                  <label className="color-picker"><span className="color-swatch" style={{ backgroundColor: value || fallback }} /><input type="color" value={value || fallback} disabled={!available} onChange={(e) => update(key, e.target.value)} aria-label={`${label}の色を選択`} /><span>{value ? value.toUpperCase() : 'ORIGINAL'}</span></label>
                  {value && <button className="pose-reset" onClick={() => update(key, undefined)}>元に戻す</button>}
                </div>
              )
            })}
            <div className="save-area"><button className="save-button" onClick={() => void save()} disabled={busy}><span>{busy ? 'キャラクターを保存中…' : 'キャラクターを保存'}</span><span className="save-arrow">↗</span></button><p>保存するとキャラクターIDとアクセスコードが発行されます。</p>{error && <div className="error-message" role="alert">{error}</div>}</div>
          </section>
        </div>
        {result && <section className="result-card" aria-live="polite"><div className="result-heading"><div><span className="step">03 / SUMMON</span><h2>キャラクターが完成しました</h2></div><button className="close-button" onClick={() => setResult(null)} aria-label="閉じる">×</button></div><p>QRコードにはアクセスコードが含まれます。他人に見せないでください。スマートフォンからアクセス可能なHTTPSのURLで開いた場合に利用できます。localhostは別端末から利用できません。</p><div className="result-details"><div><span>CHARACTER ID</span><strong>{result.character_id}</strong><button onClick={() => void navigator.clipboard?.writeText(result.character_id)}>コピー</button></div><div><span>ACCESS CODE</span><strong className="access-code">{result.access_code}</strong><button onClick={() => void navigator.clipboard?.writeText(result.access_code)}>コピー</button></div><div className="qr-wrap"><QRCodeSVG value={createMobileUrl(result.character_id, result.access_code)} size={110} bgColor="#ffffff" fgColor="#1c1725" level="M" /></div></div></section>}
        <footer><span>AVATAR / STUDIO</span><span>CREATE A LITTLE MAGIC.</span></footer>
      </div>
    </main>
  )
}

export default function App() {
  return window.location.pathname === mobilePath ? <Mobile /> : <Creator />
}
