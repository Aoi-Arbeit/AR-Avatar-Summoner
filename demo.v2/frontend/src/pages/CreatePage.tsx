import { type Dispatch, type SetStateAction, useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import QRCode from 'qrcode';
import { api, errorMessage, session } from '../api/client';
import { COLOR_KEYS, styleOf, type CategoryKey, type ColorKey, type CreateResponse, type PartsConfig, type Presets, type StyleKey, type StylePresets } from '../api/types';
import { AvatarViewport } from '../components/AvatarViewport';
import { Turnstile } from '../components/Turnstile';
import { defaultConfig, type Motion } from '../three/assembler';

const CAT_LABEL: Record<CategoryKey, string> = {
  face: '顔',
  body: '服込み体',
  hair: '髪型',
  accessories_head: 'アクセサリー（頭）',
  accessories_face_body: 'アクセサリー（顔・体）',
};
const COLOR_LABEL: Record<ColorKey, string> = {
  hair_color: '髪',
  eye_color: '瞳',
  skin_color: '肌',
  top_color: 'トップス',
  bottom_color: 'ボトムス',
  shoes_color: '靴',
  accessory_color: 'アクセサリー',
};
const MOTIONS: [Motion, string][] = [
  ['idle', '待機'],
  ['wave', '手を振る'],
  ['jump', 'ジャンプ'],
  ['walk', '歩く'],
];

interface Saved extends CreateResponse {
  qr: string;
}

const STYLE_NOTE: Record<StyleKey, string> = {
  real: '少しリアル寄りの人物',
  chibi: 'アニメイラスト風のちびキャラ',
};

const WIZARD_STEPS: { key: CategoryKey | 'style' | 'colors' | 'save'; label: string }[] = [
  { key: 'style', label: 'スタイル' },
  { key: 'face', label: '顔' },
  { key: 'hair', label: '髪型' },
  { key: 'body', label: '服' },
  { key: 'accessories_head', label: '頭のアクセサリー' },
  { key: 'accessories_face_body', label: '顔・体のアクセサリー' },
  { key: 'colors', label: 'カラー' },
  { key: 'save', label: '保存' },
];

/** one-click character type: face / hair / clothes switched together (only styles that have such parts) */
type Gender = 'boy' | 'girl';
const GENDER_SETS: Partial<Record<StyleKey, Record<Gender, { face: number; hair: number; body: number }>>> = {
  chibi: {
    boy: { face: 103, hair: 114, body: 106 },
    girl: { face: 101, hair: 108, body: 104 },
  },
};
const GENDER_LABEL: [Gender, string][] = [
  ['boy', '男の子'],
  ['girl', '女の子'],
];

function genderOf(cfg: PartsConfig): Gender | null {
  const sets = GENDER_SETS[styleOf(cfg)];
  if (!sets) return null;
  for (const [g] of GENDER_LABEL) {
    const s = sets[g];
    if (cfg.face === s.face && cfg.hair === s.hair && cfg.body === s.body) return g;
  }
  return null;
}

function useNarrow() {
  const [narrow, setNarrow] = useState(() => typeof window !== 'undefined' && window.innerWidth <= 768);
  useEffect(() => {
    const m = window.matchMedia('(max-width: 768px)');
    const on = () => setNarrow(m.matches);
    m.addEventListener('change', on);
    return () => m.removeEventListener('change', on);
  }, []);
  return narrow;
}

export default function CreatePage() {
  const [presets, setPresets] = useState<Presets | null>(null);
  const [cfg, setCfg] = useState<PartsConfig | null>(null);
  const [name, setName] = useState('マイキャラ1号');
  const [motion, setMotion] = useState<{ name: Motion; nonce: number }>({ name: 'idle', nonce: 0 });
  const [tab, setTab] = useState<'parts' | 'colors'>('parts');
  const [token, setToken] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);
  const [saved, setSaved] = useState<Saved | null>(null);
  const [editing, setEditing] = useState<{ character_id: string; token: string } | null>(null);
  const [wizardStep, setWizardStep] = useState(0);
  const narrow = useNarrow();
  const navigate = useNavigate();

  useEffect(() => {
    api
      .presets()
      .then(async (p) => {
        setPresets(p);
        // restore an edit session (reload during editing)
        const ed = session.load('edit');
        if (ed) {
          try {
            const c = await api.get(ed.character_id, ed.token);
            setCfg({ ...c.parts_config, colors: { ...c.parts_config.colors } });
            setName(c.name);
            setEditing(ed);
            return;
          } catch {
            session.clear('edit');
          }
        }
        setCfg(defaultConfig(p.styles[p.default_style]));
      })
      .catch((e) => setMsg({ kind: 'err', text: 'カタログの取得に失敗しました: ' + errorMessage(e) }));
  }, []);

  const onToken = useCallback((t: string | null) => setToken(t), []);

  if (!presets || !cfg) {
    return <div className="page-center">{msg ? <p className="err">{msg.text}</p> : <p>読み込み中…</p>}</div>;
  }

  const sp = presets.styles[styleOf(cfg)];
  /** switching style swaps the whole part set (parts do not fit across styles); colours reset to the style's defaults */
  const setStyle = (k: StyleKey) => {
    if (k === styleOf(cfg)) return;
    setCfg({ ...defaultConfig(presets.styles[k]), scale: cfg.scale });
  };
  const setPart = (cat: CategoryKey, id: number) => {
    setCfg((c) => {
      if (!c) return c;
      const n = structuredClone(c);
      if (cat === 'accessories_head') n.accessories = [id, n.accessories[1]];
      else if (cat === 'accessories_face_body') n.accessories = [n.accessories[0], id];
      else n[cat] = id;
      return n;
    });
  };
  const selected = (cat: CategoryKey) =>
    cat === 'accessories_head' ? cfg.accessories[0] : cat === 'accessories_face_body' ? cfg.accessories[1] : cfg[cat];
  const setGender = (g: Gender) => {
    const s = GENDER_SETS[styleOf(cfg)]?.[g];
    if (!s) return;
    setCfg((c) => (c ? { ...c, face: s.face, hair: s.hair, body: s.body } : c));
  };
  const setColor = (k: ColorKey, v: string | null) => setCfg((c) => (c ? { ...c, colors: { ...c.colors, [k]: v } } : c));

  const save = async (asNew: boolean) => {
    setBusy(true);
    setMsg(null);
    try {
      if (editing && !asNew) {
        await api.update(editing.character_id, editing.token, name, cfg);
        setMsg({ kind: 'ok', text: `${editing.character_id} を上書き保存しました。スマホ側はリロードで最新になります。` });
      } else {
        const r = await api.create(name, cfg, token);
        const qr = await QRCode.toDataURL(r.qr_payload, { margin: 1, width: 360, errorCorrectionLevel: 'M' });
        setSaved({ ...r, qr });
        const ed = { character_id: r.character_id, token: r.token };
        session.save('edit', ed);
        setEditing(ed);
        setMsg({ kind: 'ok', text: '保存しました。スマホでQRコードを読み取ってください。' });
        if (narrow) {
          navigate(`/ar#id=${encodeURIComponent(r.character_id)}&code=${encodeURIComponent(r.access_code)}`, { replace: true });
        }
      }
    } catch (e) {
      setMsg({ kind: 'err', text: errorMessage(e) });
      if (window.turnstile) window.turnstile.reset();
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    if (!editing) return;
    if (!confirm(`${editing.character_id} を削除します。元に戻せません。よろしいですか？`)) return;
    try {
      await api.remove(editing.character_id, editing.token);
      session.clear('edit');
      setEditing(null);
      setSaved(null);
      setMsg({ kind: 'ok', text: '削除しました。' });
    } catch (e) {
      setMsg({ kind: 'err', text: errorMessage(e) });
    }
  };

  return (
    <div className={narrow ? 'create narrow' : 'create'}>
      <header className="topbar">
        <h1>AR Avatar Summoner <small>クリエイター</small></h1>
        {editing && <span className="badge">編集中: {editing.character_id}</span>}
      </header>
      <main>
        <AvatarViewport presets={presets} config={cfg} motion={motion} />
        {narrow ? (
          <WizardPanel
            cfg={cfg}
            setCfg={setCfg}
            presets={presets}
            sp={sp}
            setStyle={setStyle}
            setGender={setGender}
            step={wizardStep}
            setStep={setWizardStep}
            selected={selected}
            setPart={setPart}
            setColor={setColor}
            name={name}
            setName={setName}
            setMotion={setMotion}
            busy={busy}
            token={token}
            onToken={onToken}
            msg={msg}
            editing={editing}
            save={save}
          />
        ) : (
          <aside className="panel">
            <label className="field">
              <span>キャラクター名</span>
              <input value={name} maxLength={50} onChange={(e) => setName(e.target.value)} />
            </label>
            {renderStyleSection(presets, styleOf(cfg), setStyle)}
            {renderGenderSection(cfg, sp, setGender)}
            <div className="tabs">
              <button className={tab === 'parts' ? 'on' : ''} onClick={() => setTab('parts')}>パーツ</button>
              <button className={tab === 'colors' ? 'on' : ''} onClick={() => setTab('colors')}>カラー</button>
            </div>
            {tab === 'parts' &&
              (Object.keys(CAT_LABEL) as CategoryKey[]).map((cat) => renderPartSection(cat, sp, selected, setPart))}
            {tab === 'colors' && renderColorSection(cfg, setColor)}
            <section>
              <h3>スケール <code>{cfg.scale.toFixed(2)}×</code></h3>
              <input type="range" min={0.5} max={2} step={0.05} value={cfg.scale} onChange={(e) => setCfg({ ...cfg, scale: Number(e.target.value) })} />
            </section>
            <section>
              <h3>モーション</h3>
              <div className="row">
                {MOTIONS.map(([m, l]) => (
                  <button key={m} onClick={() => setMotion({ name: m, nonce: Date.now() })}>{l}</button>
                ))}
              </div>
            </section>
            {renderSaveSection({ busy, token, editing, save, onToken, msg, saved, setEditing, setSaved, remove })}
          </aside>
        )}
      </main>
    </div>
  );
}

function renderStyleSection(presets: Presets, current: StyleKey, setStyle: (k: StyleKey) => void) {
  return (
    <section className="styles">
      <h3>スタイル</h3>
      <div className="row style-pick">
        {presets.style_order.map((k) => (
          <button key={k} className={k === current ? 'style on' : 'style'} onClick={() => setStyle(k)}>
            <b>{presets.styles[k].label}</b>
            <small>{STYLE_NOTE[k]}</small>
          </button>
        ))}
      </div>
    </section>
  );
}

function renderGenderSection(cfg: PartsConfig, sp: StylePresets, setGender: (g: Gender) => void) {
  const sets = GENDER_SETS[styleOf(cfg)];
  if (!sets) return null;
  const has = (cat: 'face' | 'hair' | 'body', id: number) => sp.categories[cat].some((p) => p.id === id);
  if (!GENDER_LABEL.every(([g]) => has('face', sets[g].face) && has('hair', sets[g].hair) && has('body', sets[g].body))) return null;
  const cur = genderOf(cfg);
  return (
    <section className="gender">
      <h3>キャラクタータイプ <small>（顔・髪型・服をまとめて切り替え）</small></h3>
      <div className="row">
        {GENDER_LABEL.map(([g, l]) => (
          <button key={g} className={cur === g ? 'on' : ''} aria-pressed={cur === g} onClick={() => setGender(g)}>{l}</button>
        ))}
      </div>
    </section>
  );
}

function renderPartSection(cat: CategoryKey, presets: StylePresets, selected: (c: CategoryKey) => number, setPart: (cat: CategoryKey, id: number) => void) {
  if (presets.categories[cat].length <= 1 && presets.categories[cat][0]?.id === 0) return null; // nothing to choose yet
  return (
    <section key={cat}>
      <h3>{CAT_LABEL[cat]}</h3>
      <div className="thumbs">
        {presets.categories[cat].map((p) => (
          <button key={p.id} className={selected(cat) === p.id ? 'thumb on' : 'thumb'} onClick={() => setPart(cat, p.id)} title={p.label}>
            {p.thumbnail_url ? <img src={p.thumbnail_url} alt={p.label} /> : <div className="none">なし</div>}
            <span>{p.label}</span>
          </button>
        ))}
      </div>
    </section>
  );
}

function renderColorSection(cfg: PartsConfig, setColor: (k: ColorKey, v: string | null) => void) {
  return (
    <section>
      {COLOR_KEYS.map((k) => (
        <div className="color-row" key={k}>
          <span>{COLOR_LABEL[k]}</span>
          <input type="color" value={cfg.colors[k] ?? '#ffffff'} onChange={(e) => setColor(k, e.target.value.toUpperCase())} />
          <code>{cfg.colors[k] ?? 'パーツ本来の色'}</code>
          <button className="small" onClick={() => setColor(k, null)} disabled={!cfg.colors[k]}>元の色</button>
        </div>
      ))}
    </section>
  );
}

interface RenderSaveProps {
  busy: boolean;
  token: string | null;
  editing: { character_id: string; token: string } | null;
  save: (asNew: boolean) => Promise<void>;
  onToken: (t: string | null) => void;
  msg: { kind: 'ok' | 'err'; text: string } | null;
  saved: Saved | null;
  setEditing: (v: { character_id: string; token: string } | null) => void;
  setSaved: (v: Saved | null) => void;
  remove: () => Promise<void>;
}

function renderSaveSection({ busy, token, editing, save, onToken, msg, saved, setEditing, setSaved, remove }: RenderSaveProps) {
  return (
    <section className="save">
      {!editing && <Turnstile onToken={onToken} />}
      <div className="row">
        {editing ? (
          <>
            <button className="primary" disabled={busy} onClick={() => save(false)}>上書き保存</button>
            <button disabled={busy} onClick={() => { session.clear('edit'); setEditing(null); setSaved(null); }}>新規作成に切替</button>
            <button className="danger" disabled={busy} onClick={remove}>削除</button>
          </>
        ) : (
          <button className="primary" disabled={busy || !token} onClick={() => save(true)}>
            {token ? '保存してコードを発行' : 'Bot確認中…'}
          </button>
        )}
      </div>
      {msg && <p className={msg.kind === 'ok' ? 'ok' : 'err'}>{msg.text}</p>}
      {saved && (
        <section className="result">
          <h3>スマホで召喚</h3>
          <img className="qr" src={saved.qr} alt="QRコード" />
          <dl>
            <dt>キャラクターID</dt>
            <dd className="mono big">{saved.character_id}</dd>
            <dt>アクセスコード</dt>
            <dd className="mono big">{saved.access_code}</dd>
            <dt>有効期限</dt>
            <dd>{new Date(saved.expires_at).toLocaleString('ja-JP')}</dd>
          </dl>
          <p className="note">アクセスコードはこの画面でのみ表示されます。控えておいてください。</p>
        </section>
      )}
    </section>
  );
}

interface WizardPanelProps {
  cfg: PartsConfig;
  setCfg: Dispatch<SetStateAction<PartsConfig | null>>;
  presets: Presets;
  sp: StylePresets;
  setStyle: (k: StyleKey) => void;
  setGender: (g: Gender) => void;
  step: number;
  setStep: (n: number) => void;
  selected: (cat: CategoryKey) => number;
  setPart: (cat: CategoryKey, id: number) => void;
  setColor: (k: ColorKey, v: string | null) => void;
  name: string;
  setName: (v: string) => void;
  setMotion: (m: { name: Motion; nonce: number }) => void;
  busy: boolean;
  token: string | null;
  onToken: (t: string | null) => void;
  msg: { kind: 'ok' | 'err'; text: string } | null;
  editing: { character_id: string; token: string } | null;
  save: (asNew: boolean) => Promise<void>;
}

function WizardPanel({ cfg, setCfg, presets, sp, setStyle, setGender, step, setStep, selected, setPart, setColor, name, setName, setMotion, busy, token, onToken, msg, editing, save }: WizardPanelProps) {
  const cat = WIZARD_STEPS[step].key;
  const canPrev = step > 0;
  const canNext = step < WIZARD_STEPS.length - 1;
  return (
    <div className="wizard">
      <div className="wizard-dots">
        {WIZARD_STEPS.map((s, i) => (
          <button key={s.key} className={i === step ? 'on' : ''} onClick={() => setStep(i)} aria-label={s.label} />
        ))}
      </div>
      <div className="wizard-label">{WIZARD_STEPS[step].label}</div>
      <div className="wizard-content">
        {cat === 'style' ? (
          <>
            {renderStyleSection(presets, styleOf(cfg), setStyle)}
            {renderGenderSection(cfg, sp, setGender)}
          </>
        ) : cat === 'colors' ? (
          renderColorSection(cfg, setColor)
        ) : cat === 'save' ? (
          <section>
            <label className="field">
              <span>キャラクター名</span>
              <input value={name} maxLength={50} onChange={(e) => setName(e.target.value)} />
            </label>
            <section>
              <h3>スケール <code>{cfg.scale.toFixed(2)}×</code></h3>
              <input type="range" min={0.5} max={2} step={0.05} value={cfg.scale} onChange={(e) => setCfg((c) => (c ? { ...c, scale: Number(e.target.value) } : c))} />
            </section>
            <section>
              <h3>モーション</h3>
              <div className="row">
                {MOTIONS.map(([m, l]) => (
                  <button key={m} onClick={() => setMotion({ name: m, nonce: Date.now() })}>{l}</button>
                ))}
              </div>
            </section>
            <section className="save">
              {!editing && <Turnstile onToken={onToken} />}
              {editing ? (
                <button className="primary" disabled={busy} onClick={() => save(false)}>上書き保存</button>
              ) : (
                <button className="primary" disabled={busy || !token} onClick={() => save(true)}>
                  {token ? '保存して召喚' : 'Bot確認中…'}
                </button>
              )}
              {msg && <p className={msg.kind === 'ok' ? 'ok' : 'err'}>{msg.text}</p>}
            </section>
          </section>
        ) : (
          renderPartSection(cat, sp, selected, setPart) ?? <p className="note">このスタイルにはまだ選べるパーツがありません。</p>
        )}
      </div>
      <div className="wizard-nav">
        <button disabled={!canPrev} onClick={() => setStep(step - 1)}>前へ</button>
        <button disabled={!canNext} onClick={() => setStep(step + 1)}>次へ</button>
      </div>
    </div>
  );
}
