# AR Avatar Summoner（デモ版：セミリアル／ちびキャラ）

PCブラウザで3Dパーツ（`.glb`）を組み合わせてキャラクターを作り、発行されたキャラクターIDとアクセスコード（またはQRコード）をスマホで入力すると、カメラ映像の上にそのキャラクターをAR表示するWebアプリのデモです。
作成画面の最初に **スタイル** を2つから選べます。

- **セミリアル**：少しリアル寄りの人物（最初の版を復活）
- **ちびキャラ**：アニメイラスト風の2頭身ミニキャラ。現在は試作の1体分のパーツのみ

![プレビュー](docs/preview.png)

```
demo.v2/
├─ frontend/            React + Vite + TypeScript + Three.js（/create と /ar を1つのコードで実装）
│  └─ public/assets/v1/ real/・chibi/ にスタイル別の .glb（Draco圧縮）とサムネイル、draco/ にデコーダ（自前配信）
├─ backend/             FastAPI + Pydantic v2 + SQLAlchemy（PostgreSQL 16 / Redis）。パーツ一覧は app/catalog.json
├─ tools/asset_pipeline       ちびキャラのパーツを Blender（bpy）で自動生成（build_chibi.py）＋共通ライブラリ
├─ tools/asset_pipeline_real  セミリアルのパーツを自動生成（最初の版のスクリプト）
├─ tools/glb_optimize   glTF-Transform による Draco 圧縮と名前整理
└─ docker-compose.yml   nginx + API + PostgreSQL + Redis
```

---

## 1. 動かし方

### A. Docker でまとめて起動（仕様どおりの構成）

`.env` を作って `JWT_SECRET` などを編集してから起動し、http://localhost:8080/create を開きます。

```bash
cp .env.example .env
docker compose up --build
```

### B. 開発モード（Mac / Linux）

Python **3.10 以上** が必要です。`uvicorn` などは仮想環境内に入れてください。
（コマンドの行末に `#` で始まるメモを付けて貼り付けないでください。Mac の zsh ではメモが引数として扱われ、`#` という名前のフォルダなどが作られます。）

DB と Redis だけ Docker で起動し、API を立ち上げます。

```bash
docker compose up -d db redis
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
DATABASE_URL=postgresql+psycopg://avatar:avatar@localhost:5432/avatar \
REDIS_URL=redis://localhost:6379/0 uvicorn app.main:app --reload
```

Docker を使わずに試すだけなら、SQLite＋インメモリ制限で起動できます。

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
DATABASE_URL=sqlite:///./dev.db REDIS_URL= uvicorn app.main:app --reload
```

フロントは別のターミナルで起動し、http://localhost:5173/create を開きます（`/api` は localhost:8000 へプロキシされます）。

```bash
cd frontend
npm install
npm run dev
```

### C. スマホで試す（HTTPS が必須）

カメラ・ジャイロ・WebXR は HTTPS でしか動きません。手軽なのは Cloudflare Tunnel です。

開発モードのときは `8080` を `5173` にします。

```bash
cloudflared tunnel --url http://localhost:8080
```

表示された `https://xxxx.trycloudflare.com` を `.env` の `PUBLIC_APP_URL` と `CORS_ORIGINS` に設定してください。QRコードのURLはこの値から作られます。Cloudflare 経由のときは `TRUSTED_IP_HEADER=CF-Connecting-IP` にします。
同じLAN内で試すだけなら `npm run dev:https` も使えます（自己署名証明書なので、ブラウザの警告を許可してください）。

### D. テスト

API テストは9件です。

```bash
cd backend
source .venv/bin/activate
pip install pytest
python -m pytest -q
```

### E. 3Dアセットの作り直し

Python 3.13 に `pip install bpy numpy pillow scikit-image`（Blender を Python モジュールとして使います）と Node 20 以上が必要です。スタイルごとにスクリプトが分かれています。

ちびキャラ（`assets/v1/chibi` に出力）：

```bash
tools/asset_pipeline/build.sh
```

セミリアル（`assets/v1/real` に出力）：

```bash
tools/asset_pipeline_real/build.sh
```

ちびキャラのサムネイルは Blender ではなく、実際の表示（トゥーン描画）を撮影して作ります。フロント（`npm run dev`）と API を起動した状態で実行してください（Playwright が必要です）。セミリアルのサムネイルは `build.sh` が Blender で描画します。

```bash
pip install playwright
playwright install chromium
python3 tools/thumbnails/make_thumbs.py --style chibi
```

ちびキャラの頭身・頭の大きさ・手足の太さは `tools/asset_pipeline/chibi.py` の先頭（`TORSO`・`ARM`・`LEG`・`GIRTH`・`HEAD_SCALE` など）、顔・目・髪の形は `chibi_head.py` で調整できます。

---

## 2. キャラクターのスタイル

どちらも MakeHuman（CC0）の人体データと Mixamo 互換リグ（ボーン名 `mixamorig:*`）を土台に、外部の3D素材を使わずスクリプトで自動生成しています。スタイルごとにリグ（`base_rig.glb`）とパーツ一式が別になっていて、パーツはスタイルをまたいで組み合わせられません。モーション（待機・手を振る・ジャンプ・歩く）は同じ動きを共有します。

| | セミリアル（`real`） | ちびキャラ（`chibi`） |
| --- | --- | --- |
| 見た目 | 少しリアル寄りの人物（身長約1.6m） | アニメイラスト風の約2頭身ミニキャラ（身長約0.74m）、短く細めの手足 |
| 描画 | 物理ベースのマテリアル（肌のシーン、角膜、髪の2パス描画）＋肌の毛穴・色ムラ・赤みのゾーン、テカリ抑制。`frontend/src/three/realMaterials.ts`（調整値は `REAL_SKIN`） | MToon のアニメ塗り＋色付きの輪郭線。`frontend/src/three/toonStyle.ts` |
| 照明 | 逆光を強めにしたスタジオ照明（環境光は弱めにして立体感を出す） | 選んだ色がほぼそのまま出る照明（逆光弱め＋半球光） |
| 顔 | 眼球・まつ毛・眉カードのある立体の顔。表情（BlendShape）はありません | 丸い頭に目・眉・口・頬紅の板を貼った顔。表情（BlendShape）あり |
| 自動の顔の動き | 頭の向きでカメラを見る、微動 | まばたき、視線（頭＋黒目）、表情の変化、照れの頬紅 |
| 髪 | 細い毛束カード、マット寄りの質感。根元を支点に毛束全体の角度が変わり、中間はしなり、毛先は遅れて大きく動く（下記、`REAL_HAIR`） | 大きな毛束の塊（SDF からメッシュ化、揺れなし） |
| パーツ数 | 顔2・服2・髪2・頭アクセ2・顔体アクセ2 | 顔1・服1・髪1（試作）。アクセサリーはまだありません |
| 生成スクリプト | `tools/asset_pipeline_real/` | `tools/asset_pipeline/build_chibi.py`（`chibi.py`・`chibi_head.py`） |

ちびキャラの作り方：

| 要素 | やり方 |
| --- | --- |
| 体と服 | 通常の大人サイズで服込みの体を作ってから、骨ごとに「関節を中心にした拡大縮小」（長さは胴 0.25・腕 0.25・脚 0.29 倍、骨と直角方向の太さはさらに 1.1〜1.15 倍）をスキンウェイトで混ぜて縮めています。骨の向きは変わらないので、モーションはそのまま使えます。 |
| 頭 | 横に広く頬が丸い卵形のメッシュを手続き的に作成（0.33m で設計し、`HEAD_SCALE` 1.1 倍＝約0.36m に拡大）。首の付け根は襟と頭で隠れます。 |
| 目・眉・口 | 頭の表面に貼った板。目は縦長で大きな黒目（グラデーション・瞳孔・下側の照り返し）とハイライト2つ、太めの上まぶたの線。 |
| 髪 | 頭を包む土台と、前髪9・横4・後ろ17本の毛束を距離関数（SDF）でなめらかにつなぎ、マーチングキューブでメッシュ化して約1.6万面に削減。 |

### 塗り（絵のタッチ）の調整（ちびキャラ）

`frontend/src/three/toonStyle.ts` の値を変えると、ちびキャラの全パーツの塗りが変わります。

| 値 | 意味 |
| --- | --- |
| `TOON_STYLE.<skin/hair/cloth>.shadeTint` | 影色＝元の色×この値。肌はピンク、髪・服は紫寄りにして灰色の影を避けています。 |
| `toony` / `shift` | 影の境目の硬さ（1でくっきり）／影の量（＋で影が減る）。 |
| `outline` / `outlineLightness` | 輪郭線の太さ（画面高さ比）／明るさ。線の色は元の色から自動で作ります（黒は使いません）。 |
| `rim` / `rimPower` | 縁の光の強さ／鋭さ。元の色を掛けるので、黒髪の縁が灰色になりません。 |
| `HAIR_GRADIENT` | 髪の根元と毛先の明るさ。 |
| `ANGEL_RING` | 天使の輪の強さと明るさ。 |

ちびキャラ用の照明（`stage.ts` の `addStudioLighting(…, 'toon')`）は、選んだ色がほぼそのまま出る強さ（キー光 2.5、逆光 0.35、半球光 0.6）にしています。

### BlendShape 一覧（ちびキャラの顔）

| カテゴリ | 名前 |
| --- | --- |
| 目（L/R 別） | `eyeClose_L/R`、`eyeSmile_L/R`、`eyeWide_L/R`、`eyeAngry_L/R`、`eyeSad_L/R`、`eyeHalf_L/R` |
| 眉 | `browUp`、`browDown`、`browAngry`、`browSad` |
| 口 | `mouthA`、`mouthI`、`mouthU`、`mouthE`、`mouthO`、`mouthSmile`、`mouthFrown` |

---

## 3. 実装した機能（要件との対応）

- **/create（PC / スマホ）**
  - スタイル（セミリアル／ちびキャラ）の選択。切り替えるとパーツと色はそのスタイルの初期値に戻ります
  - パーツとカラーの選択（色を「元の色」に戻すと `null` になります）
  - 360°回転・ズーム、モーション切替（待機・手を振る・ジャンプ・歩く）、スケール 0.5〜2.0
  - Turnstile を通過したあと保存すると、ID・6桁コード・QRコードを表示します
  - JWT を `sessionStorage` に保持し、PUT で上書き保存・DELETE で削除ができます。リロードしても編集を続けられます
  - **画面幅 768px 以下ではウィザード式UI**（スタイル → 顔 → 髪 → 服 → アクセ → 色 → 保存）。保存後は `/ar#id=…&code=…` へ自動遷移します
- **/ar（スマホ）**
  - ID・コードの入力欄は、前後の空白を取り除き大文字に揃えます
  - QRコードのURLフラグメント `#id=&code=` から自動入力し、読み取った直後に `history.replaceState` でURLから消します
  - 認証後のリロードでは、保存済みのトークンで `GET /characters/{id}` を呼び、最新の構成を取得します
  - 標準モード（WebXR）：hit-test による平面検出、レティクル、タップで配置、Light Estimation、影を受ける床
  - フォールバックモード（iOS など）：自動で切り替えて通知します。「ARを起動」ボタンを押した時点でカメラとジャイロの許可を求め、背面カメラの映像に丸い影付きでキャラクターを重ねます
  - **置き直すボタン**：WebXR / フォールバック時に再配置できます
  - ジェスチャー：タップでリアクション（crossFade で遷移）、1本指で回転、2本指で移動（フォールバック時）、ピンチで拡大縮小（0.5〜2.0）
  - 撮影：フォールバック時は映像フレームと WebGL 画面を合成した PNG を保存します。WebXR 時は Camera Access API に対応した端末だけが合成撮影でき、非対応の端末には「撮影モード（フォールバック描画）へ切替」を案内します
  - 読み込み中のプログレスバー、権限が拒否されたときの解除手順、401・410・429・通信エラーの表示
- **自動表情・視線（FaceController）**（ちびキャラ。セミリアルは頭の向きと微動のみ）
  - まばたき（2〜6秒間隔、15%で2回連続、笑顔の目のときは停止）
  - カメラ目線：頭ボーンにアニメーションの上から加算回転（左右±25°・上下±12°）し、残りの角度は虹彩・ハイライトのテクスチャ offset で目だけ動かします。キャラの向き（ARでの回転）も考慮します
  - 視線の微動（0.5〜2.5秒ごとのサッケード）
  - 眉・口元のゆっくりしたノイズ微動
  - タップ / 手を振る / ジャンプ での表情変化（喜び・驚き・照れ）。照れでは頬紅が濃くなります
  - 表情の見本：`docs/screenshots/expressions.png`
- **API**
  - `parts_config` に `style`（`"real"` / `"chibi"`）を追加しました。省略時（以前に保存したデータ）はセミリアルとして扱い、パーツIDはスタイルごとに検証します。`GET /presets` はスタイル別（`styles.real` / `styles.chibi`）に一覧・リグURL・初期値を返します
  - 仕様5章の6本のエンドポイントと、共通のエラー形式を実装しました。Pydantic のバリデーションエラーも `400 VALIDATION_ERROR` で返します
  - ID とコードは指定の32文字セットから `secrets.choice` で生成します。コードは Argon2id でハッシュ化し、ID が衝突したときは最大5回まで作り直します
  - JWT は HS256・24時間で、`sub` とパスの `{id}` が一致するかを確認します
  - レート制限は3種類です。認証は IP ごとに1分5回失敗で15分ブロック、キャラごとに15分10回失敗で15分ロックします。作成は IP ごとに1時間10件までです。保存先は Redis で、未設定ならメモリを使います
  - 期限切れは `410` を返します。日次の削除バッチは `python -m scripts.cleanup_expired` です
- **アセット**：Draco 圧縮、WebP テクスチャ、Draco デコーダの自前配信、`/assets/v1` への immutable キャッシュ指定（nginx）

---

## 4. 仕様との差分・注意点

| 項目 | 内容 |
| --- | --- |
| ポリゴン数 | 合体後の最大は、セミリアル **約 73,000 tris**（顔 11,532 + 体 18,212 + 髪 40,810 + アクセ）、ちびキャラ **約 42,800 tris**（顔 8,720 + 体 18,060 + 髪 15,999）で、仕様の 25,000 tris を超えています。ダウンロード量はどちらも 5MB 以内です。 |
| ちびキャラ（試作） | パーツは各1種類のみで、アクセサリー・髪の揺れものは未実装です。確認後に増やす予定です。 |
| 初期姿勢 | MakeHuman の初期姿勢である **Aポーズ** のままです（仕様はTポーズ）。全パーツが同じリグを共有しているので、表示に影響はありません。Mixamo のアニメーションを流用するには、リターゲットかTポーズへの変換が必要です。 |
| アニメーション | Mixamo の素材は再配布できないため、待機・手を振る・ジャンプ・歩くの4種類をキーフレームで自作しました。 |
| 認証API | 存在しないIDで認証したときも、ID の存在を推測されないよう **401** を返します。404 は JWT 付きの取得・更新・削除で使います。 |
| Turnstile | 未設定のときは Cloudflare のテスト用キー（必ず通過）で動きます。本番では `VITE_TURNSTILE_SITEKEY` と `TURNSTILE_SECRET` を設定してください。 |
| CDN | デモでは nginx から配信しています。R2 などを使う場合は `ASSET_BASE_URL` を変更してください。 |
| 動作確認の範囲 | ヘッドレス Chrome で確認済み：API テスト、`/create`（PC・スマホ幅のウィザード、両スタイルの切り替え）の描画、`/ar` のプレビュー（両スタイル）、表情の切り替え、まばたきの発生（30秒で約6回）、カメラ方向への視線、髪の揺れ、`/ar` の QR ログイン・リロード時の復帰・タップリアクション。**WebXR の hit-test・Light Estimation、iOS のジャイロ・カメラ合成、Camera Access による撮影は実機未確認です。** |

## 5. ライセンス

- 人体ベースメッシュ、モーフ、Mixamo 互換リグとウェイト、肌マスク：MakeHuman / MPFB2 の **CC0** 素材です。
- 服・髪・靴・アクセサリー・眼球・テクスチャ・アニメーション：このリポジトリのスクリプトで生成しました。
- three.js（MIT）、@pixiv/three-vrm（MIT）、@pixiv/three-vrm-springbone（MIT）、glTF-Transform（MIT）、Draco（Apache-2.0）

## 6. 2026-12-05 検証で直した不具合

| 不具合 | 原因 | 対応 |
| --- | --- | --- |
| 3D画面が真っ黒でキャラが見えない | 輪郭線の太さ `outlineWidthFactor: 1.2`（画面高さ比）と、輪郭線マテリアルが表面も描いていた | `0.0028` に変更し、輪郭線は `BackSide` のみ描画 |
| 表情・まばたきが一切動かない | 部品を組み立て直す際に表情の名前が失われ（"0"〜"22"）、制御も肌の部分だけに効いていた | 名前をコピーし、顔の全パーツに名前で反映 |
| 黒目が動かない・照れで頬紅が変わらない | 未実装 | 虹彩・ハイライトのテクスチャ offset、頬紅の不透明度を実装 |
| 待機中の首の動きが消える／ARで別方向を見る | 頭の回転をアニメーションごと上書きし、キャラの向きを無視していた | アニメーションに加算する方式に変更し、キャラの向き基準で計算。WebXR では XR カメラを使用 |
| 髪が白っぽい灰色になる | matcap 全体が明るく、色に加算されていた | 天使の輪の帯以外は黒の matcap に変更 |
| 首・手の肌が白い | 体側の肌（`MAT_Skin_body`）が肌として扱われず、色も灰色で書き出されていた | 顔と同じ肌色に統一（フロントとパイプラインの両方） |
| ロングヘアが顔を覆う | 前髪の一部をあご下まで伸ばしていた | 前髪は眉の高さまでにし、顔の前を避ける範囲を首元まで広げて再生成 |
| サムネイルが崩れている | Blender（Cycles）描画のまま | 実際の表示を撮影する `tools/thumbnails/make_thumbs.py` に変更 |
| `docs/screenshots` が別アプリの画面 | — | このアプリの画面に差し替え、表情の見本を追加 |
| `three-vrm` の型定義を偽装した `src/types/three-vrm.d.ts` | 実際の値（文字列）と異なる enum を宣言していた | 削除（ライブラリ同梱の型を使用） |

## 7. 2026-12-05 スタイルを2択に変更

| 変更 | 内容 |
| --- | --- |
| 等身の高いアニメ調を廃止 | 参考イメージに届かなかったため、「セミリアル」と「ちびキャラ」の2択に変更 |
| セミリアル | 最初の版の素材・マテリアルを `assets/v1/real` と `realMaterials.ts` に戻しました。眉の乱れ（薄い毛のカードが点々と残る）と髪の外側の細かい点は、透過のしきい値を上げて改善 |
| ちびキャラ | 新規作成（`tools/asset_pipeline/build_chibi.py`）。顔・服・髪を1種類ずつ試作。その後2頭身に変更し、目を大きく低い位置に、口を小さく、輪郭を丸く、頬紅を大きく調整 |
| データ | `parts_config.style` を追加。以前の保存データ（style なし）はセミリアルとして表示 |
| セミリアルの質感（A案） | 肌：粗さ（ラフネス）を上げ、スペキュラ・シーンを下げてテカリを抑制。毛穴（細かい法線のタイル）、まだらな色ムラ、頬・鼻・耳・あごの赤みと目の下のくすみを追加。髪：光沢を抑制。服：布目の凹凸を強め、少しマットに。照明：環境光を 0.85→0.6 に下げて陰影を強調。比較：`docs/screenshots/real-compare.png` |
| セミリアルの形（B案） | `tools/asset_pipeline_real/build_assets.py` で再生成。顔：眉骨を前に出して目元に影、まぶたのくぼみ、上唇の山（キューピッドボウ）・人中、ほうれい線をわずかに追加（`REAL_STRUCTURE`、両方の顔に共通）。髪：毛束を約2.2倍に増やし幅を約半分、毛先を細く。顔の前を横切る毛束を除外し、前髪の幅を広げ毛先を不揃いに。眉：毛を2倍・細く。まつ毛：テクスチャを細かく。髪のポリゴン数はボブ約3.3万・ロング約4.1万 tris に増加。比較：`docs/screenshots/real-ab-compare.png` |
| セミリアルの髪の調整 | 髪の艶を抑制（粗さ 0.72→0.88、スペキュラ 0.25→0.14、シーンなし、環境反射 0.45→0.3。頭皮キャップもマットに）。毛先の揺れを追加：ボーンを使わず頂点シェーダーで、毛先ほど大きく（根元は固定）ゆっくり揺らし、ジャンプや歩行で頭が動くと毛先が少し遅れてついてくる。強さは `realMaterials.ts` の `REAL_HAIR`（`sway`・`lag` など）で調整 |
| セミリアルの髪の3段階の動き | 毛束を根元・中間・毛先に分け、それぞれを頭の速度で動く「ばね」にしました。**根元**：硬く素早いばねで、毛束全体の角度は変わるが移動量は小さい（根元からの直線のてこ）。**中間**：やや遅れて少し行き過ぎるばねを、なめらかな2次曲線で効かせ、直線ではなくしなる形に。**毛先**：いちばん柔らかく遅れて大きく行き過ぎるばねで、ジャンプでは上昇時に下へ、着地時に上へ大きく動く。3つを毛束に沿ってなめらかに合成し、長い毛ほど大きく、毛束ごとに強さを少しずつ変えています。ばねの硬さ・減衰・強さ・最大量は `REAL_HAIR.root/mid/tip` で調整 |
| 髪の角度の動きを強化 | 根元のばねを「毛束全体を根元のまわりに回す」動きとして大きくしました（根元の点は頭皮に固定、先へ行くほど大きく動く）。頭やキャラ自体の回転にも反応して毛束が回り込むように振れます（`REAL_HAIR.turn`）。待機中も毛束全体がゆっくり揺れます（`breeze`）。外へ振れた分だけ毛束を持ち上げ、長さが伸びて見えないようにしました |
