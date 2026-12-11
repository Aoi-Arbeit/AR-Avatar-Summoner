# AR Avatar Summoner

パーツを組み合わせたキャラクターを作成し、スマートフォンの AR 空間に召喚するアプリです。現在は開発途中であり、公開・本番利用はできません。

## 構成

- [frontend/](frontend/README.md): React、TypeScript、Vite、Three.js による作成画面・スマートフォン AR 画面
- [backend/](backend/README.md): FastAPI、SQLAlchemy、SQLite による API
- [specification.md](specification.md): 目標仕様
- [design.md](design.md): AI Agent 拡張の設計
- [AGENTS.md](AGENTS.md): 開発エージェント向け指針

仕様書は目標であり、実装済み機能の一覧ではありません。

## 進捗

| 領域 | 現状 |
| --- | --- |
| キャラクター作成画面 | パーツ・人格の入力、プリミティブ図形による 3D プレビュー、保存リクエスト、QR コード発行を実装 |
| 保存・認証 API | キャラクターと人格の保存、ID・アクセスコード認証、JWT 発行、トークン必須の更新 API を実装 |
| クリエイター支援 | キーワードによる固定プリセット API を実装。画面と API の連携は正常 |
| 対話 Agent | テキスト・場面説明を使うルールベース応答の API のみ。LLM や画像認識は未実装 |
| スマートフォン AR | ログイン画面、カメラプレビュー、WebXR 平面検出・ヒットテスト配置、カメラ＋3D 合成撮影を実装 |
| アセット・拡張 | GLB アセット、パーツ合成、ゲームマスター Agent、位置・天候連携は未実装 |
| 品質・安全性 | 自動テスト（6 件）あり。JWT 秘密鍵の環境変数化、レート制限、CORS 制限を実装。固定 JWT 秘密鍵のデフォルト値は非推奨 |

## 起動方法

前提: Python 3 と Node.js（推奨 18 以上）がインストールされていること。コマンドはすべてリポジトリのルート（`README.md` と同じ階層）で実行します。SQLite のファイルはカレントディレクトリ基準で作られるため、場所を揃えることが重要です。

### 0. バックエンドの秘密鍵設定（初回のみ）

起動前に `.env` を作成し、`SECRET_KEY` を設定してください。未設定だとサーバーが起動しません。

```sh
# 例: プロジェクトルートで実行
cp backend/.env.example .env
# .env の SECRET_KEY にランダム値を設定
backend/venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(48))'
```

`.env` は `.gitignore` で除外済みです。コミットしないでください。

### 1. バックエンドの起動

```sh
# 初回のみ: 仮想環境の作成と依存関係のインストール
python3 -m venv backend/venv
backend/venv/bin/python -m pip install -r backend/requirements.txt

# 初回のみ: DB テーブルの作成（ルートに ar_avatar.db が作られる）
backend/venv/bin/python -c 'from backend.database import engine; from backend.models import Base; Base.metadata.create_all(bind=engine)'

# 起動（http://127.0.0.1:8000）
backend/venv/bin/python -m uvicorn backend.main:app --reload --port 8000
```

起動すると `http://127.0.0.1:8000/docs` に API ドキュメント（Swagger UI）が表示されます。2 回目以降は最後の起動コマンドだけで構いません。

### 2. フロントエンドの起動

別のターミナルで実行します。Vite は HTTP で起動し、Cloudflare Tunnel から転送を受けられるよう `0.0.0.0` で待ち受けます。

```sh
cd frontend
npm install   # 初回のみ
npm run dev -- --host 0.0.0.0
```

Vite の `/api` は同じPCの `http://localhost:8000` に転送されます。バックエンドを先に起動してください。

### 3. スマートフォンから HTTPS でアクセスする

mkcert 証明書を端末ごとに信頼設定する代わりに、Cloudflare Quick Tunnel を使います。macOS では初回に `cloudflared` をインストールします。

```sh
brew install cloudflared
cloudflared tunnel --url http://localhost:5173
```

表示された `https://....trycloudflare.com` の URL をスマートフォンで開きます。AR 画面はその URL の末尾に `/ar` を付けます。Vite と `cloudflared` の両方を起動したままにしてください。Tunnel の URL は起動ごとに変わるため、QR コードはその URL からクリエイター画面を開いて作成してください。停止するには各ターミナルで `Ctrl+C` を押します。

Quick Tunnel は開発・一時的なテスト用で、URLを知る人がアクセスできる状態になります。アクセスコードを含む QR を不用意に共有しないでください。テスト終了後は `cloudflared` を停止してください。安定したURLやアクセス制御が必要な場合は、Cloudflare アカウントで名前付き Tunnel と Access ポリシーを設定してください。

WebXR AR は対応する Android 端末・ブラウザが必要です。iOS Safari は WebXR immersive AR をサポートしないため、カメラ重畳モードを試してください。

### 4. 停止方法

どちらのターミナルも `Ctrl+C` で停止します。`ar_avatar.db` は削除しない限り保持され、次回起動時に再利用されます。

## 実験方法

### A. API 単体の確認（curl）

バックエンド起動中に実行します。まずキャラクターを作成し、返ってきた `character_id` と `access_code` を後続のコマンドに使います。

```sh
# 1. キャラクター作成（ID とアクセスコードが返る）
curl -s -X POST http://127.0.0.1:8000/api/v1/characters \
  -H 'Content-Type: application/json' \
  -d '{"name":"テスト","parts_config":{"face":1,"body":1,"hair":1,"accessories":[]},"agent_persona":{"first_person":"ボク"}}'

# 2. 認証（1. の ID とコードを代入）。JWT トークンとキャラクター情報が返る
curl -s -X POST http://127.0.0.1:8000/api/v1/characters/auth \
  -H 'Content-Type: application/json' \
  -d '{"character_id":"CHAR-XXXXXXXX","access_code":"XXXXXX"}'

# 3. プリセット生成（キーワード: クール／魔法／爽やか など）
curl -s -X POST http://127.0.0.1:8000/api/v1/agent/generate-preset \
  -H 'Content-Type: application/json' \
  -d '{"instruction":"クールなサイバー系で頼む"}'

# 4. 対話応答（発話テキストと場面説明からセリフとモーションが返る）
curl -s -X POST http://127.0.0.1:8000/api/v1/agent/interact \
  -H 'Content-Type: application/json' \
  -d '{"character_id":"CHAR-XXXXXXXX","user_message":"こんにちは","scene_description":"室内のデスクの上"}'

# 5. パーツ更新（JWT トークンが必要。自分のキャラクターのみ更新可能）
curl -s -X PUT http://127.0.0.1:8000/api/v1/characters/CHAR-XXXXXXXX \
  -H 'Content-Type: application/json' \
  -H 'Authorization: Bearer <トークン>' \
  -d '{"face":2,"body":2,"hair":3,"accessories":[1]}'
```

期待される結果の例: 1 は 201 で `access_code`（6 桁の英数字）を含む JSON、2 は `token` と `agent_persona` を含む JSON、3 は「クール」で `hair_color: #00FFFF` のプリセット、4 は `animation_clip: wave` の応答。誤ったコードで 2 を実行すると 401 が返ります。5 はトークンなしで 401、他人のキャラクター ID で 403 が返ります。

### B. ブラウザでの確認（PC クリエイター画面）

1. `http://localhost:5173` を開く。
2. パーツを選び、名前と人格（性格・一人称・話し方）を入力する。
3. 「キャラクターを保存」を押す。成功すると結果カードにキャラクター ID・アクセスコード・QR コードが表示される。
4. QR コードをスマートフォンで読み取るか、ID とコードを控えてスマートフォン画面で入力する。
5. 表示された ID とコードを使い、実験 A のコマンド 2（認証）が通ることを確認する。

### C. スマートフォン AR 画面（/ar）

QR コードから開くか、直接 `http://<サーバーのIP>:5173/ar` を開きます。

1. キャラクター ID とアクセスコードを入力して「キャラクターを呼び出す」を押す。
   - QR コードのリンク（`?id=...&code=...`）から開いた場合、入力欄に自動反映されます。
2. 「カメラを起動」を押し、カメラの使用を許可する。
3. カメラ映像の上に 3D キャラクターが表示されます。
4. 「AR 開始」を押すと WebXR セッションが始まり、平面をタップしてキャラクターを配置できます（対応端末のみ）。
5. 画面下の白いシャッターボタンを押すと、カメラ映像＋3D キャラクターの合成画像を保存できます（対応端末では共有シートが開きます）。
6. 「切替」でログアウトし、別のキャラクターを呼び出せます。

**注意:** カメラと WebXR は HTTPS 接続を必要とします。`http://localhost:5173` ではブラウザの制限でカメラ・WebXR がブロックされる場合があります。実機で試す場合は、HTTPS でアクセス可能なURL（Cloudflare Tunnel など）を使用してください。

### D. HTTP を介さないロジック確認（インメモリ DB）

ブラウザやサーバーなしで、保存から認証までの流れを素早く確認する方法です。

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. backend/venv/bin/python - <<'PY'
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from backend import models, schemas
from backend.routers import agent, characters

engine = create_engine('sqlite:///:memory:')
models.Base.metadata.create_all(engine)
db = sessionmaker(bind=engine)()

preset = agent.generate_preset(schemas.GeneratePresetRequest(instruction='夏'))
saved = characters.save_character(
    schemas.CharacterCreate(parts_config=preset.parts_config, agent_persona=preset.persona), db)
auth = characters.authenticate_character(
    schemas.CharacterAuthRequest(character_id=saved.character_id, access_code=saved.access_code), db)
print('OK', saved.character_id, auth.character['agent_persona'])
PY
```

`OK CHAR-... {'character_name': 'ソラ', ...}` のように出力されれば、プリセット生成から保存・認証までのロジックが動いています。実ファイルの `ar_avatar.db` は変更されません。なおこの呼び方は HTTP の `Request` を伴わないため、認証のレート制限チェックは実行されません。レート制限込みの挙動を確認するには実験 A の curl か自動テストを使ってください。

## QR・外部サービスに関する注意

QR コードにはアクセスコードが含まれます。他人に見せないでください。QR コードはブラウザ内でローカル生成され、外部サービスには送信されません。

## 既知の制約

- GLB パーツアセットが未供給のため、3D モデルは Three.js プリミティブによる暫定描画です。`frontend/public/assets/` に `.glb` を配置し、Avatar コンポーネントの `partsUrl` プロパティでパスを指定すると実モデルに移行できます。
- WebXR は実機・HTTPS 環境でのみ動作します。PC ブラウザ（localhost）では AR 開始ボタンが表示されても機能しない場合があります。
- レート制限は単一プロセス内のみ有効です。複数ワーカーや再起動時には共有されません。
- JWT の個別失効機能はありません。秘密鍵を変更すると既存トークンはすべて無効になります。

## 確認状況

- フロントエンドのビルド（`npm run build`）: 通過
- バックエンドの自動テスト（6 件）: 通過
- API の保存・認証・更新制限（TestClient）: 通過
- 実験 D（インメモリ DB による保存・認証フロー）: 通過
- ブラウザ操作、実機 AR: 未検証
