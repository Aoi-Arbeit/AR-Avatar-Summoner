import { useEffect, useRef, useState } from 'react';
import { ApiError, api, errorMessage, normalizeInput, session } from '../api/client';
import { styleOf, type Character, type Presets } from '../api/types';
import { ArEngine, type Mode, type PermIssue } from '../ar/engine';

type Phase = 'login' | 'loading' | 'viewer';

export default function ArPage() {
  const [phase, setPhase] = useState<Phase>('login');
  const [id, setId] = useState('');
  const [code, setCode] = useState('');
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [character, setCharacter] = useState<Character | null>(null);
  const [presets, setPresets] = useState<Presets | null>(null);

  const login = async (cid: string, c: string) => {
    setBusy(true);
    setErr(null);
    try {
      const [r, p] = await Promise.all([api.auth(normalizeInput(cid), normalizeInput(c)), presets ? Promise.resolve(presets) : api.presets()]);
      session.save('ar', { character_id: r.character.character_id, token: r.token });
      setPresets(p);
      setCharacter(r.character);
      setPhase('viewer');
    } catch (e) {
      setErr(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    // QR: values come only from the URL fragment (never sent to the server); erase it right away (spec 3.2-1)
    const h = new URLSearchParams(location.hash.replace(/^#/, ''));
    const hid = h.get('id');
    const hcode = h.get('code');
    if (hid || hcode) {
      history.replaceState(null, '', location.pathname + location.search);
      setId(normalizeInput(hid ?? ''));
      setCode(normalizeInput(hcode ?? ''));
      if (hid && hcode) {
        void login(hid, hcode);
        return;
      }
    }
    // reload: fetch the latest configuration with the stored token
    const s = session.load('ar');
    if (s) {
      setPhase('loading');
      Promise.all([api.get(s.character_id, s.token), api.presets()])
        .then(([c, p]) => {
          setPresets(p);
          setCharacter(c);
          setPhase('viewer');
        })
        .catch((e) => {
          session.clear('ar');
          setPhase('login');
          setId(s.character_id);
          if (e instanceof ApiError && e.status === 410) setErr(e.message);
          else if (e instanceof ApiError && e.status === 401) setErr('ログインの有効期限が切れました。もう一度コードを入力してください。');
          else setErr(errorMessage(e));
        });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (phase === 'viewer' && character && presets) {
    return (
      <ArViewer
        character={character}
        presets={presets}
        onLogout={() => {
          session.clear('ar');
          setCharacter(null);
          setPhase('login');
        }}
      />
    );
  }

  return (
    <div className="ar-login">
      <h1>AR Avatar Summoner</h1>
      <p className="sub">PCで発行したキャラクターIDとアクセスコードを入力してください</p>
      {phase === 'loading' ? (
        <p>読み込み中…</p>
      ) : (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void login(id, code);
          }}
        >
          <label>
            キャラクターID
            <input value={id} onChange={(e) => setId(e.target.value)} placeholder="CHAR-XXXXXX" autoCapitalize="characters" autoComplete="off" />
          </label>
          <label>
            アクセスコード（6桁）
            <input value={code} onChange={(e) => setCode(e.target.value)} placeholder="K9M4P2" autoCapitalize="characters" autoComplete="one-time-code" maxLength={12} />
          </label>
          <button className="primary" disabled={busy || !id.trim() || !code.trim()}>
            {busy ? '確認中…' : '召喚する'}
          </button>
          {err && (
            <p className="err" role="alert">
              {err}
            </p>
          )}
        </form>
      )}
      <p className="note">PC画面のQRコードをスマホのカメラで読み取ると自動で入力されます。</p>
    </div>
  );
}

function ArViewer({ character, presets, onLogout }: { character: Character; presets: Presets; onLogout: () => void }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const overlayRef = useRef<HTMLDivElement>(null);
  const engineRef = useRef<ArEngine | null>(null);
  const [progress, setProgress] = useState<number | null>(0);
  const [loadErr, setLoadErr] = useState<string | null>(null);
  const [mode, setMode] = useState<Mode>('preview');
  const [xrOk, setXrOk] = useState<boolean | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [perm, setPerm] = useState<PermIssue>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [captureFallbackOffer, setCaptureFallbackOffer] = useState(false);

  useEffect(() => {
    const eng = new ArEngine(canvasRef.current!, videoRef.current!, overlayRef.current!, presets, styleOf(character.parts_config), {
      onMode: setMode,
      onStatus: setStatus,
      onCaptureUnsupported: () => setCaptureFallbackOffer(true),
    });
    engineRef.current = eng;
    eng
      .load(character.parts_config, (f) => setProgress(f))
      .then(() => setProgress(null))
      .catch((e) => {
        setProgress(null);
        setLoadErr('3Dモデルの読み込みに失敗しました。通信状況を確認して再読み込みしてください。(' + String(e) + ')');
      });
    ArEngine.xrSupported().then(setXrOk);
    if (import.meta.env.DEV) (window as any).__arDebug = eng;
    return () => eng.dispose();
  }, [character, presets]);

  const startAR = async () => {
    const eng = engineRef.current!;
    setPerm(null);
    if (xrOk) {
      try {
        await eng.startWebXR();
        return;
      } catch {
        setToast('WebXRを開始できなかったため簡易ARモードで起動します');
      }
    }
    const issue = await eng.startFallback();
    if (issue) setPerm(issue);
  };

  const shoot = async () => {
    const r = await engineRef.current!.capture();
    if (r === 'saved') flash('画像を保存しました');
  };
  const flash = (t: string) => {
    setToast(t);
    setTimeout(() => setToast(null), 2200);
  };

  return (
    <div className={`ar-viewer mode-${mode}`}>
      <video ref={videoRef} className="camera-bg" playsInline muted />
      <canvas ref={canvasRef} className="gl" />
      <div ref={overlayRef} className="overlay">
        <div className="ui top">
          <span className="name">{character.name}</span>
          <span className="mode">{mode === 'webxr' ? 'WebXR' : mode === 'fallback' ? '簡易AR' : 'プレビュー'}</span>
          {mode === 'preview' ? <button onClick={onLogout}>ログアウト</button> : <button onClick={() => engineRef.current?.exitAR()}>AR終了</button>}
          {mode !== 'preview' && <button onClick={() => engineRef.current?.resetPlacement()}>置き直す</button>}
        </div>
        {xrOk === false && mode === 'preview' && (
          <div className="ui notice">この端末はWebXRに対応していないため、カメラ映像＋ジャイロの簡易ARモードに自動で切り替えます。</div>
        )}
        {status && <div className="ui status">{status}</div>}
        {toast && <div className="ui toast">{toast}</div>}
        {progress !== null && (
          <div className="ui loading">
            <div className="bar"><div style={{ width: `${Math.round(progress * 100)}%` }} /></div>
            <span>キャラクターを読み込み中… {Math.round(progress * 100)}%</span>
          </div>
        )}
        {loadErr && (
          <div className="ui modal">
            <p>{loadErr}</p>
            <button onClick={() => location.reload()}>再読み込み</button>
          </div>
        )}
        {perm && <PermissionGuide kind={perm} onClose={() => setPerm(null)} />}
        {captureFallbackOffer && (
          <div className="ui modal">
            <p>この端末のWebXRではカメラ映像を含めた撮影ができません（Camera Access API 非対応）。</p>
            <button
              className="primary"
              onClick={async () => {
                setCaptureFallbackOffer(false);
                const issue = await engineRef.current!.switchToFallbackForPhoto();
                if (issue) setPerm(issue);
              }}
            >
              撮影モード（フォールバック描画）へ切替
            </button>
            <button onClick={() => setCaptureFallbackOffer(false)}>閉じる</button>
          </div>
        )}
        <div className="ui bottom">
          {mode === 'preview' ? (
            <button className="primary big" disabled={progress !== null} onClick={startAR}>
              ARを起動
            </button>
          ) : (
            <>
              <button onClick={() => engineRef.current?.react('wave')}>👋</button>
              <button className="shutter" onClick={shoot} aria-label="撮影" />
              <button onClick={() => engineRef.current?.react('jump')}>⤴︎</button>
            </>
          )}
        </div>
        {mode !== 'preview' && <div className="ui help">タップ: リアクション ／ 1本指: 回転 ／ 2本指: 移動 ／ ピンチ: 拡大縮小</div>}
      </div>
    </div>
  );
}

function PermissionGuide({ kind, onClose }: { kind: 'camera' | 'gyro'; onClose: () => void }) {
  const ios = /iPhone|iPad|iPod/.test(navigator.userAgent);
  return (
    <div className="ui modal">
      <h3>{kind === 'camera' ? 'カメラへのアクセスが拒否されました' : '動作と方向へのアクセスが拒否されました'}</h3>
      {kind === 'camera' ? (
        ios ? (
          <ol>
            <li>「設定」アプリ →「Safari」→「カメラ」を「確認」または「許可」に変更</li>
            <li>またはアドレスバーの「ぁあ」→「Webサイトの設定」→ カメラを「許可」</li>
            <li>このページを再読み込み</li>
          </ol>
        ) : (
          <ol>
            <li>アドレスバー左の鍵アイコン →「権限」→ カメラを「許可」</li>
            <li>Chromeの「設定」→「サイトの設定」→「カメラ」でも変更できます</li>
            <li>このページを再読み込み</li>
          </ol>
        )
      ) : ios ? (
        <ol>
          <li>Safariのタブを一度閉じて開き直すと、再度許可を求められます</li>
          <li>「設定」→「Safari」→「詳細」→「Webサイトデータ」で本サイトを削除してもリセットできます</li>
        </ol>
      ) : (
        <ol>
          <li>Chromeの「設定」→「サイトの設定」→「モーションセンサー」を許可</li>
        </ol>
      )}
      <p className="note">ジャイロなしでもキャラクターは固定表示されます。</p>
      <button onClick={onClose}>閉じる</button>
    </div>
  );
}
