# Backend

FastAPI と SQLAlchemy を使った開発中の API です。全体の進捗は [プロジェクト README](../README.md) を参照してください。

## セットアップと起動

Python 3 と pip が必要です。以下はプロジェクトルートから実行します。

```sh
python3 -m venv backend/venv
backend/venv/bin/python -m pip install -r backend/requirements.txt
cp backend/.env.example .env
# .env の SECRET_KEY に次のコマンドで生成した値を設定する
backend/venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(48))'
```

現在、起動時に DB テーブルは自動作成されません。初回のローカル開発では次を実行してください。既存テーブルは変更されないため、スキーマ変更時のマイグレーションの代わりにはなりません。

```sh
backend/venv/bin/python -c 'from backend.database import engine; from backend.models import Base; Base.metadata.create_all(bind=engine)'
backend/venv/bin/python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

SQLite の `ar_avatar.db` はコマンドを実行したカレントディレクトリに作成されます。API ドキュメントは `http://127.0.0.1:8000/docs` です。上記手順はコードに基づく案内であり、今回サーバー起動までは検証していません。

## エンドポイント

| メソッド | パス | 現状 |
| --- | --- | --- |
| GET | `/` | 稼働メッセージ |
| POST | `/api/v1/characters` | パーツ・任意の人格を保存し ID とアクセスコードを発行 |
| POST | `/api/v1/characters/auth` | ID とコードを照合し JWT とキャラクター情報を返す |
| PUT | `/api/v1/characters/{character_id}` | 本人の Bearer JWT が必要なパーツ更新 |
| POST | `/api/v1/agent/generate-preset` | `instruction` を受け取り、キーワードに応じた固定プリセットを返す |
| POST | `/api/v1/agent/interact` | キャラクター ID・発話・場面説明からルールベースの発話と動作を返す |

`GET /api/v1/presets` は仕様にありますが未実装です。対話は画像を受け取らず、外部 LLM も利用しません。人格と記憶を扱う CRUD 関数はありますが、記憶の自動生成や会話履歴の保存はありません。

### 保存例

```sh
curl -X POST http://127.0.0.1:8000/api/v1/characters \
  -H 'Content-Type: application/json' \
  -d '{"name":"ソラ","parts_config":{"face":1,"body":1,"hair":1,"accessories":[]},"agent_persona":{"first_person":"ボク"}}'
```

生成されたコードは保存時にしか返されません。返却される QR 用 URL は `https://example.com/ar` の仮 URL です。

## 制約と安全性

- `SECRET_KEY` は起動時必須です。十分なランダム値を使用し、全ワーカーで同じ値を秘密管理してください。変更すると既存 JWT は無効になります。`.env` は作業ディレクトリから読みます。
- 新規コードはソルト付き PBKDF2-SHA256 で保存し、旧 SHA-256 は認証成功時に移行します。未ログインの旧データは弱いままです。6 桁コードの低エントロピーは DB 流出時のオフライン攻撃を防げません。
- 認証失敗は IP ごとに既定で 1 分間に 5 回で 15 分間ブロックします。制限はプロセス内のみで再起動で消え、複数ワーカー間では共有されません。公開運用には共有ストア・エッジ制限が必要です。プロキシ環境では信頼できるプロキシだけを設定し、クライアント IP の扱いを確認してください。共有 IP では他の利用者もブロックされます。
- JWT は期限まで失効できず、漏洩した旧固定鍵による発行済みトークンは新しい鍵の設定で無効化されます。HTTPS はアプリで強制していません。CORS は認証ではありません。対話 API は認証不要のままです。
- QR 用 URL にアクセスコードが含まれるため、履歴・ログ・共有先への漏洩に注意してください。QR の URL は仮です。公開運用前に見直してください。
- 認証処理はプロセス内で直列化されるため、負荷によるサービス停止リスクがあります。公開運用向けのスケーラブルな設計ではありません。

## テスト

```sh
backend/venv/bin/python -m pip install -r backend/requirements-test.txt
backend/venv/bin/python -m pytest -q backend/tests
```
