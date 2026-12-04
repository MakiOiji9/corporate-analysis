---
mode: agent
description: 日次レポート。日々の株価のテクニカル分析と最新の開示から、その日の注目ポイント（条件であって予想ではない）を決まった規則で選び、日付付きの単一 HTML を companies/{ticker}_{name}/reports/ に作る。月次の企業分析レポートは引用するだけ。
---

`.ai/prompts/daily-report.md` を読み、その手順に厳密に従って実行する。

引数（company・redo）はユーザーの依頼文から読み取る。企業が指定されていなければ手順 0 で選んでもらう。

## GitHub Copilot での実行方法

- コマンドはターミナルで実行する。Python は `.venv\Scripts\python.exe`（Windows）/ `.venv/bin/python`（macOS・Linux）
- 手順 0（企業の選択）は、`list` の結果を番号付きの一覧にしてチャットに出し、ユーザーが番号か企業名で答えるのを待つ。企業が1社だけなら一覧を出さずにその企業で進む
- 手順 1 で `next` が `company-report` のときは、`.github/prompts/company-report.prompt.md` と `.ai/prompts/company-report.md` を読み、その手順を最後まで実行してから、この手順の手順 1 に戻る
- 手順 1.5 の web 検索は3回まで。daily-news.md の FILL は欄ごとに編集する（ファイルを作り直さない）
- 執筆の編集は欄ごとに1回

## 書き込みガード（Copilot では手動で確認する）

ファイルを編集する前に `$PY -I tools/guard/write_guard.py --check {パス}` を実行し、`BLOCKED` なら編集しない（facts.json・brief.md・HTML・json はスクリプト専用、過去の日付の完成済み md・過去の日付の daily-news.md は変更禁止）。
