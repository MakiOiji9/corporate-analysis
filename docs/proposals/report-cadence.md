# 企業レポートの日次・週次・月次への分割（修正計画）

- 作成: 2026-12-04
- 状態: 段階1〜6 完了（日次レポート、日々の開示・ニュースの取得、週次レポート、月次の前回からの変化と章の並び、ワークフロー、6506 での通しの確認）。GitHub Actions 上での実行は未確認

## 1. 目的

企業レポートを目的の違う3種類に分け、それぞれを GitHub Actions で定期実行する。

| 区分 | コマンド | 主な情報 | 中心の問い |
|---|---|---|---|
| 日次 | `/daily-report`（新規） | テクニカル（日足が中心）＋ 最新の開示・ニュース | 今日どこに注目するか（例: 抵抗線を超えるか、三尊が成立するか） |
| 週次 | `/weekly-report`（新規） | 前週の値動き（指数・業種と比べて）＋ 週足のトレンド | 今のトレンドの判定と今後の見通し |
| 月次 | `/company-report`（今のものを流用） | STEP 1〜3 の10分析 ＋ 3期間の判定 | 長期の視点で投資を検討できるか |

## 2. 決定事項

| # | 項目 | 決定 |
|---|---|---|
| Q1 | 月次の名前 | 今のまま。コマンドは `/company-report`、ファイル名は `{日付}_company-report.*` |
| Q2 | 月次の中身 | 短期・中期・長期の3期間の判定とテクニカルの章は残し、長期の視点を厚くする |
| Q3 | 日次ニュースの取り方 | スクリプト（日本は TDnet の適時開示、米国は EDGAR の 8-K）＋ LLM による件数上限つきの web 検索 |
| Q4 | 実行時刻 | 下の表 |
| Q5 | 置き場所 | `reports/` 直下に置き、ファイル名で区別する |
| Q6 | 対象 | お気に入りの A・B グループ（各5社まで）。3区分とも A・B で時刻を分ける |
| Q7 | 月次が無いときの日次・週次 | 月次が一度も build されていなければ先に月次を作る。古くても作り直さず、前回の月次を引用する |
| Q8 | 日次の形式 | 単一の HTML |
| Q9 | 週次の対象週 | 直近に終わった月〜金の週（土日の実行ならその週、平日の実行なら前の週）。ファイル名の日付はその週の月曜 |
| Q10 | 週次の指数・業種 | 週次が比べる2系列（指数・業種 ETF）だけを自分で取り直す（`market/data` は月曜の地合い収集でしか新しくならないため）。`market/data` は書き換えない |
| Q11 | 週次の開示・ニュース | その週の日次の daily-news を集める。日次の無い日の開示だけをスクリプト（TDnet / EDGAR）で補う。週次では web 検索しない |
| Q12 | 週次のトレンドの判定 | 週足のトレンドで向きを決め、日足で確度を上げ下げする |
| Q13 | 月次の「前回からの変化」で比べるもの | 判定（3期間の判定と点数・STEP 1〜3・10の分析・テクニカルの状態・投資の神）と主要な数値（株価・ROE・営業利益率・自己資本比率・売上の伸び・予想PER）。判定が変わった行を上に並べる |
| Q14 | 変化の要点の文章 | LLM が1〜2文で書く。前回が無い・判定が変わっていないときはスクリプトが書く |
| Q15 | 月次の章の並び | 期間は長期→中期→短期の順に並べ、「投資判断と行動計画」を結論のすぐ後に置く。点数の重みは変えない |

### 実行時刻（JST）と cron（UTC）

| 区分 | A グループ | B グループ |
|---|---|---|
| 日次（月〜金） | 0:30 → `30 15 * * 0-4` | 5:40 → `40 20 * * 0-4` |
| 週次 | 土曜 23:00 → `0 14 * * 6` | 日曜 3:10 → `10 18 * * 6` |
| 月次 | 毎月1日 10:50 → `50 1 1 * *` | 毎月1日 16:00 → `0 7 1 * *` |

## 3. ファイルの置き場所

すべて `companies/{ticker}_{name}/reports/` 直下に置く。

| 区分 | ファイル |
|---|---|
| 日次 | `{日付}_daily-report.html` / `.md`（FILL）/ `.json` / `_facts.json` / `_brief.md` |
| 週次 | `{週の月曜}_weekly-report.html` / `.md` / `.json` / `_facts.json` / `_brief.md`（対象は前週。ファイル名の日付は前週の月曜にする） |
| 月次 | `{日付}_company-report.*`（今のまま） |

ニュースの生データは `raw/news/{日付}_daily-news.md` に置く（スクリプトが作る表に、LLM の検索結果の欄が付く）。

## 4. 日次レポート（`/daily-report`）

### スクリプト `tools/report/daily_report.py`（`check` / `prepare` / `build`）

1. **check**: 月次が一度も build されていなければ `next=company-report` を返す（Q7）。それ以外は、今日の日次の状態（prepare / write / build / report_existing）を返す。
2. **prepare**
   - 株価を更新する（`stock_prices.py`）。終値が更新されていればテクニカルのキャッシュも更新する（`cr_tech_cache.py`）。
   - ニュースを取る（新規 `tools/collect/news_daily.py`）。日本は TDnet の適時開示一覧、米国は EDGAR の 8-K 一覧から、前回の日次以降の分を取り、`raw/news/{日付}_daily-news.md` の表にする。LLM が web 検索の結果を書く FILL 欄を付ける。
   - 注目ポイントの候補を出す（新規 `tools/report/dr_watch.py`）。ルールで抽出して点数を付け、上位3〜5件を選ぶ。
     - 抵抗線・支持線までの距離が ATR の n 倍以内 → 「抵抗線 X を超えるか注目」
     - 形成中のパターンの突破価格が近い → 「三尊成立の可能性（ネックライン X を割れば成立）」
     - パターンの完成直後・失敗、目標価格への到達
     - 移動平均のクロスが近い、RSI の過熱・売られすぎ、ボリンジャーバンドの外側、出来高の急増
     - 決算発表日が近い、当日・前日の開示
   - 月次の要点（3期間の判定と長期の結論）を引用だけする（作り直さない）。
   - facts・brief と、FILL を含む md の骨組みを書く。
3. **build**: md を検証し、HTML と json を作る（`cr_render` の部品と、チャートの `cr_ch_tech` を流用する）。

### LLM が書く範囲

- ニュースの web 検索。件数に上限を設け、報道・業界ニュースのうち見出し・要旨・URL・確度だけを書く。
- 「今日の注目」の3行まとめ。
- 注目ポイントごとに1〜2文の解説（何が起きたら何を意味するか）。予想や推奨は書かない。

### HTML の構成（案）

1. 今日の注目（3行まとめ＋注目ポイントのカード）
2. 株価と主要な水準（チャート、支持線・抵抗線、形成中のパターン）
3. テクニカルの状態（日足の切り口の一覧、週足の要約）
4. 最新の開示・ニュース
5. 前提（月次の判定の引用。月次の日付つき）

## 5. 週次レポート（`/weekly-report`）

### スクリプト `tools/report/weekly_report.py`（`check` / `prepare` / `build`）

- **前週の振り返り**（新規 `wr_review.py`。`cr_moves` を週単位に広げる）
  - 週の始値・高値・安値・終値、騰落率、出来高
  - 指数・業種との比較、β で分けた市場要因とそれ以外
  - 大きく動いた日と、その近くの開示・ニュース（その週の日次のニュースを集める）
  - その週に成立・失敗したパターン
- **トレンドの判定**（新規 `wr_trend.py`）
  - 週足のトレンドと日足のトレンドを組み合わせ、上昇・もみ合い・下降と確度を出す
  - 前週からの変化（転換・継続）も示す
- **見通し**
  - 強気・基本・弱気の3シナリオと、それぞれの条件の価格（`technical.json` の「総合」を使う）
  - 翌週の予定（決算発表日など）
  - 地合いの要点（最新の `outlook.md`。週次は月曜の market-report の前に走るので、前の週の outlook になる）
- 月次の判定を引用する

### LLM が書く範囲

前週の動きの理由（facts の行を引用して書く）、トレンドの読み方、来週の見通し（条件として書く）。

## 6. 月次レポート（`/company-report`。今のものを手直し）

- 10の分析を鮮度の順に回す流れ、3期間の判定、テクニカルの章は残す（Q2）。
- 長期の視点を厚くする。
  - 「前回の月次からの変化」の節を足す（判定・STEP 1〜3 の結論・主要な数値の差。スクリプトが出す）
  - 長期の判定の説明と投資の理由を章の先頭に寄せる
- 点数の重み（`cr_judge.py`）は変えない。
- 平日の毎日実行をやめ、毎月1日の実行にする。

## 7. GitHub Actions

| ファイル | 内容 |
|---|---|
| `.github/workflows/daily-report.yml`（新規） | A・B の cron。`favorites.py targets` で対象を取り、1社ずつ `/daily-report` を実行してコミットし、Slack に投稿する |
| `.github/workflows/weekly-report.yml`（新規） | 同じ形で `/weekly-report` |
| `.github/workflows/company-report.yml`（変更） | cron を毎月1日の 10:50・16:00 にする |
| `.github/scripts/run-company-report.sh`（→ `run-report.sh`） | レポートの種類を引数に取れるようにする（`run-report.sh {daily,weekly,company} ...`）。`check` が `report_existing` を返すまで繰り返す方式は今のまま |
| `.github/scripts/slack_post.py` | `daily` / `weekly` を追加する（`company` は月次） |

**同時実行の扱い**: 今は market-report と company-report が concurrency の `reports` グループを共有している。GitHub Actions は1つのグループに待ち状態の実行を1つしか持てず、新しい待ちが来ると古い待ちが取り消される。区分を増やすと、たとえば毎月1日に日次・月次が重なったときに取り消しが起きうる。そこで、グループはワークフローごと（`reports-daily` など）に分け、main への push の競合は `commit-outputs.sh` の再試行に任せる。再試行のときに rebase する処理が足りなければ、ここに加える。

**時刻の注意**: B グループの日次 5:40 JST は、米国の冬時間では取引終了（6:00 JST）の前にあたる。B に米国株が入ると前々日の終値の日次になる（日本株には影響しない）。

## 8. 区分によらない修正

- `tools/guard/write_guard.py`: `_daily-report`・`_weekly-report` の html・json・facts・brief はスクリプト専用にする。md は FILL の編集だけを許す。`raw/news/*_daily-news.md` も登録する。
- テンプレート: `.ai/templates/daily-report/`・`.ai/templates/weekly-report/` を新しく作る。
- プロンプトとエントリーポイント: `.ai/prompts/{daily,weekly}-report.md`、`.claude/commands/`、`.github/prompts/` に追加する。
- 文書: `CLAUDE.md`、`.ai/instructions/output-format.md`、`tools/README.md`、`.ai/skills/favorites.md`（実行時刻の説明）を更新する。
- `favorites.py`: 登録できる条件（月次の build があること）は変えない。
- `issue-company-report.yml`（初期分析）: 変えない（月次を作る）。
- テスト（`tools/report/tests`）: 注目ポイントの抽出（`dr_watch`）、週次の振り返りとトレンド判定、ニュース表の作成、guard の新しい規則、slack_post の新しいサブコマンド。

## 9. 進め方（段階ごとにコミットする）

1. 日次: `dr_watch.py`・`daily_report.py`・テンプレート・プロンプトを作り、既存の企業で手で実行する（ニュースはスクリプトの部分だけ）
2. 日次: `news_daily.py`（TDnet・EDGAR）と、LLM の web 検索の欄
3. 週次: `wr_review.py`・`wr_trend.py`・`weekly_report.py`・テンプレート・プロンプト
4. 月次: 前回からの変化の節と、長期の視点に寄せる章の手直し
5. ワークフロー・実行スクリプト・Slack・guard・文書
6. テストを足し、6506_yaskawa で3区分を通しで実行して確かめる

## 10. 段階1 の実装メモ

- 作ったもの: `tools/report/dr_watch.py`（注目ポイントの規則と注目度）、`dr_doc.py`（骨組み・材料・検証）、`dr_render.py`（HTML）、
  `daily_report.py`（check / prepare / fill / build）、`.ai/templates/daily-report/`（report.md・daily.css）、
  `.ai/prompts/daily-report.md` とエントリーポイント（`.claude/commands/`・`.github/prompts/`）、書き込みガードの規則 8、テスト
- 注目ポイントは候補ごとに注目度（0〜100）を付け、50 以上を上位5件まで選ぶ（開示は2件まで）。50 に届く候補が無い日は、支持線と抵抗線の間の
  範囲を1件だけ出す。規則と定数は `dr_watch.py` の先頭にまとめた
- HTML は企業分析レポートのページ（スタイル・明暗の切り替え）に `daily.css` を足して作る（スタイルを二重に持たない）
- `reports/` を月次と日次で共有するため、`an_common.prune`（古いものの削除）に `only_kind`、`supersede_today`（`--redo` の退避）に `kind` を
  足した。月次（company_report.py）もこれを使い、日次のファイルを消さない
- 日次レポートは新しい10日分を残す（週次が前週の日次を読む想定）。それより古いものは git の履歴に残る
- 開示・ニュースは段階1 では既存の `raw/news/*_press-releases.md`（collect-ir の収集結果）を読む。TDnet・EDGAR と web 検索による日々の取得は段階2
- 決算発表日が近いことの注目ポイントは、決算予定日の構造化データが無いため段階1 では出さない（段階2 のニュース取得で予定日も扱えるか検討する）

## 11. 段階2 の実装メモ

- 作ったもの: `tools/collect/news_daily.py`（run / check）。`raw/news/{日付}_daily-news.md` に、1章 適時開示（日本は TDnet の日別一覧、
  米国は SEC EDGAR の提出書類。8-K は項目番号を日本語の見出しにする）、2章 次の決算発表予定日（日本は JPX の決算発表予定日の xlsx。
  一覧に無い日本株と米国株は FILL）、3章 報道・業界ニュース（LLM の web 検索の FILL）を書く
- 期間は前回の daily-news の日から（遅れて出た開示を拾い直す。表示のときに重複は除く）、最大7日（`--days`、上限31日。TDnet は約1か月分しか無い）
- web 検索は3回まで、報道は5行まで。行の形式（日付 YYYY-MM-DD・URL・5列）は `news_daily.py check` が検証する
- 日次の流れ: check が `news`（run）→ `news_write`（FILL の記入）→ `news_fix`（形式の誤り）を prepare の前に返す。取得も記入もできないときだけ
  prepare の `--skip-news`（警告が残る）。取得元のエラーも facts の警告にする
- 注目ポイント: 報道の注目度は開示より低く 60 までに抑える（同じ種類でも、会社の発表と報道を同じ重みにしない）。決算発表予定日は
  当日 90・3日以内 80・10日以内 66・14日以内 52（`dr_watch.EARNINGS_DAYS`）
- 開示・ニュースの表に「出所」（開示 / 報道）の列を足し、決算発表予定日を HTML の見出しと前提の節に出す
- `news_table.load` が `*_daily-news.md` も読むようになったため、月次の企業分析レポートの開示の表にも TDnet・EDGAR の開示が入る（報道は入れない）
- 書き込みガードの規則 9: daily-news.md は `news_daily.py run` が作り、その後は Edit のみ。過去の日付のものは規則 3 で変更禁止

## 12. 段階3 の実装メモ

- 作ったもの: `tools/report/weekly_report.py`（check / prepare / fill / build）、`wr_review.py`（週の振り返り）、`wr_trend.py`（トレンドの判定）、
  `wr_series.py`（指数・業種の取り直し）、`wr_doc.py`・`wr_render.py`、`.ai/templates/weekly-report/report.md`、
  `.ai/prompts/weekly-report.md` とエントリーポイント、書き込みガード（規則 8 に週次を追加）、テスト
- 前週からの変化は、前の週次レポートを読まずに、株価を前週の金曜までで切ってテクニカル分析をやり直して出す（初回から比べられる）
- トレンドの判定: 週足 上向き × 日足 上向き → 上昇（確度 +1）、日足 横ばい → 上昇、日足 下向き → 上昇の中の調整（確度 −1）。下向きも同じ形で
  下降・下降の中の戻り。週足 横ばい → もみ合い（日足の向きを添える）。週足の本数が足りなければ日足だけで、確度は低
- 変化: 向きが同じで言葉も同じなら「継続」、向きが同じで言葉が変われば「継続（中身が変化）」、向きが変われば「転換」
- 大きく動いた日は、ふだんの値幅（ATR）の2倍以上動いた日（企業分析レポートの規則から出来高の条件を外した。1週間は5日しかないため）
- 出来高は、週の合計を過去13週の平均と比べる
- 指数が週の最後の取引日まで届かないときは、指数との比較と市場要因の分解を出さず、注記に残す
- 日次の無い日に補った開示は facts.json にだけ残し、raw は作らない
- 取得のエラー文は facts.json（コミットされる）に入るため、URL の問い合わせ部分（FRED の API キーが入る）と鍵を消してから残す
- 週次レポートは新しい12週分を残す。それより古いものは git の履歴に残る
- このセッションの環境からは FRED に届かないため、日経平均・S&P500 の取り直しは GitHub Actions（FRED_API_KEY あり）で確かめる。業種 ETF（Yahoo）は取れることを確かめた
- 日次の facts の `review`（次の見直しの説明）は、週次の `review`（週の振り返り）と名前がぶつかるため `review_trigger` に改めた

## 13. 段階4 の実装メモ

- 作ったもの: `tools/report/cr_changes.py`（前回の月次と比べる。純関数と前回の読み込み）、md の「## 8. 前回の月次からの変化」（表はスクリプト、8.1 は FILL）、
  HTML の 03章「前回の月次からの変化」、brief の「前回の月次からの変化」、テスト
- 前回は、今日より前の日付で build 済みの月次（`{日付}_company-report.json`）のうち一番新しいもの。数値は json の `figures`（今回から保存）、
  それが無い古い json はその日の facts.json（新しい2つまで残る）、それも無ければ株価だけ
- 判定の行は言葉が変わったときだけ「変わった」に数える（同じ判定の中で点数が動いても数えない）。数値の行は差を示すだけで、変化には数えない
- 判定が1つも変わっていなければ 8.1 はスクリプトが「判定の変化は無い」と書き、LLM の欄にしない
- md では表を崩さないよう末尾の8章に置き、HTML では結論・行動計画の次の 03章に出す（表は畳まずに見せる）
- HTML の章は 01 結論 → 02 投資判断と行動計画 → 03 前回からの変化 → 04 期間ごとの良い点・悪い点 → 05〜07 STEP 1〜3 → 08 材料不足。
  判定のカードと理由は長期→中期→短期の順。md の章番号は変えていない

## 14. 段階5 の実装メモ

- 作ったもの: `.github/workflows/daily-report.yml`・`weekly-report.yml`（新規）、`company-report.yml`（毎月1日に変更）、
  3つから呼ぶ `.github/workflows/favorites-report.yml`（`workflow_call`。対象の取得・1社ずつの実行・確認・コミット・Slack）、
  `.github/scripts/run-report.sh`（`run-company-report.sh` を改名して種類を引数に。Issue の初期分析も `run-report.sh company` を使う）、
  `slack_post.py` の `daily` / `weekly`、文書（CLAUDE.md・tools/README.md・favorites スキル）
- 3つのワークフローは cron とグループの決め方だけを持ち、中身は `favorites-report.yml` に1つにした（3つの写しを持たないため）
- 日次・週次の check が `company-report`（月次が一度も無い）を返したら、`run-report.sh` は先に月次のループを最後まで回してから
  日次・週次に戻る。月次は何回も実行するので、日次・週次のループの「前の回から進まなければ失敗」に掛からないようにするため。
  定期実行ではお気に入りの登録条件（月次が build 済み）があるので、通常は起きない
- concurrency はワークフローごとのグループ（`reports-market`・`reports-daily`・`reports-weekly`・`reports-company`）。
  種類の違う実行は同時に走り、main への push の競合は `commit-outputs.sh` の取り込み直し（rebase）と再試行に任せる
- 月曜の日次 A（0:30）は地合いレポート（0:10）を待たない。地合いは前提の欄に引用するだけなので、まだなら前の週のものになる
- Slack の投稿: 日次は終値・前日比・日足のトレンド・注目ポイント上位3件・次の決算発表予定日、週次は週末の終値・前週末比・指数との差・
  トレンドの判定（確度）と前週からの変化。日次・週次も、Secret が無ければ投稿せず、失敗しても警告だけ

## 15. 段階6 の確認（2026-12-04、6506_yaskawa）

- 日次: `news_daily.py run`（期間中の開示 0 件・JPX の予定日なし）→ web 検索 2 回（該当なし・決算日は不明）→ prepare（注目ポイント 2 件:
  支持線 3,885・日足のベアフラッグの完成）→ fill → build。HTML はブラウザのエラーなし
- 週次: 対象週 2026-11-23〜11-27（平日の実行なので前の週）。prepare → fill → build。トレンドは「下降（確度 高）・継続」。
  この環境からは FRED に届かず、日経平均は手元の系列で比べた（警告に残る。CI では取り直せる）。11/23〜26 の開示は週次が取り直した
- 月次: 2026-12-04 は build 済み（`report_existing`）。前回からの変化の章と並び順は、作業用のコピーで `--redo` して確かめた（段階4）
- 3つの check がすべて `report_existing` になること、`slack_post.py` の daily / weekly / company が実際の json から投稿文を作れることを確かめた
- 未確認: GitHub Actions 上での実行（ワークフローの構文・`workflow_call`・Slack への実際の投稿）。main に入れた後に Actions タブから手動実行して確かめる

