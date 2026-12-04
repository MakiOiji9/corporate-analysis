---
description: 週次レポート。直近に終わった1週間の株価の動きを指数・業種・開示と並べて振り返り、今のトレンドの判定（週足が主・日足で確度を調整、前週からの変化）と今後の見通し（条件であって予想ではない）を、単一 HTML（companies/{ticker}_{name}/reports/{週の月曜}_weekly-report.html）にまとめる。月次の企業分析レポートの結論は引用するだけ（一度も作られていなければ先に /company-report を実行する）。
argument-hint: "[{銘柄コード|企業ディレクトリ名|社名の一部}] [week=YYYY-MM-DD] [redo]  ※省略時は companies/ から選択"
---

`.ai/prompts/weekly-report.md` を読み、その手順に厳密に従って実行する。

引数: $ARGUMENTS

## Claude Code での実行方法

- 手順 0（企業の選択）は AskUserQuestion で選択肢を出す（最大4つ。月次レポートの日付が新しい企業を優先する）。企業が1社だけなら AskUserQuestion を出さずにその企業で進む
- 手順 1 で `next` が `company-report` のときは、`.ai/prompts/company-report.md` を読み、その手順（`.claude/commands/company-report.md` の Claude Code での実行方法を含む）を最後まで実行してから、このコマンドの手順 1 に戻る
- スクリプトは1コマンドずつ実行する（check の `next` を見てから prepare）。Windows で Bash ツールが動かないときは PowerShell ツールで `.venv\Scripts\python.exe -I tools/report/weekly_report.py check --company {company}` のように実行する
- web 検索はしない
- 執筆（手順 3）はサブエージェントに任せず、自分で brief.md を読んで書く
- 書き込みは `tools/guard/write_guard.py`（PreToolUse hook）が監視する。ブロックされたら回避策を探さず、指摘に従う
