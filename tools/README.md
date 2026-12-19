# tools/ — 情報収集スクリプト

スキル `collect-company-info`（`.ai/skills/collect-company-info.md`）と `collect-market-info`（`.ai/skills/collect-market-info.md`）から呼び出す Python スクリプト群。
設定はすべてこのリポジトリ内で完結し、ユーザー環境（`~/.claude` 等）には依存しない。

## 初回セットアップ（環境ごとに1回）

```powershell
pwsh tools/setup.ps1      # Windows
sh tools/setup.sh         # macOS / Linux / Git Bash
```

1. リポジトリ直下に `.venv` を作り、`tools/requirements.txt` をインストールする
2. `.env` が無ければ `.env.example` からコピーする → 必要なら次のキーを記入する（いずれも無料）
   - `EDINET_API_KEY`: 有報の XBRL 取得（[EDINET API の利用登録](https://api.edinet-fsa.go.jp/api/auth/index.aspx?mode=1)）
   - `FRED_API_KEY`: 米国のマクロ指標（[FRED API key](https://fred.stlouisfed.org/docs/api/api_key.html)）。未設定でも日本の時系列と米国の文書・CFTC は取れる
   - `SEC_USER_AGENT`: 米国株の SEC EDGAR 取得（`fetch.py`・`edgar.py`）。登録は不要で、`名前 メールアドレス` の形式で書く（[SEC のアクセス規約](https://www.sec.gov/os/accessing-edgar-data)）。未設定だと sec.gov は 403 を返す
3. 最後に `preflight.py` が走り、使える取得経路を表示する

`.venv/`・`.env`・`.cache/` は `.gitignore` 済み。原本（`companies/*/sources/`・`market/**/sources/`）は台帳とともにコミットする。git に入れないのは 20MB を超えるファイル（`sources/_large/`）、XBRL→CSV の zip を展開したフォルダ（zip は入れる）、`sources_admin.py remove` で退避したファイル（`sources/_removed/`）だけ。

### Claude Code のフック設定（任意）

everything-claude-code プラグインの Fact-Forcing Gate（ファイル作成のたびに確認を求めるフック）を、このプロジェクトでは無効にする。
`.claude/settings.json` に以下を置く（プラグインが入っていない環境では何も起きない）。

```json
{
  "env": {
    "ECC_DISABLED_HOOKS": "pre:edit-write:gateguard-fact-force"
  }
}
```

## スクリプト

並列モード（collect-company-info の4担当がサブエージェントとして同時に動く）でも安全なように、共有ファイル（`sources/manifest.csv`、`data/*.csv`、`.cache/edinet/`）への書き込みはロック（`<file>.lock`）と一時ファイル→置き換えで保護している。共有ファイルは手で編集しないこと。

実行は `.venv` の Python で `python -I tools/collect/<script>.py ...`（Windows は `.venv\Scripts\python.exe`）。各スクリプトは `--help` で使い方を表示する。

| スクリプト | 用途 | 主な出力 |
|---|---|---|
| `preflight.py` | 環境・取得経路の事前チェック | 標準出力（表） |
| `fetch.py` | URL から原本を保存（sha256 で重複排除）、`--text` でテキスト化。`--doc-id` があり同じ書類番号・種別の原本が台帳にあればダウンロードしない（`EXISTING`。`--force` で取り直す）。20MB 超は `sources/_large/`（git 管理外） | `sources/YYYY-MM-DD/`、`sources/manifest.csv` |
| `pdf_text.py` | PDF/HTML → ページ区切りテキスト | `<原本>.txt` |
| `find_pages.py` | テキストから表紙・見出し・財務行・任意パターンのページだけ抽出 | 標準出力 |
| `edinet.py` | EDINET API v2 の書類一覧・取得（要 `EDINET_API_KEY`）。fetch は同じ書類番号・種別の原本が台帳にあれば取り直さない（キーも不要。`--force` で取り直す） | `sources/`、`.cache/edinet/` |
| `peer_company.py ensure --ticker {code} --name {英語名} --peer-of {自社dir}` | 同業他社の原本を置くディレクトリを用意する（同じ銘柄コードのディレクトリがあればそれを使い、無ければ `companies/{ticker}_{name}/` を `sources/manifest.csv` と `peer.json` 付きで作る）。`peer.json` があり `status.md` が無い間は、分析の一覧で `peer_only: true`（未分析（同業として収集のみ））。あとでその会社を分析するときは取得済みの原本を取り直さない | `companies/{ticker}_{name}/peer.json`、`sources/manifest.csv` |
| `xbrl_financials.py` | EDINET XBRL→CSV から財務を抽出（リース負債・非支配持分・のれん・金融費用・減損損失・有形固定資産・建設仮勘定なども）。`--all --company {dir}` で sources/ の自社の有報をすべて古い順に取り込む | `data/financials.csv` |
| `yuho_investments.py --company {dir}` | sources/ の自社の有報（XBRL→CSV）すべてから、何に投資したかの文章（設備投資等の概要・主要な設備・設備の新設計画・研究開発活動・企業結合・株式の保有状況）とセグメント別の設備投資・資産・売上・利益・減価償却費を抜き出す（投資の質の分析の材料。要素名は実データで要確認で、`elements`・`missing` に一致した要素名と見つからなかった期を出す） | `data/investments.json` |
| `company_profile.py` | 業種（日本株: EDINET コードリストの提出者業種、米国株: SEC の SIC）。分析の業種別ルール（`tools/analysis/sector_rules.py`）が読む | `data/profile.json` |
| `tdnet_summary.py` | 決算短信 iXBRL から実績・予想・配当・株式数を抽出 | `data/tdnet_facts.csv` |
| `edgar.py` | SEC EDGAR の提出書類一覧（`list`）、companyfacts から年次財務を抽出（`facts`）、四半期（3か月）の売上高・利益を抽出（`quarters`）。米国株。要 `SEC_USER_AGENT` | 標準出力、`data/financials.csv`、`data/quarterly.csv` |
| `render_tables.py` | data の CSV から Markdown 表を出力 | 標準出力 |
| `raw_financials.py` | data の CSV から財務時系列の raw を作る（1・4・5・8章は記入済み、残りは FILL。collect-filings が FILL だけを書く） | `raw/ir/{日付}_financials-historical.md` |
| `collect_progress.py` | 初回収集の進み具合（担当ごとの済み／未了と `next`）。途中で止まった収集を続きから再開するのに使う | 1行の JSON |
| `sources_admin.py` | manifest の誤登録行を除去（`remove`。原本は `sources/_removed/` へ移動） | `sources/manifest.csv` |
| `raw_provenance.py` | raw の Front Matter（使った資料と、節ごとの資料・ページ。形式は `front_matter.py`）を、過去の日付の raw に後から付ける（`apply --company X --file raw/... --spec spec.json`。本文が1バイトも変わらないことを確かめてから書く）。全 raw の有無・形式・manifest との突き合わせは `check --company X` | raw の先頭の Front Matter、1行の JSON |

### 地合い用（`tools/collect/market/`）

入口は `market_collect.py` だけ。収集対象は `catalog/{japan,us}.json` で定義する（書き方は `.ai/templates/collect-market-info/source-access.md`）。

| コマンド | 用途 | 主な出力 |
|---|---|---|
| `market_collect.py prepare --market both --topic weekly` | 台帳の整合、時系列の取得（`--mode auto` が既定: 初回 10 年・以降 3 年）、新しい政策文書の検出・保存・抜粋・公表日の本文照合、確定日程の取得、要旨の骨組みと tasks.json（要旨化は 1〜3 文書ずつ束ねる）の作成 | `market/data/`、`market/policy/`、`market/sessions/…/` |
| `market_collect.py finalize --session market/sessions/…` | テンプレートとの照合、公表日の確認結果の反映、policy-digest・status（要確認事項つき）・`market/LATEST.md` の作成、範囲外の変更の検出 | 1行の JSON |
| `market_collect.py validate / abort --session …` | 検証だけ / 実行中の印を外し status を「中断」にする | 1行の JSON |
| `market_collect.py reopen --raw market/policy/…/raw/….md` | 完成済みの要旨を骨組みに戻し、抜粋を作り直す（ユーザーの指示があるときだけ） | 1行の JSON |
| `market_collect.py fix-date --raw market/policy/…/raw/….md [--date YYYY-MM-DD]` | 公表日の不一致を承認し、台帳と要旨ヘッダーの公表日を更新する（`--date` 省略時は要旨の「公表日（本文で確認）」） | 1行の JSON |
| `market_collect.py check-watch --market japan` | catalog の監視設定と確定日程の取得を試す（保存しない） | 標準出力 |
| `market_collect.py search boj --db CO --word 業況` / `search dashboard --word 失業率` | 系列コードを探す | 標準出力 |

モジュール: `series.py`（取得・パース）、`store.py`（時系列 CSV と前回・前年比）、`watch.py`（新着検出）、`docs.py`（文書ライブラリ）、`excerpt.py`（抜粋）、`render.py`（テンプレート）、`validate.py`（書式検証）。

株価指数（日経平均・S&P500・NASDAQ総合）は FRED から取るため、`FRED_API_KEY` が無いと日本の日経平均も取得失敗になる（レポートでは「—」）。

### 地合いレポート用（`tools/report/`）

スキル `market-report`（`.ai/skills/market-report.md`）から呼び出す。入口は `market_report.py` だけ。出力はすべて `market/report/{週の月曜}_*`。

| コマンド | 用途 | 主な出力 |
|---|---|---|
| `market_report.py check [--week YYYY-MM-DD]` | 今週の収集があるか（LATEST.md の最新セッションの日付 ≥ 週の月曜）、収集が実行中か、この週の outlook.md の状態 | 1行の JSON |
| `market_report.py prepare [--week …] [--redo] [--allow-stale]` | 数値・チャート系列・日程・文書の要点を集め、計算した指標・3つの軸の評価の候補・前週との食い違い・データの点検とともに、執筆の材料と outlook.md の骨組み（FILL 欄）を作る。作成途中の outlook.md は残す | `{週}_facts.json`・`{週}_brief.md`・`{週}_outlook.md` |
| `market_report.py build [--week …]` | outlook.md を検証（構造・FILL・判断の語・禁止表現に加え、候補を変えた理由、採用と1章の3軸・注意の度合いの一致、前回からの変更理由、引き継ぎと業種の表が facts.json と同じか、やさしい要約の個数と専門用語）し、単一 HTML（16枚）と判断の記録を出力 | `{週}_market-report.html`・`{週}_judgment.json` |
| `market_report.py backtest [--years 10]` | 過去の毎週金曜を、その日までに公表済みのデータだけで評価し直し、軸のラベルが意味どおりか（ストレス → その後の値動きの大きさ・大きな下落、金融環境 → 金利の変化、景気 → 失業率の変化）を前半・後半に分けて集計する | `market/report/backtest/{日付}_backtest.md`・`.json` |

モジュール: `state.py`（週・鮮度）、`facts.py`（数値・系列・日程の集計。`collect/market/store.py` を再利用）、`derived.py`（実質金利・長短金利差・移動平均からの乖離・HY スプレッドの位置・益利回りと10年債の差）、`scoring.py`（3つの軸の信号・しきい値・ヒステリシス・注意の度合い）、`consistency.py`（前週の facts.json との日程の食い違い）、`sanity.py`（データの妥当性の点検）、`sectors.py`（業種 ETF の騰落と指数との差）、`glossary.py`（初心者向けの用語集と判断の語の説明）、`backtest.py`（過去データでの検証）、`brief.py`（材料と骨組み）、`outlook.py`（検証。`collect/market/validate.py` を再利用）、`charts.py`（インライン SVG）、`slides.py`（HTML）。テンプレートは `.ai/templates/market-report/`。

### 企業分析レポート用（`tools/report/company_report.py`）

コマンド `company-report`（`.ai/prompts/company-report.md`、エントリーポイントは `.claude/commands/company-report.md`）から呼び出す。入口は `company_report.py` だけ。出力はすべて `companies/{ticker}_{name}/reports/{作成日}_company-report*`。

| コマンド | 用途 | 主な出力 |
|---|---|---|
| `company_report.py list` | `companies/` の企業と、鮮度が新しくない分析（`not_fresh`）・最新のレポートの日付と状態 | 1行の JSON |
| `company_report.py check --company X [--redo] [--use-existing]`（`--use-existing` は triggered の分析を作り直さず既存の結果を使う。prepare も同じ） | 10の分析（five-forces → three-c → moat → swot → profitability → investment → growth → safety → cash-flow → valuation。鮮度は各スクリプトの `evaluate()`）、地合い判断の古さ（35日）、今日のレポートの状態から `next`（最初の新しくない分析のスキル名 / market-report / prepare / write / build / report_existing）。STEP 1・2 が使える状態なら先に `refresh_valuation.py` で最新の確定終値を取り直し（`price_sync`。check・run・prepare 共通、`--skip-prices` で取らない）、valuation はレポートからは `--latest-price` で判定する（結果より新しい終値が raw にあれば有効期間内でも expired） | 1行の JSON |
| `company_report.py prepare --company X [--redo] [--skip-prices] [--skip-market-report]` | 株価を取得し（`tools/collect/stock_prices.py`）、STEP 1・2 の総合判定（A/B/C）、判定マトリクス、短期・中期・長期の判定と条件表、株価のレンジ・移動平均を計算して facts.json に保存し、執筆の材料と md の骨組み（1章の判定の表はスクリプト、文章は FILL）を作る。作成途中の md は文章を残して判定の表だけを更新する | `{日付}_company-report_facts.json`・`_brief.md`・`.md` |
| `company_report.py run --company X [--use-existing]` | STEP 2・3（profitability → investment → growth → safety → cash-flow → valuation）を、スクリプトで進められるところまで進める（`cr_batch.py`）。書き手の JSON があれば流し込んで build し、依存がそろった分析を prepare して書く欄（brief・`fill_spec`・md 冒頭の規則）を `write` に返す。valuation の不足が株価だけなら `refresh_valuation.py` を実行する。材料が足りない分析は `collect`、STEP 1 が新しくなければ `next` にそのスキル | 1行の JSON |
| `company_report.py fill --company X [--from JSON] [--build]` | 書き手の JSON（`{"FILL のキー": "本文"}`。省略時は `{日付}_fills.json`）を md の FILL に流し込み、`--build` なら FILL が残っていなければ続けて build する。prepare は 4.2・4.3 を brief の候補と材料不足から記入済みにする（2行以上作れるとき） | md・（`--build` なら）HTML・json |
| `company_report.py build --company X [--date …]` | md を検証（構造・FILL・判定の表が facts.json と同じか・3行まとめと箇条書きの数・各期間の説明が判定語を含むか・禁止表現）し、単一 HTML（判定カード（長期→中期→短期）・投資判断と行動計画・前回の月次からの変化・根拠の表・STEP 1〜3・財務と株価のチャート・用語集）と要約の json（判定と主要な数値 `figures`。次の月の「前回からの変化」が読む）を出力 | `{日付}_company-report.html`・`.json` |

モジュール: `cr_status.py`（10の分析の鮮度と次の作業。各分析スクリプトの `evaluate()` を再利用）、`cr_judge.py`（STEP 1・2 の総合判定・判定マトリクス・3期間の判定。純関数）、`cr_prices.py`（株価のレンジ・移動平均・月次の系列・年ごとの高値と安値。prices.csv が無ければ raw の年次表）、`cr_facts.py`（分析結果・地合い・次回の見直し日の集約）、`cr_changes.py`（前回の月次レポートとの判定・主要な数値の差。md の8章と HTML の03章）、`cr_doc.py`（材料・骨組み・検証）、`cr_render.py`（HTML。`charts.py`・`slides.esc/table` を再利用）、`cr_glossary.py`（企業分析の用語集と判定語の説明）。テンプレートは `.ai/templates/company-report/`。

株価の取得は `tools/collect/stock_prices.py --company X [--years 10]`（Yahoo Finance のチャート API。非公式・キー不要。日本株は `{コード}.T`）。分割調整済みの日足を `companies/{ticker}_{name}/data/prices.csv`（`date,open,high,low,close,adj_close,volume,retrieved`）に保存する。

1時間足の取得は `tools/collect/stock_prices_hourly.py --company X [--days 730]`（同じ API の interval=60m。取得元が持つのは約730日分）。`data/prices_1h.csv`（`date,open,high,low,close,volume,retrieved`。`date` は取引所の現地時刻の足の始まり `YYYY-MM-DD HH:MM`、東京は 09:00〜15:00 の7本）に保存し、取得した最古の足から後ろを置き換えて古い行は残す。15:30 の引け（クロージング・オークション）の足は 15:00 の足にまとめる（その日の終値が prices.csv と一致する）。取得元が出来高 0 を返す足（東京では 09:00・11:00・15:00 に多い）はそのまま残す。取引中の日の足は保存しない。日次レポートの prepare が呼ぶ。

### 日次レポート用（`tools/report/daily_report.py`）

コマンド `daily-report`（`.ai/prompts/daily-report.md`、エントリーポイントは `.claude/commands/daily-report.md`）から呼び出す。入口は `daily_report.py` だけ。出力はすべて `companies/{ticker}_{name}/reports/{作成日}_daily-report*`（月次の `_company-report*` と同じ場所。古いものの削除・`--redo` の退避は種類ごとに行う）。

| コマンド | 内容 | 出力 |
|---|---|---|
| `news_daily.py run --company DIR [--days N]` | 前回の daily-news 以降（既定7日・最大31日）の開示（日本は TDnet の適時開示一覧、米国は SEC EDGAR の提出書類）と、次の決算発表予定日（日本は JPX の決算発表予定日の xlsx）を取り、報道の web 検索の FILL 欄を付けて書く。同じ日には上書きしない。TDnet の過去の日の一覧は `.cache/tdnet/`、JPX の xlsx は `.cache/jpx/` にキャッシュ | `raw/news/{作成日}_daily-news.md` |
| `news_daily.py check --company DIR` | daily-news の FILL が残っていないか・報道の表（5行まで・日付・URL）と決算発表予定日の形式（state: write / issues / done） | 1行の JSON |
| `daily_report.py check --company X` | 月次の企業分析レポートが一度でも build されているか（無ければ `next: company-report`。古くても作り直さない）と、今日の daily-news（無い・未記入・誤り → `news` / `news_write` / `news_fix`）、今日の日次レポートの状態から `next`（company-report / news / news_write / news_fix / prepare / write / build / report_existing） | 1行の JSON |
| `daily_report.py prepare --company X [--redo] [--skip-prices] [--skip-news]` | 今日の daily-news が done でなければ止まる（`--skip-news` で警告つきで進む）。株価と1時間足（`stock_prices_hourly.py`。`--skip-prices` でどちらも取らない）を取得し、終値が変わっていればテクニカル分析（`cr_tech_cache.py`）を作り直し、1時間足の見立て（`cr_tech_views.view` の HOURLY。直近3500本から。analysis/technical には保存しない）を出し、売買シナリオ（`dr_strategy.py`）を作り、注目ポイントを選んで（`dr_watch.py`。1時間足の支持線・抵抗線とチャートパターンも日足より10低い注目度で候補にする）facts.json・brief.md・md の骨組みを作る。書きかけの md は残す | `{日付}_daily-report_facts.json`・`_brief.md`・`.md` |
| `daily_report.py fill --company X [--from JSON] [--build]` | 書き手の JSON（省略時は `{日付}_daily-report_fills.json`）を md の FILL に流し込む | md・（`--build` なら）HTML・json |
| `daily_report.py build --company X [--date …]` | md を検証（スクリプトの行が変わっていないか・FILL・3行まとめの行数と長さ・各説明の長さ・推奨と株価の予想の表現・brief に無い数字は警告）し、単一 HTML と要約の json を出力。古い日次レポートは新しい10日分を残して削除 | `{日付}_daily-report.html`・`.json` |

モジュール: `tr_reversal.py`（トレンド転換の兆し。週足のトレンドを基準に、逆らう材料（構造・移動平均・パターン・勢い・出来高）を日足と週足で点数にして 兆しなし・初期の兆し（2点）・転換の可能性が高い（5点と強い材料）・転換（週足の向きが変わって4週以内）の4段階にする。段階は上がるときはすぐ、下がるときは3営業日続いてから（直近40営業日を再生して決める）。確認ライン（26週線・週足の戻り高値/押し安値のうち近い方）と否定ライン（日足の直近の安値/高値）。日次と週次が使い、点数には入れない。純関数）、`dr_strategy.py`（04章の売買シナリオ。日足のシナリオの確度を月次の短期の判定と転換の兆し（転換の可能性が高い以上）で合わせて1段階まで調整し（投資検討: 強気↑弱気↓、見送り: 逆、ほかは変えない）、初期の兆し以上なら転換の向きのシナリオの引き金を確認ラインにし、上向きの転換は確認ラインの買いの候補、下向きの転換は保有している場合の損切りの目安に確認ラインを足す、1時間足のシナリオはそのまま。買いの候補・損切り・利益確定・リスクリワードは月次と同じ `cr_scenarios.build`（`cr_technicals` と最新のバリュエーション分析の `flip_values`）。純関数）、`dr_watch.py`（注目ポイントの規則と注目度。水準・高値と安値・移動平均・チャートパターン・勢い・値動きと出来高・開示と報道（報道は注目度60まで）・決算発表予定日（14日以内）・トレンド転換（前日から段階が上がった日は86、転換は92）。純関数）、`dr_doc.py`（骨組み・材料・検証）、`dr_render.py`（HTML。企業分析レポートのページに `.ai/templates/daily-report/daily.css` を足す）。開示・ニュースの表は `news_table.load(include_web=True)` が `*_press-releases.md` と `*_daily-news.md` の1章（開示）・3章（報道）をまとめる（月次の企業分析レポートは開示だけを読む）。テンプレートは `.ai/templates/daily-report/`。

### 週次レポート用（`tools/report/weekly_report.py`）

コマンド `weekly-report`（`.ai/prompts/weekly-report.md`、エントリーポイントは `.claude/commands/weekly-report.md`）から呼び出す。入口は `weekly_report.py` だけ。対象は直近に終わった月〜金の週（土日の実行ならその週、平日なら前の週。`--week` で月曜を指定できる）で、出力は `companies/{ticker}_{name}/reports/{週の月曜}_weekly-report*`。

| コマンド | 内容 | 出力 |
|---|---|---|
| `weekly_report.py check --company X [--week …]` | 月次の企業分析レポートが一度でも build されているか（無ければ `next: company-report`。古くても作り直さない）と、その週の週次レポートの状態から `next`（company-report / prepare / write / build / report_existing） | 1行の JSON |
| `weekly_report.py prepare --company X [--week …] [--redo] [--skip-prices]` | 株価と、比べる指数・業種の系列（`wr_series.py`。`market/data` は月曜の地合い収集でしか新しくならないため、2系列だけを地合いの取得関数で取り直す。`market/data` は書き換えない）を取り、週の終わりと前週の終わりの時点でテクニカル分析（`cr_tech_cache.analyze`）をして、週の振り返り（`wr_review.py`）・トレンドの判定（`wr_trend.py`）・その週の開示と報道（日次の daily-news。日次の無い日の開示は TDnet / EDGAR から取り、facts.json にだけ残す）から facts.json・brief.md・md の骨組みを作る。`--skip-prices` は何も取りに行かない | `{週の月曜}_weekly-report_facts.json`・`_brief.md`・`.md` |
| `weekly_report.py fill --company X [--from JSON] [--build]` | 書き手の JSON（省略時は `{週の月曜}_weekly-report_fills.json`）を md の FILL に流し込む | md・（`--build` なら）HTML・json |
| `weekly_report.py build --company X [--week …]` | md を検証（スクリプトの行・FILL・3行まとめの行数と長さ・各欄の行数と長さ・推奨と株価の予想の表現・brief に無い数字は警告）し、単一 HTML と要約の json を出力。古い週次レポートは新しい12週分を残して削除 | `{週の月曜}_weekly-report.html`・`.json` |

モジュール: `wr_review.py`（週の始値・高値・安値・終値と騰落、過去13週の平均に対する出来高、指数・業種との比較（指数が週の最後の取引日まで届かなければ比べない）、β による市場要因とそれ以外、大きく動いた日（ふだんの値幅の2倍）、前週と今週のテクニカル分析の差で見つけたパターンの形成・完成・失敗。純関数）、`wr_trend.py`（週足のトレンドで向きを決め、日足が同じ向きなら確度を1段上げ、逆向きなら1段下げて「上昇の中の調整」「下降の中の戻り」、週足が横ばいなら「もみ合い（日足は…）」。前週の判定と比べて継続・継続（中身が変化）・転換の兆し（向きは同じで `tr_reversal` が初期の兆しか転換の可能性が高い）・転換。純関数）。転換の兆しは3章の判定の下に出し、4章の見通しのシナリオは `dr_strategy.scenario_rows` で日次と同じく調整する（月次の判定は使わない）、`wr_series.py`（指数・業種の取り直し。エラー文から URL の問い合わせ部分と鍵を消す）、`wr_doc.py`（骨組み・材料・検証）、`wr_render.py`（HTML。日次と同じく企業分析レポートのページに `daily.css` を足す）。テンプレートは `.ai/templates/weekly-report/`。

### お気に入り企業の台帳（`tools/report/favorites.py`）

スキル `favorites`（`.ai/skills/favorites.md`）から呼び出す。台帳 `companies/favorites.json` は GitHub Actions の企業分析レポート（`.github/workflows/company-report.yml`）の対象で、このスクリプトだけが書く（write_guard がブロックし、台帳の `digest` が手修正を検出する）。

| コマンド | 用途 |
|---|---|
| `favorites.py list` | A・B グループの企業・追加日・最新レポートの日付、台帳の問題（`issues`） |
| `favorites.py add --company X --group A\|B` | 登録。グループが5社・既にどちらかに登録・build 済みのレポート（`reports/*_company-report.json`）が無い企業は拒否 |
| `favorites.py remove --company X` / `move --company X --group A\|B` | 削除 / グループの付け替え（ディレクトリが無くなった企業もディレクトリ名で削除できる） |
| `favorites.py validate` / `targets --group A\|B` | 台帳の検証 / ワークフロー用の企業ディレクトリ名の配列（検証込み） |

バリュエーション分析の株価だけの取り直しは `tools/collect/refresh_valuation.py --company X`（エージェントなし）。raw の株式数・EPS・BPS（株価データ 1・2章、競合 6章）と競合の銘柄コード（競合 1.2 の採用の行、無ければ社名の括弧内）を使い、自社と競合の確定終値を同じ基準日で取って、新しい日付の `raw/ir/{日付}_valuation-data.md`（1・3章）と `raw/market/{日付}_competitors.md`（6章）を書き、status.md の株価の行と overview.md の履歴を更新する。競合のコードや株価が欠けると何も書かず `fallback`（collect-peers-valuation「株価のみ」）を返す。`valuation.py check` は、足りないのが株価だけのとき `price_refresh` にこのコマンドを返す。

### 企業分析用（`tools/analysis/`）

10の分析スクリプト（five_forces.py・three_c.py・moat.py・swot.py・profitability.py・investment.py・growth.py・safety.py・cash_flow.py・valuation.py）に共通:

- prepare は、数値から決まる FILL 欄（前回からの変更点・判定に効く欠損・引き継ぎの定型文・不整合が無いときのコメントなど）をスクリプトで記入済みにし、書き手に残る欄だけを `fill_keys`・`fill_spec`（キー・指示・表のセルか）で返す。moat・swot の SWOT の候補・結論の文・要約・変更点・欠損は、書き手のほかの欄が埋まると build が記入する（`filled_at_build`）。共通の部品は `an_fill.py`
- prepare は、同じ日のほかの分析の brief と同じ長い節（300字以上）を「（… と同じ内容のため省略。…）」の参照に置き換える（`an_brief.py`）。数値を brief と照合する build は参照を元の本文に戻して読む
- `fill --company X [--from JSON] [--build]`: 書き手の JSON（`{"FILL のキー": "本文"}`。省略時は md と同じ場所の `{日付}_fills.json`。git 管理外）を md の FILL に流し込む。表のセルの本文は1行にまとめ、`|` は `｜` にする。`--build` なら書き手の欄が残っていなければ続けて build する

スキル `five-forces`（`.ai/skills/five-forces.md`）から呼び出す。入口は `five_forces.py` だけ。出力はすべて `companies/{ticker}_{name}/analysis/five-forces/{分析日}_*`。`--company` は銘柄コード・ディレクトリ名・社名の一部のどれでもよい。

| コマンド | 用途 | 主な出力 |
|---|---|---|
| `five_forces.py list` | `companies/` の企業と、ファイブフォース分析の状態（none / fresh / expired / triggered / draft） | 1行の JSON |
| `five_forces.py check --company X` | 結果が有効か（365日以内で、分析後に新しい有報・業界・競合の raw が無いか）、必須の材料が raw にあるか（無ければ担当の collect-* を返す）、地合い判断の古さ（`outlook_stale`。参照だけなので次の作業は止めない）。`next` に次の作業 | 1行の JSON |
| `five_forces.py prepare --company X [--redo]` | raw から必要な節を抜き出して執筆の材料にし、数値で決まる基準（最大顧客比率と前期からの変化・粗利率の最大低下）の判定候補と前回の評価を入れた骨組み（FILL 欄）を作る。材料には自社の粗利率・営業利益率の時系列と、競合の営業利益率の推移（売上高・営業利益から計算）も入る。作成途中の md は残す | `{日付}_brief.md`・`{日付}_five-forces.md` |
| `five_forces.py build --company X [--date …]` | md を検証（構造・FILL・評価の語・根拠の確度の語・評価が変わる条件・判定候補/前回との差の理由・禁止表現）し、点数・合計・魅力度を書き込む。「迷った:」の要因と確度が参考の要因を返す | `{日付}_five-forces.json` |

モジュール: `an_common.py`（企業の解決・日付つき結果ファイル・有効期間・地合いの参照。three-c と共有）、`ff_paths.py`（ファイブフォースの結果の場所と鮮度）、`ff_inputs.py`（raw の節の抽出・欠損の判定）、`ff_metrics.py`（判定候補の計算）、`ff_brief.py`（材料）、`ff_doc.py`（骨組み・検証・採点。`report/outlook.py` の禁止表現と `collect/market/validate.py` を再利用）。テンプレートは `.ai/templates/five-forces/`。

スキル `three-c`（`.ai/skills/three-c.md`）からは `three_c.py` を呼び出す。出力は `companies/{ticker}_{name}/analysis/three-c/{分析日}_*`。

| コマンド | 用途 | 主な出力 |
|---|---|---|
| `three_c.py list` | `companies/` の企業と、3C分析の状態（none / fresh / expired / triggered / draft）・結論・ファイブフォースの状態 | 1行の JSON |
| `three_c.py check --company X` | 結果が有効か（180日以内で、分析後に新しい有報・事業概要・業界・競合の raw や新しいファイブフォース分析が無いか）、ファイブフォースが有効か（無効なら `next: five_forces`）、必須の材料が raw にあるか（無ければ担当の collect-* を返す）、地合い判断の古さ（参照だけ）。`next` に次の作業 | 1行の JSON |
| `three_c.py prepare --company X [--redo]` | raw から必要な節を抜き出して執筆の材料にし、比較表（対象企業と競合最大5社の売上高・営業利益率・シェア・売上高3年CAGR）、成長性と競合との比較の判定候補、競合の凡例、前回の評価を入れた骨組み（FILL 欄）を作る。作成途中の md は残す | `{日付}_brief.md`・`{日付}_three-c.md` |
| `three_c.py build --company X [--date …]` | md を検証（構造・FILL・評価の語・根拠の確度・KBF 表と1章の一致・○△×？の記号・判定候補/前回との差の理由・禁止表現）し、勝てる理由の結論（明確 / あいまい / なし / 判定保留）を判定して書き込む | `{日付}_three-c.json` |

モジュール: `tc_paths.py`（3C の結果の場所と鮮度）、`tc_inputs.py`（3C の入力一覧。抽出は `ff_inputs.py` を再利用）、`tc_metrics.py`（比較表・判定候補）、`tc_brief.py`（材料）、`tc_doc.py`（骨組み・検証・結論の判定）。テンプレートは `.ai/templates/three-c/`。

スキル `moat`（`.ai/skills/moat.md`）からは `moat.py` を呼び出す。出力は `companies/{ticker}_{name}/analysis/moat/{分析日}_*`。

| コマンド | 用途 | 主な出力 |
|---|---|---|
| `moat.py list` | `companies/` の企業と、モート分析の状態（none / fresh / expired / triggered / draft）・結論・3C分析の状態 | 1行の JSON |
| `moat.py check --company X` | 結果が有効か（180日以内で、分析後に新しい有報・財務時系列・事業概要・業界・競合の raw や新しい3C分析が無いか）、3Cが有効か（無効なら `next: three_c`。3Cの結論では止めない）、必須の材料が raw にあるか（無ければ担当の collect-* を返す）、地合い判断の古さ（参照だけ）。`next` に次の作業 | 1行の JSON |
| `moat.py prepare --company X [--redo]` | raw から必要な節を抜き出して執筆の材料にし、営業利益率の同業比較（自社の最大10年と競合最大5社の単純平均を決算期6か月以内で突き合わせ、連続で上回った年数から 強い/弱い/なし の判定候補）、コスト構造の表、3Cの結論、前回の判定を入れた骨組み（FILL 欄）を作る。作成途中の md は残す | `{日付}_brief.md`・`{日付}_moat.md` |
| `moat.py build --company X [--date …]` | md を検証（構造・FILL・モート5種の行と判定の語・根拠の確度・シェアの推移・崩しうる要因の時期・前回との差の理由・禁止表現）し、数字の裏付け（強い / 弱い / なし / 不明）とモートの強さ（広い / 狭い / なし / 判定保留）を判定して書き込む。裏付けなしなら「該当」を「該当なし」に修正 | `{日付}_moat.json` |

モジュール: `mt_paths.py`（モートの結果の場所と鮮度）、`mt_inputs.py`（モートの入力一覧。抽出は `ff_inputs.py` を再利用）、`mt_metrics.py`（営業利益率の同業比較・判定候補・コスト構造）、`mt_brief.py`（材料）、`mt_doc.py`（骨組み・検証・結論の判定）。テンプレートは `.ai/templates/moat/`。

スキル `swot`（`.ai/skills/swot.md`）からは `swot.py` を呼び出す。出力は `companies/{ticker}_{name}/analysis/swot/{分析日}_*`。

| コマンド | 用途 | 主な出力 |
|---|---|---|
| `swot.py list` | `companies/` の企業と、SWOT分析の状態（none / fresh / expired / triggered / draft）・結論・モート分析の状態 | 1行の JSON |
| `swot.py check --company X` | 結果が有効か（180日以内で、分析後に有報・中期経営計画・事業概要・業界の使った節が変わっていないか、新しいファイブフォース・3C・モート分析が無いか）、モートが有効か（無効なら `next: moat`。上流の結論では止めない）、地合い（outlook.md）が35日以内か（古ければ `next: market_report`）、必須の材料が raw にあるか（無ければ担当の collect-* を返す）。`next` に次の作業 | 1行の JSON |
| `swot.py prepare --company X [--redo] [--skip-collect] [--skip-market-report]` | raw から必要な節と地合いの該当市場の行を抜き出して執筆の材料にし、上流3分析の結論、必ず記載する項目（ファイブフォースの「強」→ 脅威、残ったモート → 強み）、影響度の目安（直近の売上高・営業利益と 20%・5% の金額）、前回の判定を入れた骨組み（FILL 欄）を作る。作成途中の md は残す | `{日付}_brief.md`・`{日付}_swot.md` |
| `swot.py build --company X [--date …]` | md を検証（構造・FILL・4象限の番号・由来・確度・影響度の語・必ず記載する項目・最大の強み/脅威が影響度の規則に合うか・判定と結論の文の形・前回との差の理由・禁止表現）し、SWOT の結論（Yes / 条件付き / No / 判定保留）を判定して書き込む | `{日付}_swot.json` |

モジュール: `sw_paths.py`（SWOT の結果の場所と鮮度）、`sw_inputs.py`（SWOT の入力一覧。抽出は `ff_inputs.py` を再利用）、`sw_metrics.py`（影響度の目安と、raw の表の金額を目安と比べた影響度の候補）、`sw_brief.py`（材料。上流3分析の json の結論と根拠・出典、outlook.md の抜粋を含む。同じ raw の節は1回だけ載せ、中計が無い会社の中計の節は「該当なし」にする）、`sw_doc.py`（骨組み・検証・結論の判定）。テンプレートは `.ai/templates/swot/`。

スキル `profitability`（`.ai/skills/profitability.md`、STEP 2-1 収益性）からは `profitability.py` を呼び出す。出力は `companies/{ticker}_{name}/analysis/profitability/{分析日}_*`。数値と判定はすべてスクリプトが出し、LLM は数値の背景だけを書く。

| コマンド | 用途 | 主な出力 |
|---|---|---|
| `profitability.py list` | `companies/` の企業と、収益性分析の状態（none / fresh / expired / triggered / draft）・結論・モートと3Cの結論 | 1行の JSON |
| `profitability.py check --company X` | 結果が有効か（180日以内で、使った節と年次の数値が変わっていないか、新しいモート・3C分析が無いか）、材料があるか（自社の財務時系列5年以上 → collect-filings、競合の「収益性の分解」と営業利益率の推移 → collect-peers-valuation）。STEP 1 は前提にしない。`next` に次の作業 | 1行の JSON |
| `profitability.py prepare --company X [--redo] [--skip-collect]` | 自社の年次系列（data/*.csv → 有報・財務時系列の表。単位 千円/百万円/億円 を判別、一次の値を優先）から ROE（期首期末平均の自己資本）・3要素を計算し、手順1〜3の判定（同業比較は 純利益率 ±1pt・回転率とレバレッジ ±5% 以内を同等とみなす）、営業利益率と3要素の同業比較、ROE が2pt以上動いた年の主因（営業利益率・特別損益の前年比つき）、特別損益の比率と除いた ROE・除いた場合の手順1、境界に近い比較、STEP 1 との整合性を入れた骨組み（FILL は背景だけ）と材料を作る。返り値に書く欄の一覧（`fill_keys`）。作成途中の md は残す | `{日付}_brief.md`・`{日付}_profitability.md` |
| `profitability.py build --company X [--date …]` | md を検証（構造・FILL・3.3 の年度がスクリプトの抽出と一致・必須欄・禁止表現）し、数値を raw から計算し直して収益性（良好 / 普通 / 懸念 / 判定保留）を書き込む | `{日付}_profitability.json` |

モジュール: `pf_paths.py`（結果の場所と鮮度）、`pf_inputs.py`（入力一覧。抽出は `ff_inputs.py` を再利用）、`pf_series.py`（自社・競合の年次系列: 売上高・当期純利益・総資産・自己資本・自己資本比率・ROE・特別損益。表の読み取り（単位の判別、△・括弧の負数、一次と二次の優先）は `Fields` で読む項目を差し替えて cash-flow も使う）、`pf_metrics.py`（ROE とデュポン分解、手順1〜4の判定、整合性チェック、収集の要求。営業利益率の同業比較は `mt_metrics.py` を再利用）、`pf_brief.py`（材料）、`pf_doc.py`（骨組み・検証・結論）。テンプレートは `.ai/templates/profitability/`。

スキル `cash-flow`（`.ai/skills/cash-flow.md`、STEP 2-4 キャッシュフロー分析）からは `cash_flow.py` を呼び出す。出力は `companies/{ticker}_{name}/analysis/cash-flow/{分析日}_*`。数値と判定はすべてスクリプトが出し、LLM は数値の背景だけを書く。同業比較は使わない。

| コマンド | 用途 | 主な出力 |
|---|---|---|
| `cash_flow.py list` | `companies/` の企業と、キャッシュフロー分析の状態（none / fresh / expired / triggered / draft）・結論・収益性・成長性・安全性の結論 | 1行の JSON |
| `cash_flow.py check --company X` | 結果が有効か（180日以内で、使った節と年次の数値が変わっていないか、新しい収益性・成長性・安全性分析が無いか）、材料があるか（自社の営業CF 5年以上・株主還元、手順3が懸念なら CF 計算書の営業活動の内訳 → collect-filings）。`next` に次の作業 | 1行の JSON |
| `cash_flow.py prepare --company X [--redo] [--skip-collect]` | 自社の年次系列（data/*.csv → 有報・財務時系列の表。配当は CF 計算書の支払額を優先し、短信の配当金総額は最後の補完）から FCF・営業CF対純利益比率（5年平均と累計の低い方）を計算し、手順1〜5の判定（一時要因・成長投資期は数値の代理指標）、純利益と営業CF の差の内訳（減価償却費・売上債権の増減・棚卸資産の増減・税金の支払いと計上の差）と主因、直近の推移と最も古い年を除いた平均、売上債権・棚卸資産と売上高の増加率、財務CF の中身で書き分けた年ごとの CF パターン、株主還元と FCF（0扱いは「0（記載なし）」）、境界に近い比較、収益性・成長性・安全性分析との関係を入れた骨組み（FILL は背景だけ）と材料を作る。返り値に書く欄の一覧（`fill_keys`）。作成途中の md は残す | `{日付}_brief.md`・`{日付}_cash-flow.md` |
| `cash_flow.py build --company X [--date …]` | md を検証（構造・FILL・必須欄・禁止表現、書いた欄の数値が md の表か brief にあるか、概数（約〜・〜割）が無いか）し、数値を raw から計算し直してキャッシュフロー（良好 / 普通 / 懸念 / 判定保留）を書き込む | `{日付}_cash-flow.json` |

モジュール: `cf_paths.py`（結果の場所と鮮度）、`cf_inputs.py`（入力一覧。抽出は `ff_inputs.py` を再利用）、`cf_series.py`（自社の年次系列: 営業・投資・財務CF・売上高・当期純利益・売上債権・棚卸資産・配当金の支払額・自己株式の取得・設備投資・子会社株式の取得、営業CF の内訳（税金等調整前当期純利益・減価償却費・売上債権と棚卸資産の増減額・法人税等の支払額）。表の読み取りは `pf_series.py` に CF 用の `Fields`（「増減」「税金等調整前」を除外しない）を渡す）、`cf_metrics.py`（手順1〜6の判定、差の内訳、STEP 2 の他の分析との関係、収集の要求）、`cf_brief.py`（材料）、`cf_doc.py`（骨組み・検証・結論）。成長性・安全性の結果は `gr_paths.py`・`sf_paths.py` で読む。テンプレートは `.ai/templates/cash-flow/`。

スキル `growth`（`.ai/skills/growth.md`、STEP 2-2 成長性）からは `growth.py` を呼び出す。出力は `companies/{ticker}_{name}/analysis/growth/{分析日}_*`。数値と判定はすべてスクリプトが出し、LLM は減収・減益の年の分類（一時 / 構造 / 不明）と数値の背景だけを書く。

| コマンド | 用途 | 主な出力 |
|---|---|---|
| `growth.py list` | `companies/` の企業と、成長性分析の状態（none / fresh / expired / triggered / draft）・結論・3C の市場の成長性・SWOT の結論 | 1行の JSON |
| `growth.py check --company X` | 結果が有効か（180日以内で、使った節と年次の数値が変わっていないか、新しい 3C・SWOT 分析が無いか）、材料があるか（自社の売上高・EPS 5年以上・会社計画と実績・M&A・連結範囲の変更・減収減益の年の会社説明 → collect-filings）。STEP 1 は前提にしない。`next` に次の作業。`missing_inputs` の各要求に `hints`（雛形の章名・`sources/` に保存済みの関連原本） | 1行の JSON |
| `growth.py prepare --company X [--redo] [--skip-collect]` | 自社の年次系列（短信 → data/*.csv → 有報・財務時系列の表。千円/百万円/億円/千米ドル、括弧の負数を判別、一次の値を優先）から CAGR（EPS は純利益÷EPS の株式数の整数倍の変化を株式分割とみなして調整）、手順1の判定、減収・減益の年と2年以内の回復、期初予想の達成率と手順3の判定（直近3年の平均達成率つき）、今期の進捗（短信の最新の四半期累計の前年同期比と通期予想に対する進捗率）、成長の質（営業利益と売上の CAGR を長期と直近3年で、M&A を除いた売上 CAGR、EPS と純利益の CAGR の差）、境界に近い比較と保守的判断（結論を左右する比較が 1pt 以内なら1段階下げる）、株式分割の記録（status.md・raw）との照合、3C の市場成長率との整合性を入れた骨組み（FILL は分類と背景だけ）と材料を作る。返り値に書く欄の一覧（`fill_keys`）。作成途中の md は残す | `{日付}_brief.md`・`{日付}_growth.md` |
| `growth.py build --company X [--date …]` | md を検証（構造・FILL・2章の年度がスクリプトの抽出と一致・分類が 一時/構造/不明・未回復の年に一時を使っていない・必須欄・禁止表現・LLM が書いた単位付きの数値が brief か骨組みにあるか）し、数値を raw から計算し直して成長性（良好 / 普通 / 懸念 / 判定保留）を書き込む | `{日付}_growth.json` |

モジュール: `gr_paths.py`（結果の場所と鮮度）、`gr_inputs.py`（入力一覧。抽出は `ff_inputs.py` を再利用）、`gr_series.py`（自社の年次系列: 売上高・営業利益・当期純利益・EPS・子会社株式の取得・自己株式の取得、EPS の分割調整、会社計画と実績、M&A の表。セルの読み取りは `pf_series.py`）、`gr_metrics.py`（CAGR、手順1〜5の判定と保守的判断、整合性チェック、収集の要求とヒント）、`gr_facts.py`（株式分割の記録、今期の進捗、販管費の内訳、保存済みの原本の検索）、`gr_brief.py`（材料。SWOT の弱み・脅威を引用）、`gr_doc.py`（骨組み・検証・結論）。テンプレートは `.ai/templates/growth/`。

スキル `investment`（`.ai/skills/investment.md`、投資の質）からは `investment.py` を呼び出す。出力は `companies/{ticker}_{name}/analysis/investment/{分析日}_*`。数値・変化点・(a)〜(h)・判定はすべてスクリプトが出し、LLM は何に投資したか・投資テーマ（T1〜T5）と潮流との照合・変化点の背景・中計と設備計画の照合だけを書く。

| コマンド | 用途 | 主な出力 |
|---|---|---|
| `investment.py list` | `companies/` の企業と、投資の質の分析の状態・結論・`data/investments.json` の有無 | 1行の JSON |
| `investment.py check --company X` | 結果が有効か（365日以内で、新しい期の有報・中計・業界データ、ファイブフォース・3C の結論の変化が無いか）、材料（設備投資の時系列・日本株の `data/investments.json`）があるか → `next` | 1行の JSON |
| `investment.py prepare --company X [--redo] [--skip-collect]` | 年ごとの表・変化点・① 投資効率（成長性と同じ計算の増分 ROIC）・④ 競合比較・(a)〜(h)・⑤⑥ を記入した骨組みと brief | `{分析日}_brief.md`・`{分析日}_investment.md` |
| `investment.py fill --company X [--build]` / `build --company X [--date …]` | 執筆者の JSON を流し込み、md を検証（構造・FILL・分類の語・テーマの ID・数値の引用）して ②③ を集計し結論を書く | md の 3・4・7章、`{分析日}_investment.json` |

モジュール: `iv_paths.py`（結果の場所と鮮度）、`iv_inputs.py`（入力一覧）、`iv_metrics.py`（数値・変化点・(a)〜(h)・軸・判定。成長投資の比率と増分 ROIC は `gr_invest.step5`）、`iv_brief.py`（材料）、`iv_doc.py`（骨組み・検証・結論）。テンプレートは `.ai/templates/investment/investment.md`。

スキル `safety`（`.ai/skills/safety.md`、STEP 2-3 安全性）からは `safety.py` を呼び出す。出力は `companies/{ticker}_{name}/analysis/safety/{分析日}_*`。数値と判定はすべてスクリプトが出し、LLM は数値の背景だけを書く。

| コマンド | 用途 | 主な出力 |
|---|---|---|
| `safety.py list` | `companies/` の企業と、安全性分析の状態（none / fresh / expired / triggered / draft）・結論・収益性の結論 | 1行の JSON |
| `safety.py check --company X` | 結果が有効か（180日以内で、使った節と年次の数値が変わっていないか）、材料があるか（自社の3指標と3年以上の推移・有利子負債 → collect-filings、競合の「安全性の指標」 → collect-peers-valuation）。STEP 1・収益性は前提にしない。`next` に次の作業 | 1行の JSON |
| `safety.py prepare --company X [--redo] [--skip-collect]` | 自社の年次系列（data/*.csv → 有報・財務時系列の表。CF の節も読む。有利子負債は行が無ければ借入金・社債の内訳の合計、どちらも無ければ不明）から自己資本比率・D/E・流動比率・ネットキャッシュを計算し、目安と同業平均による手順1、5年の推移（手順2）、有利子負債が増えた年の CF による借入目的の分類（手順3）を入れた骨組み（FILL は背景だけ）と材料（収益性の結果と outlook.md の金利・金融政策の行を抜粋。同じ節は1回、新しい「貸借・CF」の節より古い貸借・CF の節は載せない。リスク・財務3表は財務に関わる行だけ）を作る。作成途中の md は残す | `{日付}_brief.md`・`{日付}_safety.md` |
| `safety.py build --company X [--date …]` | md を検証（構造・FILL・3章の年度がスクリプトの抽出と一致・必須欄・禁止表現・書いた数値が brief と md の記入済みの部分にあるか）し、数値を raw から計算し直して安全性（良好 / 普通 / 懸念 / 判定保留）を書き込む | `{日付}_safety.json` |

モジュール: `sf_paths.py`（結果の場所と鮮度）、`sf_inputs.py`（入力一覧。抽出は `ff_inputs.py` を再利用）、`sf_series.py`（自社・競合の貸借・CF の年次系列。表の読み取りは `pf_series.py` の Fields を使う。米国株の金額は raw の単位のまま）、`sf_metrics.py`（3指標、手順1〜4の判定、境界に近い比較、収集の要求）、`sf_brief.py`（材料）、`sf_doc.py`（骨組み・検証・結論）。テンプレートは `.ai/templates/safety/`。

スキル `valuation`（`.ai/skills/valuation.md`、STEP 3 バリュエーション）からは `valuation.py` を呼び出す。出力は `companies/{ticker}_{name}/analysis/valuation/{分析日}_*`。数値と判定はすべてスクリプトが出し、LLM は数値の背景と、PBR のバリュートラップに当たるときの改善策の有無（あり / なし / 不明）だけを書く。株価が日々動くため結果は7日有効。

| コマンド | 用途 | 主な出力 |
|---|---|---|
| `valuation.py list` | `companies/` の企業と、バリュエーション分析の状態（none / fresh / expired / triggered / draft）・結論・成長性の結論 | 1行の JSON |
| `valuation.py check --company X` | 結果が有効か（7日以内で、使った節と数値が変わっていないか、新しい成長性分析が無いか）、成長性分析が有効か（必須の上流 → `next: growth`）、材料があるか（株価データ 1・2・4章・競合 6章、株価の基準日が7日以内、競合 12章「EV/EBITDA の材料」 → collect-peers-valuation）。`next` に次の作業 | 1行の JSON |
| `valuation.py prepare --company X [--redo] [--skip-collect]` | 株価データ（株価・株式数・EPS・BPS・年次の PER・PBR の高値と安値・期末PER）、競合（6章の倍率、3章の売上高 CAGR、5章の ROE、11章の有利子負債と現金、12章の営業利益と減価償却費）、自社の年次（純利益・特別損益・自己資本は `pf_series`、営業利益・有利子負債・現金は `sf_series`、減価償却費は `cf_series`、分割調整した EPS は `gr_series`）と予想EPS（決算短信 → 株価データ 2章）から、PER・PBR・PEG・EV/EBITDA の各手順と共通ルール（過去レンジの位置 × 同業中央値との差）、STEP 3 の点数と最終確認、判定が変わる株価を入れた骨組み（FILL は背景だけ。当てはまらない欄は「該当なし」）と材料を作る。作成途中の md は残す | `{日付}_brief.md`・`{日付}_valuation.md` |
| `valuation.py build --company X [--date …]` | md を検証（構造・FILL・必須欄・改善策の回答の形・禁止表現・書いた数値が brief と md の記入済みの部分にあるか・概数）し、改善策の回答を使って数値を raw から計算し直し、4指標と STEP 3（割安 / 妥当 / 割高 / 判定保留）と判定シートの行を書き込む | `{日付}_valuation.json` |

モジュール: `va_paths.py`（結果の場所と鮮度）、`va_inputs.py`（入力一覧。抽出は `ff_inputs.py` を再利用）、`va_series.py`（株価データ・競合の倍率と EV の部品・自社の年次。年次は STEP 2 の series を再利用）、`va_rules.py`（全指標共通の判定ルール・組み合わせ・点数）、`va_metrics.py`（3-1〜3-4 の手順、STEP 3、判定が変わる株価、収集の要求、警告）、`va_brief.py`（材料）、`va_doc.py`（骨組み・検証・結論）。テンプレートは `.ai/templates/valuation/`。

### 書き込みガード（`tools/guard/write_guard.py`）

`.claude/settings.json` の PreToolUse hook として、Write / Edit の前に毎回実行される（標準ライブラリだけで動く。PATH 上の `python` を使う）。

- スクリプト専用のファイル（`data/`・`sources/`・`index.csv`・`tasks.json`・`status.md`・生成された表・お気に入り台帳 `companies/favorites.json`）の手書きをブロック
- `market/**/raw/*.md` は FILL 欄が残っている間だけ Edit を許可。`companies/*/raw/` の過去日付のファイルは変更禁止（Front Matter を後から付けるのは `tools/collect/raw_provenance.py apply` だけ）
- collect-market-info の実行中（`market/sessions/*/.running`）は、tasks.json の `allowed_files` 以外への書き込みをブロック
- `market/report/` の facts.json・brief.md・HTML は手書き禁止。outlook.md は Edit のみ（新規作成・上書き不可）で、過去の週の完成済みのものは変更禁止
- `companies/*/analysis/five-forces/`・`three-c/`・`moat/`・`swot/`・`profitability/`・`growth/`・`cash-flow/`・`safety/`・`valuation/` の brief.md・json は手書き禁止。five-forces.md・three-c.md・moat.md・swot.md・profitability.md・growth.md・cash-flow.md・safety.md・valuation.md は Edit のみで、過去の日付の build 済み（json がある）ものは変更禁止
- `companies/*/reports/` の company-report・daily-report・weekly-report の HTML・json・facts.json・brief.md は手書き禁止。company-report.md・daily-report.md・weekly-report.md は Edit のみで、過去の日付の build 済み（json がある）ものは変更禁止
- `companies/*/raw/news/{日付}_daily-news.md` は `news_daily.py run` が作り、その後は Edit のみ（新規作成・上書き不可）。過去の日付のものは変更禁止

## GitHub Actions での定期実行

| ワークフロー | 実行日時（JST） | 内容 |
|---|---|---|
| `.github/workflows/market-report.yml` | 毎週月曜 0:10 | `/market-report`（その週の月曜の週。材料が古ければスキルが collect-market-info を先に実行）。できたら Slack に投稿する |
| `.github/workflows/daily-report.yml` | 月〜金 0:40（A グループ）・5:40（B グループ） | お気に入り（`companies/favorites.json`）の企業ごとに `/daily-report {企業}` を1社ずつ実行 |
| `.github/workflows/weekly-report.yml` | 土曜 23:00（A グループ）・日曜 3:10（B グループ） | 同じ形で `/weekly-report {企業}`（その土日に終わった月〜金の週） |
| `.github/workflows/company-report.yml` | 毎月1日 10:50（A グループ）・16:00（B グループ） | 同じ形で `/company-report {企業}`（月次） |
| `.github/workflows/issue-company-report.yml` | Issue「企業の初期分析」にラベル `company-analysis` が付いたとき | Issue ごとの作業ブランチとドラフト PR で、`/collect-company-info … mode=full 担当=…`（未了の担当だけ、1担当ずつコミット）→ `/company-report` を進め、完了したら PR を main にマージして Issue に結果をコメント |
| `.github/workflows/favorites-report.yml` | 上の3つから呼ばれる（`workflow_call`） | 1グループの企業を1社ずつ、`.github/scripts/run-report.sh {company,daily,weekly}` でレポートができるまで繰り返し、コミットして Slack に投稿する。日次・週次で月次が一度も無い企業は先に月次を作る |
| `.github/workflows/slack-post.yml` | Actions タブから手動（Run workflow） | 指定したファイル（`companies/`・`market/` 配下、main のもの）を Slack に投稿する。企業分析レポートの HTML なら隣の JSON から3期間の判定・STEP 1〜3・株価を、それ以外はファイル名と GitHub へのリンクを、任意のメッセージと一緒に添える。Claude は使わない |

- どちらも Claude Code（バージョンはワークフローの `CLAUDE_CODE_VERSION`）を npm でインストールし、`claude -p` でヘッドレス実行する。権限は `.github/claude/ci-settings.json`（`--permission-mode dontAsk`。許可リストに無いツールは確認なしで拒否）と、`.claude/settings.json` の書き込みガード
- 完了したら `.github/scripts/commit-outputs.sh` が `companies/`・`market/` の変更だけを main にコミットして push する。それ以外のパス（コード・設定・台帳）が変わっていたらコミットせず失敗する。途中で止まった分析もコミットされ、次の実行は鮮度が新しい分析をスキップして続きから進む
- 日付はすべて JST（`TZ=Asia/Tokyo`）。GitHub の cron は UTC なので `日〜木 15:30 UTC` のように1日ずれて書いてある。混雑時は数分〜数十分遅れることがある
- concurrency のグループはワークフローごと（`reports-market`・`reports-daily`・`reports-weekly`・`reports-company`）で、同じワークフローの A と B は同時に走らない。種類が違えば同時に走ることがあり、main への push がぶつかったら `commit-outputs.sh` が取り込み直して再試行する。GitHub の仕様で1グループに待機できるのは1件だけなので、実行中＋待機中のところへ次の実行が来ると、待機中の実行は黙って取り消される（例: 日次の A が 5:40 を過ぎても終わらず待機中の B がいるところへ、翌日 0:40 の A が来る）。Summary に実行が無い日はこれを疑う
- 月曜の日次（A 0:40）は地合いレポート（0:10。実績で15〜20分）の完了を待たないが、終わった後に始まるよう時刻を空けている。地合いレポートが長引いたときは、日次・週次は地合いの結論を前提の欄に引用するだけなので、前の週のものを引用する
- main へ push できなかったとき（競合・ブランチ保護）は、出力を `auto/rescue-…` ブランチに退避して失敗にする。手でマージする
- 原本（`sources/`）は git にコミットされるので実行間で引き継がれる。git 管理外の 20MB 超の原本（`sources/_large/`）と `.cache/` は Actions のキャッシュで引き継ぐ（7日使われなければ消えるので、その後は再取得になる）
- 結果（完了報告・未完了の企業・コミット）は各実行の Summary に出る。会話ログは保存しない

### Issue からの初期分析

1. Issues → New issue → テンプレート「企業の初期分析」で、銘柄コード・企業名（英語。ディレクトリ名になる）・ホームページ URL・市場を書いて起票する
2. ラベル `company-analysis` が付いたときに動く（テンプレートで起票すると自動で付く）。起票者がオーナー・コラボレーターでないときは、オーナーかコラボレーターがラベルを付けたときだけ動く（公開リポジトリで第三者に実行させないため）。ラベルが付かずに起票された Issue や、やり直したい Issue は、ラベルを付ける（付け直す）と動く
3. 本文は `tools/report/issue_request.py` が4項目だけを取り出して形式を検証する（Claude には検証済みの値だけを渡す）。読み取れなければエラーをコメントして閉じる（not planned）。新しい Issue で起票し直す
4. Issue ごとに作業ブランチ `analysis/issue-{番号}` とドラフト PR（`Closes #{番号}`）を作り、作業はすべてこのブランチで進める。始めるたびに main を取り込む
5. 情報収集は担当（collect-ir・collect-filings・collect-market・collect-peers-valuation）ごとに別の Claude 実行で進め、1担当終わるたびにブランチへコミット＆push する。Claude の実行中も5分ごとに途中保存する（`.github/scripts/autosave.sh`）。どこまで済んだかは `tools/collect/collect_progress.py` が raw の有無で判定し、済んだ担当は飛ばす
6. 成功すると PR を Ready にして main にスカッシュマージし（Issue は自動で閉じる）、3期間の判定とレポートへのリンクをコメントする。失敗したとき（利用枠の上限など）はコメントして PR はドラフト・Issue は**開いたまま**にする。その実行の **Re-run failed jobs**、またはラベルの付け直しで、ブランチの続きから進む
7. 1社あたり数十分〜数時間（1回の上限5時間。枠切れなら何回かに分けて進む）。Issue ごとに別に動くので、定期実行と同時に走ることがある
   - Claude の1回の実行は `.github/scripts/run-claude.sh` が `--max-turns`（環境変数 `MAX_TURNS`、既定 100）で区切り、1回で利用枠を使い切らないようにしている。レポートのループ（`run-report.sh`）は上限で切れた回の続きを1回だけ同じ分析で進め、2回続けて切れたら失敗にする。情報収集と地合いレポートは上限で切れると失敗になる（Re-run failed jobs で続きから）
   - `ci-settings.json` が拒否するコマンドの形（パイプ・cat・sleep など）を試してターンを無駄にしないよう、`run-claude.sh` が CI 用の制約を `--append-system-prompt` で伝えている
8. 定期実行に入れるときは、レポートができてから `/favorites` で登録する

### 初回セットアップ（1回）

1. ローカルで `claude setup-token` を実行し、表示された OAuth トークン（1年有効。Claude の利用にだけ使える）を控える。Pro / Max の利用枠を使うので、平日最大10社を回すなら Max を推奨（枠を使い切るとその企業は未完了になり、翌日続きから進む）
2. GitHub のリポジトリの Settings → Environments で `reports` を作り、Deployment branches を `main` だけにする
3. `reports` の Environment secrets に登録する: `CLAUDE_CODE_OAUTH_TOKEN`（手順 1）、`EDINET_API_KEY`・`FRED_API_KEY`・`SEC_USER_AGENT`（`.env` と同じ値）
   - 任意: 企業分析レポートの HTML を Slack に投稿するなら、Slack App（Bot Token Scopes に `files:write`）をワークスペースにインストールし、Bot User OAuth Token（`xoxb-…`）を Environment secrets の `SLACK_BOT_TOKEN`、投稿先チャンネルの ID（`C…`。チャンネル詳細の最下部。秘密ではない）を Environment variables の `SLACK_CHANNEL_ID` に登録して、そのチャンネルに App を招待する（`/invite @App名`）。`favorites-report.yml` と `market-report.yml` がレポートの build・コミットの後に `.github/scripts/slack_post.py {company,daily,weekly,market}` で HTML を添付し、地合いは日本・米国の注意の度合いと短期・中期・長期の判断、月次は3期間の判定・STEP 1〜3・株価、日次は終値・日足のトレンド・注目ポイント上位3件・次の決算発表予定日、週次は週の騰落・指数との差・トレンドの判定と前週からの変化を添える。日次・週次とも転換の兆しの段階を1行添え、前日（前週）から段階が上がったときは太字の「【転換の兆し】」の行にする。未登録なら投稿しない。投稿に失敗しても警告だけでジョブは失敗にしない。任意のファイルは `slack-post.yml`（`slack_post.py file`。未登録・失敗ならジョブが失敗する）で投稿する
4. お気に入りを `favorites` スキルで登録してコミットする。Issue からの初期分析を使うなら、Issues → Labels でラベル `company-analysis` を作る（無いとテンプレートのラベルが付かず、ワークフローが動かない）。あわせて Settings → Actions → General の「Allow GitHub Actions to create and approve pull requests」を ON にする（作業ブランチのドラフト PR を GITHUB_TOKEN で作るため）
5. Actions タブから `market-report` → `company-report` → `daily-report` → `weekly-report`（グループ A）を Run workflow で手動実行し、Summary で完了報告・拒否されたツール・コミットを確認する

### 認証情報の扱い

- Secret はリポジトリ共通ではなく Environment `reports` に置き、main からの実行だけが読める。トリガーは `schedule` と `workflow_dispatch` だけ（PR やコメントからは動かない）
- `CLAUDE_CODE_OAUTH_TOKEN` は Claude を動かすステップの env にだけ渡す。API キー類は `.env`（git 管理外）に書き、Claude の Read は `.env` を拒否する
- `SLACK_BOT_TOKEN` は Claude の実行がすべて終わった後の Slack 投稿ステップにだけ渡す（Claude からは見えない）。`slack-post.yml` は Claude を動かさず、入力（パス・メッセージ）は env 経由でだけスクリプトに渡す。投稿できるのは `companies/`・`market/` 配下のファイルだけ（`..`・絶対パス・外を指すリンクは拒否、50MB まで）
- checkout は認証情報を残さない（`persist-credentials: false`）。push 用の `GITHUB_TOKEN` はコミットのステップにだけ渡す。ジョブの権限は `contents: write` だけ
- Claude は Web の文章を読むため、文章に埋め込まれた指示で秘密を外へ出そうとする可能性がある。対策として `ci-settings.json` で、Read はリポジトリの `companies/`・`market/`・`.ai/`・`tools/`・`.claude/` だけ（`.env`・`/proc`・ホームは拒否）、Bash は `.venv/bin/python -I tools/{analysis,collect,report}/…` だけ（`..`・`;`・`|`・コマンド置換は拒否）、コード（`.py`・`.sh`・`.js` など）の書き込みは拒否している。それでも WebFetch や収集スクリプトの URL に載せて外へ出す経路はゼロにできない。トークンは Claude の利用にしか使えず、GitHub への push 権限は持たない
- 権限を足すときは、初回の手動実行で拒否されたツールを確認し、必要な最小限だけを `ci-settings.json` に足す（`Bash` や `Read` を丸ごと許可しない）
- トークンが期限切れ・失効すると Summary に「認証に失敗した」と出る。漏えいが疑われるときも含め、`claude setup-token` で再発行して Secret を更新する（発行日: 未登録。登録したらここに書く）

## 例（3798 ULSグループ）

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -I tools/collect/preflight.py
& $py -I tools/collect/fetch.py https://ssl4.eir-parts.net/doc/3798/yuho_pdf/S100YCBQ/00.pdf `
      --company 3798_uls-group --type yuho --period 2026-03 --doc-id S100YCBQ --text
& $py -I tools/collect/find_pages.py toc companies/3798_uls-group/sources/2026-10-11/S100YCBQ.pdf.txt
& $py -I tools/collect/tdnet_summary.py companies/3798_uls-group/sources/2026-10-11/140120260511523776.htm `
      --company 3798_uls-group --doc-id 140120260511523776
& $py -I tools/collect/render_tables.py forecasts 3798_uls-group
```

## テスト

```powershell
.\.venv\Scripts\python.exe -m pytest tools/collect/tests tools/report/tests tools/analysis/tests -q
```
