import { useCallback, useEffect, useRef, useState } from 'react'
import { Avatar, DANCES, type DanceId, type PartsSelection } from './Avatar'
import { resolveVrmUrl } from './vrm'
import './mobile.css'

type Character = {
  character_id: string
  name: string
  parts_config?: { face?: number; body?: number; hair?: number; accessories?: number[]; hair_color?: string; scale?: number; vrm_id?: string; eye_color?: string; skin_color?: string; top_color?: string; bottom_color?: string; shoes_color?: string; accessory_color?: string }
}
type AuthResponse = { token: string; character: Character }

function readCredentials() {
  const query = new URLSearchParams(window.location.search)
  return { character_id: query.get('id') ?? '', access_code: query.get('code') ?? '' }
}

function readStoredSession(): Character | null {
  try {
    const raw = sessionStorage.getItem('avatar-ar-session')
    if (!raw) return null
    const data = JSON.parse(raw)
    return data.character ?? null
  } catch {
    return null
  }
}

/** カメラの前方にキャラクターを配置するための既定距離（メートル） */
const DEFAULT_CHARACTER_DISTANCE = 1.6

export default function Mobile() {
  const [credentials, setCredentials] = useState(readCredentials)
  const [character, setCharacter] = useState<Character | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [cameraState, setCameraState] = useState<'idle' | 'starting' | 'live' | 'unavailable'>('idle')
  const [message, setMessage] = useState('')
  const [xrAvailable, setXrAvailable] = useState(false)
  const [xrSession, setXrSession] = useState<XRSession | null>(null)
  const [arPlaced, setArPlaced] = useState(false)
  // キャラクターの配置位置（カメラ基準のローカル座標）。XR セッション中はヒットテスト、それ以外はカメラ前固定。
  const [arPosition, setArPosition] = useState<{ x: number; y: number; z: number }>({ x: 0, y: 0, z: -DEFAULT_CHARACTER_DISTANCE })
  const [characterRotation, setCharacterRotation] = useState<{ x: number; y: number; z: number }>({ x: 0, y: 0, z: 0 })
  const [characterScale, setCharacterScale] = useState(1)
  const [dance, setDance] = useState<DanceId | null>(null)
  const stageRef = useRef<HTMLDivElement>(null)
  const videoRef = useRef<HTMLVideoElement>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const cameraRequestRef = useRef(0)
  const xrRef = useRef<XRSession | null>(null)
  const animationRef = useRef<number>(0)
  const hitTestSourceRef = useRef<XRHitTestSource | null>(null)
  const dragStartRef = useRef<{ x: number; y: number } | null>(null)
  const positionStartRef = useRef({ x: 0, z: 0 })
  const scaleStartRef = useRef(1)

  // セッション復元：ページ読み込み時に sessionStorage からキャラクター情報を復元
  useEffect(() => {
    const stored = readStoredSession()
    if (stored && !character) {
      setCharacter(stored)
    }
  }, [])

  useEffect(() => () => {
    cameraRequestRef.current++
    streamRef.current?.getTracks().forEach((track) => track.stop())
    if (xrRef.current) {
      xrRef.current.end().catch(() => { /* ignore */ })
    }
    cancelAnimationFrame(animationRef.current)
  }, [])

  async function login(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const response = await fetch('/api/v1/characters/auth', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ character_id: credentials.character_id.trim(), access_code: credentials.access_code.trim().toUpperCase() }),
      })
      if (!response.ok) {
        let detail = 'IDまたはアクセスコードを確認してください。'
        try { const body = await response.json(); if (typeof body.detail === 'string') detail = body.detail } catch { /* use fallback */ }
        throw new Error(detail)
      }
      const data = await response.json() as AuthResponse
      setCharacter(data.character)
      try { sessionStorage.setItem('avatar-ar-session', JSON.stringify({ token: data.token, character: data.character })) } catch { /* storage may be disabled */ }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '認証できませんでした。接続を確認してください。')
    } finally {
      setBusy(false)
    }
  }

  async function startCamera() {
    const request = ++cameraRequestRef.current
    setCameraState('starting')
    setMessage('')
    if (!navigator.mediaDevices?.getUserMedia) {
      setCameraState('unavailable')
      setMessage('このブラウザではカメラを利用できません。HTTPS接続と対応ブラウザをご確認ください。')
      return
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: 'environment' } }, audio: false })
      if (request !== cameraRequestRef.current) {
        stream.getTracks().forEach((track) => track.stop())
        return
      }
      streamRef.current = stream
      if (videoRef.current) {
        videoRef.current.srcObject = stream
        await videoRef.current.play()
      }
      setCameraState('live')
    } catch (cause) {
      if (request !== cameraRequestRef.current) return
      streamRef.current?.getTracks().forEach((track) => track.stop())
      streamRef.current = null
      setCameraState('unavailable')
      setMessage(cause instanceof Error && cause.name === 'NotAllowedError' ? 'カメラの使用が許可されませんでした。ブラウザの設定から許可してください。' : 'カメラを起動できません。HTTPS接続とカメラの利用状態をご確認ください。')
    }
  }

  function stopCamera() {
    cameraRequestRef.current++
    streamRef.current?.getTracks().forEach((track) => track.stop())
    streamRef.current = null
    if (videoRef.current) videoRef.current.srcObject = null
    setCameraState('idle')
  }

  // WebXR AR セッションの開始（平面検出・ヒットテスト対応）
  async function startXr() {
    if (!navigator.xr) {
      setMessage('この端末では WebXR を利用できません。')
      return
    }
    try {
      const session = await navigator.xr.requestSession('immersive-ar', {
        requiredFeatures: ['local-floor'],
        optionalFeatures: ['plane-detection', 'hit-test'],
      })
      xrRef.current = session
      setXrSession(session)
      setMessage('AR セッションを開始しました。平面をタップしてキャラクターを配置してください。')

      let xrRefSpace: XRReferenceSpace | null = null
      try {
        xrRefSpace = await session.requestReferenceSpace('local')
        const hitTestSource = (session as any).requestHitTestSource?.({ space: xrRefSpace })
        if (hitTestSource) {
          hitTestSourceRef.current = hitTestSource
        }
      } catch {
        // ヒットテスト非対応の場合は無視
      }

      session.addEventListener('end', () => {
        xrRef.current = null
        setXrSession(null)
        hitTestSourceRef.current = null
        xrRefSpace = null
        setArPlaced(false)
        setMessage('AR セッションを終了しました。')
      })

      const onXrFrame = (_time: number, frame: XRFrame) => {
        ;(session as any).requestAnimationFrame(onXrFrame)

        if (!hitTestSourceRef.current || !xrRefSpace) return

        const pose = frame.getViewerPose(xrRefSpace)
        if (!pose) return

        const hitTestResults = frame.getHitTestResults(hitTestSourceRef.current)
        if (hitTestResults.length > 0) {
          const hit = hitTestResults[0]
          const hitPose = hit.getPose(xrRefSpace)
          if (hitPose) {
            const { position } = hitPose.transform
            setArPosition({ x: position.x, y: position.y, z: position.z })
            if (!arPlaced) setArPlaced(true)
          }
        }
      }
      ;(session as any).requestAnimationFrame(onXrFrame)
    } catch (cause) {
      setMessage(cause instanceof Error ? cause.message : 'AR セッションを開始できませんでした。')
    }
  }

  async function stopXr() {
    if (xrRef.current) {
      try { await xrRef.current.end() } catch { /* ignore */ }
      xrRef.current = null
      setXrSession(null)
      hitTestSourceRef.current = null
      setArPlaced(false)
      setMessage('AR セッションを終了しました。')
    }
  }

  // キャラクターをカメラの前方に配置（ビルボード：カメラの方を向く）
  function faceToCamera() {
    // カメラ基準で z=-1.6 の位置に配置し、Y軸回転を 0 にして正面を向く
    setArPosition({ x: 0, y: 0, z: -DEFAULT_CHARACTER_DISTANCE })
    setCharacterRotation({ x: 0, y: 0, z: 0 })
    setArPlaced(true)
  }

  // カメラ映像＋3Dキャラクターを合成して保存する。
  // 画面に見えている通り（映像は object-fit: cover、3D キャンバスはステージ全面）に再現する。
  async function captureComposite() {
    const stage = stageRef.current
    const arCanvas = stage?.querySelector('canvas.ar-canvas') as HTMLCanvasElement | null
    if (!stage || !arCanvas || !arCanvas.width) {
      setMessage('キャラクターの描画を準備中です。少し待ってから撮影してください。')
      return
    }
    const rect = stage.getBoundingClientRect()
    const dpr = Math.min(window.devicePixelRatio || 1, 2)
    const out = document.createElement('canvas')
    out.width = Math.round(rect.width * dpr)
    out.height = Math.round(rect.height * dpr)
    const ctx = out.getContext('2d')
    if (!ctx) {
      setMessage('この端末では撮影を準備できません。')
      return
    }
    const video = videoRef.current
    if (video && cameraState === 'live' && video.readyState >= 2 && video.videoWidth) {
      const scale = Math.max(out.width / video.videoWidth, out.height / video.videoHeight)
      const w = video.videoWidth * scale
      const h = video.videoHeight * scale
      ctx.drawImage(video, (out.width - w) / 2, (out.height - h) / 2, w, h)
    } else {
      ctx.fillStyle = '#0a0a0f'
      ctx.fillRect(0, 0, out.width, out.height)
    }
    // preserveDrawing を有効にしているため、WebGL キャンバスの内容をそのまま読み出せる
    ctx.drawImage(arCanvas, 0, 0, out.width, out.height)

    const blob = await new Promise<Blob | null>((resolve) => out.toBlob(resolve, 'image/jpeg', 0.92))
    if (!blob) {
      setMessage('画像を作成できませんでした。')
      return
    }
    const fileName = `avatar-ar-${new Date().toISOString().replace(/[:.]/g, '-')}.jpg`
    const file = new File([blob], fileName, { type: 'image/jpeg' })
    // スマホでは共有シート（「画像を保存」で写真アプリへ）を優先
    if (navigator.canShare?.({ files: [file] })) {
      try {
        await navigator.share({ files: [file] })
        setMessage('写真を共有しました。')
        return
      } catch (cause) {
        if (cause instanceof Error && cause.name === 'AbortError') return
      }
    }
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = fileName
    link.click()
    setTimeout(() => URL.revokeObjectURL(url), 10_000)
    setMessage('合成写真を保存しました。')
  }

  const parts = character?.parts_config
  const selection: PartsSelection = {
    face: parts?.face ?? 1,
    body: parts?.body ?? 1,
    hair: parts?.hair ?? 1,
    acc_1: parts?.accessories?.[0] ?? 0,
    acc_2: parts?.accessories?.[1] ?? 0,
    color_hex: parts?.hair_color ?? '#a78bfa',
    eye_hex: parts?.eye_color,
    skin_hex: parts?.skin_color,
    top_hex: parts?.top_color,
    bottom_hex: parts?.bottom_color,
    shoes_hex: parts?.shoes_color,
    acc_hex: parts?.accessory_color,
  }

  // キャラクターを呼び出したら自動でカメラを起動（タップ数を減らす）
  useEffect(() => {
    if (character && cameraState === 'idle') void startCamera()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [character])

  // お知らせは数秒で消す
  useEffect(() => {
    if (!message) return
    const id = setTimeout(() => setMessage(''), 3500)
    return () => clearTimeout(id)
  }, [message])

  // WebXR 利用可能性のチェック
  useEffect(() => {
    if (navigator.xr) {
      navigator.xr.isSessionSupported('immersive-ar').then((supported) => {
        setXrAvailable(supported)
      }).catch(() => setXrAvailable(false))
    }
  }, [])

  // タッチ操作：1本指ドラッグでキャラクターを移動、2本指ピンチでスケール
  const handleTouchStart = useCallback((event: React.TouchEvent) => {
    if (event.touches.length === 1) {
      const t = event.touches[0]
      dragStartRef.current = { x: t.clientX, y: t.clientY }
      positionStartRef.current = { x: arPosition.x, z: arPosition.z }
    } else if (event.touches.length === 2) {
      dragStartRef.current = null
      const t0 = event.touches[0]
      const t1 = event.touches[1]
      const dx = t0.clientX - t1.clientX
      const dy = t0.clientY - t1.clientY
      scaleStartRef.current = Math.sqrt(dx * dx + dy * dy)
    }
  }, [arPosition])

  const handleTouchMove = useCallback((event: React.TouchEvent) => {
    if (event.touches.length === 1 && dragStartRef.current) {
      const t = event.touches[0]
      const dx = t.clientX - dragStartRef.current.x
      const dy = t.clientY - dragStartRef.current.y
      // ドラッグ量をキャラクターの位置（X, Z）に反映。Y軸は固定。
      setArPosition((prev) => ({
        x: positionStartRef.current.x + dx * 0.01,
        y: prev.y,
        z: positionStartRef.current.z + dy * 0.01,
      }))
      // ドラッグ方向に少し回転させて、キャラクターが動いている感を出す
      setCharacterRotation((prev) => ({ x: prev.x, y: dx * 0.5, z: prev.z }))
    } else if (event.touches.length === 2) {
      dragStartRef.current = null
      const t0 = event.touches[0]
      const t1 = event.touches[1]
      const dx = t0.clientX - t1.clientX
      const dy = t0.clientY - t1.clientY
      const dist = Math.sqrt(dx * dx + dy * dy)
      const ratio = dist / scaleStartRef.current
      setCharacterScale((prev) => Math.min(2, Math.max(0.5, prev * ratio)))
      scaleStartRef.current = dist
    }
  }, [arPosition])

  const handleTouchEnd = useCallback(() => {
    dragStartRef.current = null
    // ドラッグ終了後はキャラクターを正面に向ける
    setCharacterRotation((prev) => ({ x: prev.x, y: 0, z: prev.z }))
  }, [])

  const logout = () => {
    stopCamera()
    void stopXr()
    setDance(null)
    setCharacter(null)
    try { sessionStorage.removeItem('avatar-ar-session') } catch { /* storage may be disabled */ }
  }

  if (!character) {
    return (
      <main className="mobile-ar">
        <header className="mobile-header"><a className="mobile-brand" href="/">✳ <span>AVATAR <i>/ STUDIO</i></span></a><span className="mobile-status"><b /> MOBILE VIEW</span></header>
        <section className="mobile-login">
          <div className="mobile-kicker">01 / IDENTIFY</div><h1>Bring your<br/><em>character</em> along.</h1>
          <p className="mobile-intro">キャラクターIDとアクセスコードを入力して呼び出しましょう。</p>
          <form onSubmit={(event) => void login(event)}>
            <label htmlFor="mobile-character-id">CHARACTER ID</label><input id="mobile-character-id" autoComplete="off" value={credentials.character_id} onChange={(event) => setCredentials({ ...credentials, character_id: event.target.value })} placeholder="CHAR-7A3F9B" required />
            <label htmlFor="mobile-access-code">ACCESS CODE</label><input id="mobile-access-code" autoComplete="one-time-code" value={credentials.access_code} onChange={(event) => setCredentials({ ...credentials, access_code: event.target.value.toUpperCase() })} placeholder="6桁のコード" maxLength={6} required />
            <button className="mobile-primary" type="submit" disabled={busy}>{busy ? '認証中…' : 'キャラクターを呼び出す'} <span>↗</span></button>
          </form>
          {error && <p className="mobile-error" role="alert">{error}</p>}
          <p className="mobile-footnote">QRコードのリンクから開いた場合、入力欄に情報が反映されます。</p>
        </section>
      </main>
    )
  }

  return (
    <main className="mobile-ar is-viewer">
      <div ref={stageRef} className="camera-stage" onTouchStart={handleTouchStart} onTouchMove={handleTouchMove} onTouchEnd={handleTouchEnd}>
        <video ref={videoRef} className="camera-video" playsInline muted aria-label="カメラ映像" />
        {cameraState !== 'live' && <div className="camera-placeholder"><span className="camera-icon">⌖</span><strong>{cameraState === 'starting' ? 'カメラを準備しています…' : 'カメラがオフです'}</strong><span>下の「カメラ」ボタンで起動できます</span></div>}
        {/* Three.js キャンバスをカメラ映像上に重畳（撮影のため描画内容を保持） */}
        <Avatar selection={selection} className="ar-canvas" background={null} interactive={false} animate preserveDrawing position={[arPosition.x, arPosition.y, arPosition.z]} rotation={[characterRotation.x, characterRotation.y, characterRotation.z]} scale={characterScale} vrmUrl={resolveVrmUrl(parts?.vrm_id)} dance={dance} />
      </div>

      <header className="ar-topbar">
        <div className="ar-title"><b className={cameraState === 'live' ? 'is-live' : ''} /><strong>{character.name}</strong></div>
        <div className="ar-top-actions">
          {xrAvailable && <button className="ar-chip" onClick={() => void (xrSession ? stopXr() : startXr())}>{xrSession ? 'AR終了' : 'AR'}</button>}
          <button className="ar-chip" onClick={logout}>切替</button>
        </div>
      </header>

      {message && <p className="ar-toast" role="status">{message}</p>}

      <div className="ar-bottom">
        <div className="dance-row" role="group" aria-label="ダンスを選ぶ">
          <button className={`dance-chip ${dance === null ? 'selected' : ''}`} onClick={() => setDance(null)}>待機</button>
          {DANCES.map((d) => <button key={d.id} className={`dance-chip ${dance === d.id ? 'selected' : ''}`} onClick={() => setDance(dance === d.id ? null : d.id)}>{d.name}</button>)}
        </div>
        <div className="ar-actions">
          <button className="ar-round" onClick={() => (cameraState === 'live' ? stopCamera() : void startCamera())} disabled={cameraState === 'starting'} aria-label={cameraState === 'live' ? 'カメラを停止' : 'カメラを起動'}><span>{cameraState === 'live' ? '■' : '●'}</span><small>カメラ</small></button>
          <button className="ar-shutter" onClick={() => void captureComposite()} aria-label="合成写真を撮影"><span /></button>
          <button className="ar-round" onClick={() => { faceToCamera(); setCharacterScale(1) }} aria-label="キャラクターを正面に戻す"><span>⟲</span><small>リセット</small></button>
        </div>
        <p className="ar-hint">ドラッグで移動 ・ ピンチで拡大縮小</p>
      </div>
    </main>
  )
}
