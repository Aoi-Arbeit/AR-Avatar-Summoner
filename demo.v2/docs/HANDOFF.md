# 引き継ぎ書：アニメ調（VTuber風）への作り直し

最終更新：2026-12-04

## 1. 決定事項

| 項目 | 決定内容 |
| --- | --- |
| 見た目 | リアル路線をやめ、**VTuber風のアニメ調**にする |
| 素材 | 外部素材は使わず、**Blender（スクリプト）で自動生成** |
| 形式 | **`.glb` モジュラー方式を維持**（仕様書どおり）。three-vrm からは **MToon シェーダー（アニメ塗り＋輪郭線）と SpringBone（揺れもの）だけ** を借りる。ファイル形式は VRM にしない |
| 顔の動き | **自動の表情・視線**（ランダムまばたき、カメラ目線、視線の揺れ、眉・口元の微動、タップで表情変化） |
| 画面構成 | **PC作成＋QRで召喚を基本**とし、スマホで `/create` を開いた場合は **1画面1パーツのウィザード式** で選び、保存後そのまま `/ar` へ移る |

## 2. 現状

- アニメ調アセットの生成・Draco 圧縮・`frontend/public/assets/v1/` への配置は完了。
- `frontend` 側で MToonMaterial、SpringBone、FaceController、ウィザードUI、AR 置き直しボタンを実装済み。
- バックエンド API テストは **8件通過**。
- フロントエンドのビルド（`npm run build`）と TypeScript 型チェックは通過。
- 簡易的なスクリーンショット撮影用スクリプトで `/create` のPC版・ウィザード版を `docs/screenshots/` に保存済み。
- 未確認項目は README「4. 仕様との差分・注意点」を参照。

## 3. 開発環境メモ

- **Python 3.10 以上** が必要。
- バックエンドは仮想環境内で依存を入れる：

  ```bash
  cd backend
  python3 -m venv .venv
  source .venv/bin/activate
  pip install -r requirements.txt
  DATABASE_URL=sqlite:///./dev.db REDIS_URL= uvicorn app.main:app --reload
  ```

- フロント：

  ```bash
  cd frontend && npm install && npm run dev
  ```

- アセットビルドは **Blender 本体の Python** を使う：

  ```bash
  # Mac の例
  BLENDER=/Applications/Blender.app/Contents/MacOS/Blender tools/asset_pipeline/build.sh
  ```

## 4. 未完成・今後の改善点

- 実機確認（WebXR、iOS、撮影）
- ポリゴン数の削減（現状最大約 60,000 tris、目標 25,000 tris 以下）
- スカートの揺れもの
- サムネイル生成を Playwright でブラウザ撮影に置き換える（現在は Cycles レンダリングのままの可能性あり）
