# 週次レポート（weekly-report）

直近に終わった1週間（月〜金）の株価の動きを振り返り、**今のトレンドの判定**（上昇・もみ合い・下降と確度、前週からの変化）と**トレンド転換の兆し**（兆しなし・初期の兆し・転換の可能性が高い・転換の4段階と確認ライン・否定ライン）、**今後の見通し**（強気・基本・弱気の条件の価格。転換の兆しで確度と引き金を調整）をまとめた、単一 HTML を作る。
月次の企業分析レポート（`/company-report`）の結論は前提として引用するだけで、週次では判定し直さない。成果物は次のとおり（`{週の月曜}` は対象週の月曜の日付）。

- `companies/{ticker}_{name}/reports/{週の月曜}_weekly-report.html` — レポート本体（単一ファイル。オフラインで開ける）
- `.../{週の月曜}_weekly-report.md` — レポートの文章（週の数字・トレンドの判定・見通しの条件の行はスクリプト、3行まとめ・動きの理由・トレンドの読み方・来週の見通しは LLM）
- `.../{週の月曜}_weekly-report.json` — 週の騰落・トレンドの判定と前週からの変化の要約（機械可読）
- `.../{週の月曜}_weekly-report_facts.json`・`_brief.md` — 数値と執筆の材料（スクリプトが生成）

**株価と、比べる指数・業種の系列の取得、前週の振り返り（`tools/report/wr_review.py`）、トレンドの判定（`tools/report/wr_trend.py`。週足のトレンドで向きを決め、日足で確度を上げ下げする）、転換の兆し（`tools/report/tr_reversal.py`。週足のトレンドに逆らう材料を日足・週足で数えて4段階にし、上がるときはすぐ・下がるときは3営業日続いてから変える。点数には入れない）、見通しのシナリオの調整（`tools/report/dr_strategy.scenario_rows`。転換の可能性が高い以上で転換の向きのシナリオの確度を1段上げ逆を1段下げ、初期の兆し以上で転換の向きのシナリオの引き金を確認ラインにする）、その週の開示・ニュースの集約、検証・HTML の生成はすべてスクリプト（`tools/report/weekly_report.py`）が行う。**
LLM が受け持つのは、md の FILL 欄（3行まとめ・動きの理由・トレンドの読み方・来週の見通し）を書くことだけ。web 検索はしない（報道は日次レポートで集めたものを使う）。見通しは「この価格を超えたら・割り込んだら」という条件で、株価の予想でも推奨でもない。
手順は **企業の選択 → 確認 → 準備 → 執筆 → ビルド** に固定されている。

---

## 前提として読むファイル

- `.ai/instructions/role.md`
- `.ai/instructions/policy.md`
- `.ai/instructions/output-format.md`

---

## 引数

| 引数 | 内容 | 省略時 |
|---|---|---|
| `company` | 銘柄コード（`3798`）・企業ディレクトリ名（`3798_uls-group`）・社名の一部 | 手順 0 で選んでもらう |
| `week` | 対象週の月曜（YYYY-MM-DD。週の中の日付でもよい） | 直近に終わった週（土日なら終わったばかりの週、平日なら前の週） |
| `redo` | その週の週次レポートが build 済みでも作り直す（ユーザーが指示したときだけ。build 済みのものは `reports/_superseded/` に退避される） | なし |

---

## 実行手順

Python は `.venv` のものを使う（Windows: `.venv\Scripts\python.exe`、macOS/Linux: `.venv/bin/python`）。以下 `$PY` と書く。
各コマンドの標準出力は1行の JSON。`week` の指定があれば、各コマンドに `--week {week}` を付ける。

### 0. 企業の選択（`company` が無いときだけ）

```
$PY -I tools/report/company_report.py list
```

`companies` の各行（`dir`・`name`・`report_date`）から選択肢を作り、ユーザーに選んでもらう（提示の方法はエントリーポイントの指示に従う）。`peer_only: true` の行は選択肢に出さない。企業が1社だけなら選択肢を出さずにその企業で進む。

### 1. 確認（スクリプト）

```
$PY -I tools/report/weekly_report.py check --company {company}
```

| `next` | すること |
|---|---|
| `ok: false` で `candidates` あり | 複数の企業が当たった。候補からユーザーに選んでもらい、もう一度 check |
| `ok: false` で `company_missing: true` または `peer_only: true` | 週次レポートを作れない企業。理由を報告して**終わる** |
| `company-report` | 月次の企業分析レポートが一度も作られていない。**`/company-report {company}` の手順（`.ai/prompts/company-report.md`）を最後まで実行**してから check をやり直す。月次が古いだけなら `next` には出ない（作り直さず、前回の月次を引用する） |
| `prepare` | 手順 2 へ |
| `write` | その週の md が作成途中。手順 2 の prepare を実行してから（書きかけの md は残る: `kept: true`）手順 3 の続きから書く |
| `build` | md は書き終わっているが build されていない。手順 4 へ |
| `report_existing` | その週の週次レポートは build 済み。完了報告の形式で既存の HTML を伝えて**終わる**。`redo` の指示があるときだけ `--redo` を付けて手順 2 へ |

- 月次レポートの作成は1回の実行で1回まで。作り終えてもまだ `company-report` が出たら止まって報告する

### 2. 準備（スクリプト）

```
$PY -I tools/report/weekly_report.py prepare --company {company} [--redo]
```

- 株価（`data/prices.csv`）と、比べる指数（日経平均 / S&P500）と業種の系列を取り直す（指数と業種は `market/data` を書き換えず、週次の中だけで使う）
- その週の終わりと前週の終わりの時点でテクニカル分析をし、週の振り返り・トレンドの判定・前週からの変化を出して、facts.json・brief.md・md の骨組みを作る
- 開示・ニュースは、その週の日次レポートが集めた `raw/news/*_daily-news.md`（開示と報道）を使う。日次の無い日の開示だけを TDnet / SEC EDGAR から取り直す（`news_filled`。facts.json にだけ残し、raw は作らない）
- 返り値の `trend`・`trend_change` が今週の判定と前週からの変化。build まで変わらない
- `prices.ok: false`・`warnings`（系列や開示を取れなかったなど）は完了報告の「警告」行に書く（再試行しない）

### 3. 執筆（LLM）

brief.md を読み、prepare の返り値 `fill_spec`（書く欄のキーと指示）に従って本文を書く。

- 書いた本文は `{"FILL のキー": "本文"}` の JSON 1つにまとめて `fills_json` に Write し、`$PY -I tools/report/weekly_report.py fill --company {company} --build` で流し込んで build する（FILL が残っていれば build せず `remaining` を返す）。md の FILL を Edit で置き換えてもよい
- `summary`: 「- 」で始まるちょうど3行、各70字以内
- `moves`: 「- 」で始まる2〜4行、各100字以内。市場全体（指数・業種）で説明できる分と、そうでない分（開示・報道・チャートの節目）を書き分ける。brief に理由が無いときは「開示・報道に手がかりは無い」と書く
- `trend`: 1〜2文、150字以内。判定の言葉（上昇・下降・もみ合い・上昇の中の調整など）をそのまま使う
- `outlook`: 「- 」で始まる2〜3行、各100字以内。シナリオの条件の価格を使い、条件として書く
- 数字は brief にあるものだけを使う。brief に無い背景（一般論・推測）を補わない。報道（出所が「報道」）は「〜と報じられた」と書く
- 株価の予想（「〜円まで上がる」）・推奨（買うべき・売るべき・買い時など）・「おそらく」「と思われる」は書かない
- 見出しと「- 」で始まるスクリプトの行は変更しない（build が検証する）

### 4. ビルド（スクリプト）

```
$PY -I tools/report/weekly_report.py build --company {company}
```

- `ok: false` の `issues` は、指摘の欄だけを直して（JSON を作り直して fill するか md を Edit する）build をやり直す（2回まで。残れば未完了として報告する）
- `warnings`（brief に無い数字など）は、書き写しの誤りでないか確かめ、誤りなら直す。誤りでなければ完了報告の「警告」行に書く

---

## してはいけないこと

- トレンドの判定・前週からの変化・転換の兆しの段階・シナリオの書き換え（規則は `tools/report/wr_trend.py`・`wr_review.py`・`tr_reversal.py`。変えるときはスクリプトを直す）
- 3行まとめの2行目に転換の兆しの段階を入れ忘れること（「兆しなし」以外なら build が止まる）
- 月次レポートの判定を週次で変える・作り直す
- facts.json・brief.md・HTML・json を手で編集する（`tools/guard/write_guard.py` がブロックする）
- web 検索で報道を足す・株価の予想や売買の推奨を書く

---

## 完了報告（ユーザー向け）

```
## 週次レポート — {name}（{週の月曜}〜{週の金曜}）

- レポート: {html のパス}
- 週の騰落: {前週末比}（指数との差 {差}・業種との差 {差}）
- トレンド: {判定（確度）}（前週から {継続/転換の兆し/転換}）
- 転換の兆し: {段階}（前週から {上がった/下がった/変わらない}）
- 開示・ニュース: {件数。無ければ「なし」}
- 前提: 月次レポート {月次の日付}
- 警告: {prices.ok: false・warnings。無ければ「なし」}
```
