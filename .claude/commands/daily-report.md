---
description: 日次レポート。日々の株価のテクニカル分析と最新の開示から、その日の注目ポイント（抵抗線を上抜けるか・三尊が成立するか など。条件であって予想ではない）を決まった規則で選び、日付付きの単一 HTML（companies/{ticker}_{name}/reports/{日付}_daily-report.html）にまとめる。月次の企業分析レポートの結論は引用するだけ（一度も作られていなければ先に /company-report を実行する）。
argument-hint: "[{銘柄コード|企業ディレクトリ名|社名の一部}] [redo]  ※省略時は companies/ から選択"
---

`.ai/prompts/daily-report.md` を読み、その手順に厳密に従って実行する。

引数: $ARGUMENTS

## Claude Code での実行方法

- 手順 0（企業の選択）は AskUserQuestion で選択肢を出す（最大4つ。月次レポートの日付が新しい企業を優先する）。企業が1社だけなら AskUserQuestion を出さずにその企業で進む
- 手順 1 で `next` が `company-report` のときは、`.ai/prompts/company-report.md` を読み、その手順（`.claude/commands/company-report.md` の Claude Code での実行方法を含む）を最後まで実行してから、このコマンドの手順 1 に戻る
- スクリプトは1コマンドずつ実行する（check の `next` を見てから prepare）。Windows で Bash ツールが動かないときは PowerShell ツールで `.venv\Scripts\python.exe -I tools/report/daily_report.py check --company {company}` のように実行する
- 手順 1.5 の web 検索は WebSearch で3回まで。daily-news.md の FILL は Edit で埋める（Write で上書きしない）
- 執筆（手順 3）はサブエージェントに任せず、自分で brief.md を読んで書く
- 書き込みは `tools/guard/write_guard.py`（PreToolUse hook）が監視する。ブロックされたら回避策を探さず、指摘に従う
